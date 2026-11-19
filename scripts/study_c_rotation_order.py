"""Check UI-PRMD Euler rotations against stance and independent same-trial Vicon knees."""

import json
from argparse import ArgumentParser
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from itertools import permutations
from math import floor
from pathlib import Path

import numpy as np
from compare_c_optical_knees import marker_measurements
from fetch_c_optical_transfer import ARCHIVES, CACHE, ROOT, discover, obtain
from study_c_stance_reference import evaluate, kinect_legs, load_config, write_json

OUT = ROOT / "docs/C/evidence/camera_followup"
OLD = ROOT / "docs/C/evidence/stance_followup"
ORDERS = tuple("".join(s) for s in permutations("xyz"))
BASE = "zyx"
SENSORS = (("Kinect", "Positions"), ("Kinect", "Angles"), ("Vicon", "Positions"))


def cohorts(panel):
    if panel == "confirmation":
        return {("incorrect", f"s{i:02d}", 6): "new_episode" for i in range(1, 11)}
    rows = [
        json.loads(line)
        for line in (OLD / "conflict/repetitions.jsonl").read_text(encoding="utf8").splitlines()
    ]
    keys = {
        (r["author_form"], r["person"], r["rep"]): "development" for r in rows if r["panel"] != "camera"
    }
    enrich = json.loads((OLD / "enrichment/report.json").read_text(encoding="utf8"))
    keys.update({("incorrect", r["person"], r["rep"]): "previously_unpaired" for r in enrich["screening"]})
    keys.update({("incorrect", r["person"], r["rep"]): "development" for r in enrich["paired"]})
    return keys


def name_for(key, sensor, kind):
    form, person, rep = key
    suffix = "_inc" if form == "incorrect" else ""
    return f"{ARCHIVES[form][0]}/{sensor}/{kind}/m01_{person}_e{rep:02}_{kind.lower()}{suffix}.txt"


def sources(panel, create, fetch):
    keys = cohorts(panel)
    path = OUT / f"ui_{panel}_sources.json"
    if create and path.exists():
        raise FileExistsError(path)
    catalog = {} if create else json.loads(path.read_text(encoding="utf8"))
    cache = CACHE / "rotation_camera"
    roots = [d for d in sorted(CACHE.iterdir()) if d.is_dir()] if CACHE.exists() else []

    def obtain_local(n, *, form, expected):
        path = next((d / n for d in roots if (d / n).is_file()), cache / n)
        if not path.is_file() and not fetch:
            raise FileNotFoundError(path)
        root = path.parents[len(Path(n).parts) - 1]
        _, meta = obtain(root, form, n, expected[n])
        return n, path, meta

    paths = {}
    for form in sorted({k[0] for k in keys}):
        names = [name_for(k, *sensor) for k in sorted(keys) if k[0] == form for sensor in SENSORS]
        expected = discover(form, names) if create else catalog[form]
        if set(names) != set(expected):
            raise ValueError("Source manifest does not match the fixed cohort")

        with ThreadPoolExecutor(6) as pool:
            records = list(pool.map(partial(obtain_local, form=form, expected=expected), names))
        paths.update({n: p for n, p, _ in records})
        catalog[form] = {n: m for n, _, m in records}
    if create:
        write_json(path, catalog)
    return {k: tuple(paths[name_for(k, *sensor)] for sensor in SENSORS) for k in keys}


def axis_product(angles, order):
    count = len(angles)
    total = np.tile(np.eye(3), (count, 1, 1))
    for axis in order:
        k = "xyz".index(axis)
        a, b = (k + 1) % 3, (k + 2) % 3
        angle = np.deg2rad(angles[:, k])
        c, s = np.cos(angle), np.sin(angle)
        mat = np.tile(np.eye(3), (count, 1, 1))
        mat[:, a, a] = mat[:, b, b] = c
        mat[:, a, b], mat[:, b, a] = -s, s
        total = total @ mat
    return total


def legs(pos, ang, order):
    offs = pos.reshape(-1, 22, 3)
    angles = ang.reshape(-1, 22, 3)
    result = np.empty((len(pos), 6, 3))
    root = axis_product(angles[:, 0], order)
    for side, hip in enumerate((14, 18)):
        xyz = offs[:, 0]
        rotation = root
        for i, j in enumerate(range(hip, hip + 3)):
            xyz = xyz + (rotation @ offs[:, j, :, None])[:, :, 0]
            result[:, 2 * i + side] = xyz
            if i != 2:
                rotation = rotation @ axis_product(angles[:, j], order)
    return result


def drift(xyz):
    edge = max(4, len(xyz) // 5)
    both = np.concatenate((xyz[:edge], xyz[-edge:]))
    anchor = np.median(both[:, 4:], axis=0)
    length = np.median(np.linalg.norm(both[:, :2] - both[:, 4:], axis=2), axis=0)
    return float(np.quantile((np.linalg.norm(xyz[:, 4:] - anchor, axis=2) / length).max(axis=1), 0.9))


def band(signal, times, rules):
    signal = np.asarray(signal, dtype=float)
    times = np.asarray(times, dtype=float)
    if (
        not len(signal)
        or signal.shape != times.shape
        or signal.ndim != 1
        or not np.isfinite(times).all()
        or np.any(np.diff(times) <= 0)
    ):
        raise ValueError("Knee signal needs one strictly increasing timestamp per sample")
    valid = np.isfinite(signal)
    above = np.flatnonzero(valid & (np.abs(signal) >= rules.squat_symmetry_fail_min_deg))
    breaks = (np.diff(above) > 1) | (np.diff(times[above]) > rules.max_gap_ms)
    runs = np.split(above, np.flatnonzero(breaks) + 1)
    # Keep whole elapsed milliseconds without losing exact 100 ms intervals at 120 Hz.
    span = max((floor(times[r[-1]] - times[r[0]] + 1e-7) for r in runs if len(r)), default=0)
    peak = float(np.nanmax(np.abs(signal))) if valid.any() else None
    if span >= rules.stable_window_ms:
        result = "fail"
    elif valid.all() and peak <= rules.squat_symmetry_pass_max_deg:
        result = "pass"
    else:
        result = "unknown"
    return {
        "verdict": result,
        "max_gap_deg": None if peak is None else round(peak, 3),
        "sustained_ms": span,
    }


def knee_gap(xyz):
    first = xyz[:, :2] - xyz[:, 2:4]
    second = xyz[:, 4:] - xyz[:, 2:4]
    denom = np.linalg.norm(first, axis=2) * np.linalg.norm(second, axis=2)
    normalized = np.divide(
        (first * second).sum(axis=2), denom, out=np.full(denom.shape, np.nan), where=denom > 0
    )
    angles = np.degrees(np.arccos(np.clip(normalized, -1, 1)))
    return angles[:, 0] - angles[:, 1]


def features(xyz, rules):
    ts = np.rint(np.arange(len(xyz)) * 1000 / 30).astype(int)
    # In this dataset the reconstructed Y axis points up. The hip-to-knee
    # vertical span gives a thigh-only proxy for shortening in the projection.
    height = xyz[:, :2, 1] - xyz[:, 2:4, 1]
    edge = max(4, len(xyz) // 5)
    stand = np.median(np.concatenate((height[:edge], height[-edge:])), axis=0)
    tilt = (
        np.degrees(np.arccos(np.clip(height / stand, -1, 1)))
        if np.min(stand) > 0
        else np.full_like(height, np.nan)
    )
    return {
        "front": evaluate(xyz[:, :, :2] * [10.0, -10.0], xyz, rules),
        "reconstructed_3d": band(knee_gap(xyz), ts, rules),
        "thigh_only": band(tilt[:, 0] - tilt[:, 1], ts, rules),
        "stance_p90": round(drift(xyz), 5),
    }


def choose(paths, keys):
    scores = {order: {} for order in ORDERS}
    for k, files in paths.items():
        if keys[k] != "development":
            continue
        pos, ang = [np.loadtxt(p, delimiter=",") for p in files[:2]]
        for order in ORDERS:
            skeleton = legs(pos, ang, order)
            if order == BASE and not np.allclose(skeleton, kinect_legs(pos, ang), rtol=0, atol=1.0e-10):
                raise ValueError("Baseline no longer reproduces the published renderer")
            scores[order].setdefault(k[1], []).append(drift(skeleton))
    per_person = {m: {k: float(np.median(v)) for k, v in people.items()} for m, people in scores.items()}
    aggregate = {m: float(np.median(list(values.values()))) for m, values in per_person.items()}
    best = min(aggregate, key=aggregate.get)
    return {
        "chosen": best,
        "source": "52 previously paired trials. Standing-foot signal only.",
        "aggregate": aggregate,
        "person_medians": per_person,
    }


def run(args):
    keys = cohorts(args.panel)
    paths = sources(args.panel, args.discover, args.fetch)
    rules = load_config(ROOT / "configs/experimental_shoulder_travel.json").rules
    selection = (
        choose(paths, keys)
        if args.panel == "reviewed"
        else json.loads((OUT / "ui_reviewed.json").read_text(encoding="utf8"))["selection"]
    )
    cases = []
    for k, files in sorted(paths.items()):
        pos, ang = [np.loadtxt(p, delimiter=",") for p in files[:2]]
        ref, _ = marker_measurements(files[2], rules)
        opt = (
            "fail"
            if ref["sustained_difference"]
            else "pass"
            if ref["sustained_difference"] is False
            and ref["max_difference_deg"] <= rules.squat_symmetry_pass_max_deg
            else "unknown"
        )
        methods = {
            order: features(legs(pos, ang, order), rules)
            for order in dict.fromkeys((BASE, selection["chosen"]))
        }
        cases.append(
            {
                "form": k[0],
                "person": k[1],
                "rep": k[2],
                "split": keys[k],
                "optical": opt,
                "optical_measurement": ref,
                "methods": methods,
            }
        )
    tables = {}
    for split in sorted(set(keys.values())):
        subset = [r for r in cases if r["split"] == split]
        tables[split] = {}
        for order in dict.fromkeys((BASE, selection["chosen"])):
            tables[split][order] = {
                m: {
                    kind: dict(
                        Counter(r["methods"][order][m]["verdict"] for r in subset if r["optical"] == kind)
                    )
                    for kind in ("fail", "pass", "unknown")
                }
                for m in ("front", "reconstructed_3d", "thigh_only")
            }
    if args.out.exists():
        raise FileExistsError(args.out)
    write_json(args.out, {"selection": selection, "tables": tables, "trials": cases})
    print(selection["chosen"], selection["aggregate"], tables, flush=True)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("panel", choices=("reviewed", "confirmation"))
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--discover", action="store_true")
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    if args.out.exists():
        parser.error("Use a new output file")
    run(args)
