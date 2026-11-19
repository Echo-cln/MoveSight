"""Measure generalization of frontal knee asymmetry from independent same-repetition optical references."""

import argparse
from collections import Counter
from pathlib import Path

import numpy as np
from fetch_c_dual_prefixes import CACHE
from study_c_dual_squat import camera
from study_c_frontal_rgb import EVIDENCE, IMAGE_SIZE, load_capture
from study_c_grouped_floor import score
from study_c_rotation_order import legs, sources
from study_c_side_pushups import read, sha256, write_json
from study_c_thigh_transfer import consensus


def feature(xy, valid):
    n = len(xy)
    good = valid & np.isfinite(xy).all(axis=(1, 2))
    hips = xy[:, 0, 0] - xy[:, 1, 0]
    feet = xy[:, 4, 0] - xy[:, 5, 0]
    good &= hips * feet > 0
    used = np.flatnonzero(good)
    if (
        n < 10
        or len(used) < 0.75 * n
        or np.diff(np.r_[0, used, n]).max() > 3
        or len(np.unique(np.sign(hips[good]))) != 1
    ):
        return None
    positions = xy[good]
    thigh = positions[:, 2:4] - positions[:, :2]
    shank = positions[:, 4:] - positions[:, 2:4]
    edge = (used < 0.2 * n) | (used >= 0.8 * n)
    if edge.sum() < 4:
        return None
    ref = np.stack(
        [np.median(np.linalg.norm(v[edge], axis=2), axis=0) for v in (thigh, shank)]
    )
    if (ref <= 0).any():
        return None
    vt, vs = thigh[:, :, 1] / ref[0], shank[:, :, 1] / ref[1]
    load = (positions[:, 4:, 1] - positions[:, :2, 1]).mean(axis=1)
    upright = np.median(load[edge])
    margin = upright - np.quantile(load, 0.10)
    if upright <= 0 or margin < 0.05 * upright:
        return None
    loaded = load <= upright - 0.5 * margin
    if loaded.sum() < 3:
        return None
    angle = np.degrees(np.arccos(np.clip(vt, -1, 1)) + np.arccos(np.clip(vs, -1, 1)))
    den = np.linalg.norm(thigh, axis=2) * np.linalg.norm(shank, axis=2)
    if (den <= 0).any():
        return None
    xy_angle = np.degrees(np.arccos(np.clip((thigh * shank).sum(axis=2) / den, -1, 1)))
    knee = positions[:, 2:4, 1] - positions[:, 4:, 1]
    travel = (knee - np.median(knee[edge], axis=0)) / ref[1]
    signals = np.stack(
        [np.abs(v[:, 0] - v[:, 1]) for v in (angle, xy_angle, vt, vs, travel)], axis=1
    )
    values = np.r_[
        np.quantile(signals[loaded], 0.9, axis=0), np.quantile(signals, 0.9, axis=0)
    ]
    return values.tolist()


def capital_trials():
    """Read the frozen, time-matched front-phone repetitions and their optical labels."""
    initial = read(EVIDENCE / "dual_results.json")
    later = read(EVIDENCE / "dual_error_screen.json")
    for person, seconds in (("02", 30), ("04", 30), ("08", 12)):
        rel = f"03_markerless_data/{person}/front/Squat.csv"
        root = CACHE if seconds == 30 else CACHE / "first_12s"
        lock = (
            initial["source_prefixes"] if seconds == 30 else later["confirmation_sha"]
        )[rel]
        if sha256(root / rel) != lock["sha256"]:
            raise ValueError("Front camera data changed")
        points = camera(root / rel, person, seconds)
        panel = initial if seconds == 30 else later["confirmation"]
        for r in (r for r in panel["matched_reps"] if r["person"] == person):
            a, b = r["camera_first"], r["camera_last"]
            ref = consensus(v["verdict"] for v in r["reference"].values())
            pred = consensus(v["verdict"] for v in r["resolutions"].values())
            yield person, (a, b), points[a : b + 1], ref, pred


def assemble():
    rows = []

    def add(source, person, rep, ref, base, xy, mask):
        rows.append(
            {
                "source": source,
                "group": source + "/" + person,
                "rep": rep,
                "truth": ref,
                "baseline": base,
                "features": feature(xy, mask),
            }
        )

    rgb = load_capture(EVIDENCE / "frontal_poses.jsonl.gz")
    for r in read(EVIDENCE / "frontal_results.json")["rows"]:
        raw = np.stack([rgb[r["clip"]][i] for i in range(r["first"], r["last"] + 1)])
        ok = (
            (raw[:, :, 3] >= 0.6)
            & (raw[:, :, 4] >= 0.5)
            & (raw[:, :, :2] >= 0).all(axis=2)
            & (raw[:, :, :2] <= 1).all(axis=2)
        )
        add(
            "rehab",
            r["person"],
            [r["clip"], r["first"]],
            r["reference"]["verdict"],
            r["current_xy"]["verdict"],
            raw[:, :, :2] * IMAGE_SIZE,
            ok.all(axis=1),
        )
    for person, (a, b), raw, ref, pred in capital_trials():
        add(
            "capital",
            person,
            [a, b],
            ref,
            pred,
            raw[:, :, :2],
            (raw[:, :, 2] >= 0.6).all(axis=1),
        )
    order = read(EVIDENCE / "ui_reviewed.json")["selection"]["chosen"]
    for panel in ("reviewed", "confirmation"):
        old = read(EVIDENCE / f"ui_{panel}.json")
        cases = {(r["form"], r["person"], r["rep"]): r for r in old["trials"]}
        for k, paths in sorted(sources(panel, False, False).items()):
            pos, ang = [np.loadtxt(p, delimiter=",") for p in paths[:2]]
            xy = legs(pos, ang, order)[:, :, :2] * [1, -1]
            r = cases[k]
            add(
                "ui",
                k[1],
                [k[0], k[2]],
                r["optical"],
                r["methods"][order]["front"]["verdict"],
                xy,
                np.isfinite(xy).all(axis=(1, 2)),
            )
    return rows


def predict(train, test):
    from sklearn.linear_model import LogisticRegression

    train = [
        r for r in train if r["features"] is not None and r["truth"] in ("pass", "fail")
    ]
    counts = Counter((r["truth"], r["group"]) for r in train)
    by_class = Counter(t for t, g in counts)
    if len(by_class) < 2:
        return [("unknown", None)] * len(test)
    weights = np.array(
        [1 / (by_class[r["truth"]] * counts[r["truth"], r["group"]]) for r in train]
    )
    weights *= len(weights) / weights.sum()
    x = np.array([r["features"] for r in train])
    center = np.median(x, axis=0)
    scale = np.quantile(x, 0.75, axis=0) - np.quantile(x, 0.25, axis=0)
    scale = np.where(scale > 1.0e-7, scale, 1.0)
    m = LogisticRegression(C=1.0, max_iter=500, tol=1.0e-7).fit(
        (x - center) / scale, [r["truth"] for r in train], sample_weight=weights
    )
    out = []
    for r in test:
        if r["features"] is None:
            out.append(("unknown", None))
        else:
            probs = m.predict_proba([(np.asarray(r["features"]) - center) / scale])[0]
            j = int(probs.argmax())
            out.append(
                (str(m.classes_[j]) if probs[j] >= 0.60 else "unknown", float(probs[j]))
            )
    return out


def study(out):
    if out.exists():
        raise FileExistsError(out)
    rows = assemble()
    for mode in ("group", "source"):
        for key in sorted({r[mode] for r in rows}):
            held = [r for r in rows if r[mode] == key]
            train = [r for r in rows if r[mode] != key]
            if {r["group"] for r in train} & {r["group"] for r in held}:
                raise ValueError("Participant present in training and evaluation")
            for r, (label, p) in zip(held, predict(train, held), strict=True):
                r["leave_" + mode] = label
                r["confidence_" + mode] = p

    def report(items):
        return {
            k: score(
                [r["truth"] for r in items], [r[k] for r in items], ("pass", "fail")
            )
            for k in ("baseline", "leave_group", "leave_source")
        }

    tables = {
        s: report([r for r in rows if r["source"] == s])
        for s in sorted({r["source"] for r in rows})
    }
    write_json(
        out,
        {
            "cohorts": tables,
            "by_person": {
                p: report([r for r in rows if r["group"] == p])
                for p in sorted({r["group"] for r in rows})
            },
            "all": report(rows),
            "rows": rows,
        },
    )
    print(
        len(rows),
        {s: {k: v["macro_f1"] for k, v in t.items()} for s, t in tables.items()},
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    study(p.parse_args().out)
