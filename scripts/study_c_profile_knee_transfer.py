"""Test independent-camera supervision for continuous bilateral knee flexion, offline."""

import argparse
import csv
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from report_c_effectiveness import summarize
from study_c_continuous_leg_optics import (
    EVIDENCE,
    frontal_features,
    frontal_trials,
    ridge_fit,
    smooth_supported,
    temporal_support,
)
from study_c_dual_squat import DIMS
from study_c_frontal_knee_alignment import RULES, marked_sides, signed_runs
from study_c_frontal_rgb import EVIDENCE as RGB_EVIDENCE
from study_c_frontal_rgb import load_capture
from study_c_grouped_symmetry import capital_trials
from study_c_rotation_order import band, legs, sources
from study_c_side_camera_squat import (
    WINDOWS,
    camera,
    marker_series,
    optical,
    source_files,
)
from study_c_side_pushups import (
    ROOT,
    load_config,
    read,
    sha256,
    write_json,
    write_jsonl,
)
from study_c_signed_knee_gap import signed_features

PLAN = ROOT / "configs/c_profile_supervised_symmetry.json"
ARCHIVE = ROOT / "data/public/rehab26"
DESCRIPTORS = ROOT / "docs/C/evidence/v060/knee_candidates/sources.json"
SIDE_MATCHES = EVIDENCE / "side_final.json"
NATIVE = EVIDENCE / "native_knee_duration.json"
MODELS = ("separated_legs", "all_legs", "separated_gap")
MP = [23, 24, 25, 26, 27, 28]
COCO = [11, 12, 13, 14, 15, 16]


def clock(first, last, fps=30):
    return np.rint(np.arange(first, last + 1) * 1000 / fps).astype(int)


def pixel_joints(raw, size, normalized):
    xy = raw[:, :, :2] * size if normalized else raw[:, :, :2]
    valid = (
        (raw[:, :, -1] >= 0.75)
        & np.isfinite(xy).all(axis=2)
        & (xy >= 0).all(axis=2)
        & (xy < size).all(axis=2)
    )
    return xy, valid


def profile_angles(xy, valid):
    """Mask small and overlapping image segments without consulting the front camera."""
    hip, knee, ankle = np.split(np.where(valid[:, :, None], xy, np.nan), 3, axis=1)
    thigh, shin = hip - knee, ankle - knee
    lt, ls = np.linalg.norm(thigh, axis=2), np.linalg.norm(shin, axis=2)
    cross = thigh[:, :, 0] * shin[:, :, 1] - thigh[:, :, 1] * shin[:, :, 0]
    internal = np.degrees(np.arctan2(abs(cross), (thigh * shin).sum(axis=2)))
    internal[(lt < 8) | (ls < 8)] = np.nan
    scale = 0.1 * ls.mean(axis=1)
    separated = (
        np.isfinite(internal).all(axis=1)
        & (np.linalg.norm(knee[:, 0] - knee[:, 1], axis=1) >= scale)
        & (np.linalg.norm(ankle[:, 0] - ankle[:, 1], axis=1) >= scale)
    )
    return internal, np.where(separated[:, None], internal, np.nan)


def gap(angles):
    return angles[:, 0] - angles[:, 1]


def screen(delta, time, rules):
    usable, coverage, longest = temporal_support(delta[:, None], time)
    windows = signed_runs(delta, time, rules)
    decision = "unknown"
    if coverage >= 0.75 and longest is not None and longest <= 100:
        if windows:
            decision = "fail"
        elif usable.all() and np.max(abs(delta)) <= rules.squat_symmetry_pass_max_deg:
            decision = "pass"
    return {
        "decision": decision,
        "observed": int(usable.sum()),
        "frames": len(time),
        "max_gap_ms": longest,
        "windows_ms": windows,
    }


def rehab26_trials():
    catalog = read(DESCRIPTORS)
    lock = read(DESCRIPTORS.parent.parent / "evidence_sha256.json")["files"]
    if sha256(DESCRIPTORS) != lock[DESCRIPTORS.relative_to(ROOT).as_posix()]:
        raise ValueError("Historical source catalog changed")
    segments = ARCHIVE / "Segmentation.csv"
    if {d["labels_sha256"] for d in catalog} != {sha256(segments)}:
        raise ValueError("Source segmentation changed")
    recordings = {}
    for desc in catalog:
        path = ARCHIVE / "poses/mediapipe/ex6" / desc["pose_file"]
        _, person, cam, _ = path.stem.split("_")
        meta = ARCHIVE / "metadata" / f"ex6_{person}_{cam}.json"
        if (
            sha256(path) != desc["pose_sha256"]
            or desc["coordinate_mode"] != "normalized"
            or sha256(meta) != desc["metadata_sha256"]
        ):
            raise ValueError(f"Changed source for {path.name}")
        dims = read(meta)
        raw = np.load(path, mmap_mode="r", allow_pickle=False)
        if raw.shape != (desc["frames"], 33, 4):
            raise ValueError(f"Shape mismatch for {path.name}")
        recordings[person, cam] = (raw, (dims["width"], dims["height"]))
    seen, trials = set(), []
    with segments.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f, delimiter=";"):
            if row["exercise_id"] != "6" or row["person_orientation"] not in {
                "0",
                "90",
            }:
                continue
            person = row["person"]
            first, last = int(row["first_frame"]), int(row["last_frame"])
            front, side = (
                ("cam1", "cam3")
                if row["person_orientation"] == "0"
                else ("cam3", "cam1")
            )
            key = (person, first, last)
            if key in seen:
                raise ValueError(f"Duplicate source segment {key}")
            seen.add(key)
            pixels = []
            for cam in (front, side):
                raw, size = recordings[person, cam]
                if not 0 <= first < last < len(raw):
                    raise ValueError(f"Segment out of bounds in {cam}: {key}")
                pixels.append(
                    pixel_joints(raw[first : last + 1, MP], size, normalized=True)
                )
            raw_angles, separated = profile_angles(*pixels[1])
            trials.append(
                {
                    "person": person,
                    "frames": [first, last],
                    "front_camera": front,
                    "time": clock(first, last),
                    "features": frontal_features(*pixels[0]),
                    "all": raw_angles,
                    "separated": separated,
                }
            )
    return trials


def fit(training, method):
    chunks = []
    for r in training:
        x = r["features"]
        y = r["all" if method == "all_legs" else "separated"]
        if method == "separated_gap":
            x, y = signed_features(x), gap(y)
            x, y = np.concatenate((x, -x)), np.concatenate((y, -y))
        chunks.append((r["person"], x, y[..., None]))
    try:
        return ridge_fit(chunks, method != "separated_gap")
    except ValueError as exc:
        if str(exc) != "No paired measurements in a training fold":
            raise
        return None, {}


def predict(fitted, method, features):
    if fitted is None:
        return np.full(len(features), np.nan), None
    if method == "separated_gap":
        value = fitted(signed_features(features))
        return smooth_supported(value)[:, 0], None
    angles = smooth_supported(fitted(features)[:, :, 0])
    return gap(angles), angles


def error_stats(predicted, target):
    delta = np.asarray(predicted) - target
    delta = delta[np.isfinite(delta)]
    return {
        "paired_values": len(delta),
        "mean_abs_deg": round(float(abs(delta).mean()), 3) if len(delta) else None,
        "mean_signed_deg": round(float(delta.mean()), 3) if len(delta) else None,
    }


def shared_windows(camera_windows, reference_windows, time, rules):
    a, b = (marked_sides(w, time) for w in (camera_windows, reference_windows))
    same = (a == b) & (b != 0)
    marked = np.where(same, a * rules.squat_symmetry_fail_min_deg, np.nan)
    return {
        "reference_active_frames": int((b != 0).sum()),
        "same_side_frames": int(same.sum()),
        "opposite_side_frames": int((a * b < 0).sum()),
        "sustained_same_side": bool(signed_runs(marked, time, rules)),
    }


def compare(delta, angles, target, reference_windows, time, rules):
    row = screen(delta, time, rules)
    row["gap_error"] = error_stats(delta, gap(target))
    row.update(shared_windows(row["windows_ms"], reference_windows, time, rules))
    if angles is not None:
        row["leg_error"] = error_stats(angles, target)
        row["out_of_range_leg_angles"] = int(((angles < 0) | (angles > 180)).sum())
    return row


def optical_side_audit(rules):
    frozen = read(SIDE_MATCHES)
    rows = []
    for person, seconds in WINDOWS.items():
        probe = next(p for p in frozen["people"] if p["person"] == person)
        if not probe["clock"]["accepted"]:
            continue
        cam_path, opt_path = source_files(person, False)
        raw = camera(cam_path, person, seconds)
        markers = optical(opt_path, seconds)
        references = {
            kind: marker_series(markers, kind)[0]
            for kind in ("midpoint", "anterior", "posterior")
        }
        for r in (r for r in frozen["repetitions"] if r["group"] == person):
            a, b = r["first"], r["last"]
            lo, hi = r["optical_frames"]
            lag = probe["clock"]["lag_frames"]
            if (lo, hi) != ((a + lag) * 4, (b + lag + 1) * 4 - 1):
                raise ValueError("Frozen side/optical clocks disagree")
            time = clock(a, b)
            # Preserve the 120 Hz truth. Map its windows into camera time via the frozen lag.
            fine = np.arange(lo, hi + 1) * (1000 / 120) - lag * (1000 / 30)
            rounded = np.rint(fine).astype(int)
            if not np.array_equal(rounded[::4], time):
                raise ValueError("Side/optical frame alignment changed")
            xy, valid = pixel_joints(raw[a : b + 1, COCO], DIMS[-1], False)
            both = profile_angles(xy, valid)
            decisions = {}
            truth = {}
            windows = {}
            for kind, source in references.items():
                target = source[lo : hi + 1]
                delta = gap(target)
                truth[kind] = band(delta, fine, rules)["verdict"]
                windows[kind] = signed_runs(delta, rounded, rules)
                for tag, value in zip(("all", "separated"), both, strict=True):
                    filtered = smooth_supported(value)
                    decisions[f"{tag}_{kind}"] = compare(
                        gap(filtered), filtered, target[::4], windows[kind], time, rules
                    )
            rows.append(
                {
                    "panel": "capital_side",
                    "person": person,
                    "frames": [a, b],
                    "seconds": (b - a) / 30,
                    "optical_frames_120hz": [lo, hi],
                    "truth": truth,
                    "reference_windows_ms": windows,
                    "methods": decisions,
                }
            )
    return rows


def native_trials():
    frozen = {(r["form"], r["person"], r["rep"]): r for r in read(NATIVE)["rows"]}
    for panel in ("reviewed", "confirmation"):
        order = read(RGB_EVIDENCE / f"ui_{panel}.json")["selection"]["chosen"]
        for key, paths in sorted(sources(panel, False, False).items()):
            ref = frozen.pop(key)
            if ref["panel"] != panel or ref["source_sha256"] != [
                sha256(p) for p in paths
            ]:
                raise ValueError("Changed native/optical reference")
            pos, rot = [np.loadtxt(p, delimiter=",") for p in paths[:2]]
            xy = legs(pos, rot, order)[:, :, :2] * (10.0, -10.0)
            yield (
                {
                    "panel": "kinect",
                    "person": key[1],
                    "source_rep": list(key),
                    "seconds": ref["duration_seconds"],
                    "frames": [0, len(xy) - 1],
                    "truth": ref["reference"],
                },
                frontal_features(xy, np.isfinite(xy).all(axis=2)),
            )
    if frozen:
        raise ValueError("Incomplete native cohort")


def known_table(rows, method, ref):
    observations = []
    for r in rows:
        truth = r["truth"][ref]
        v = r["methods"][method]["decision"]
        observations.append((truth, v, r["seconds"], r["person"]))
    return summarize(observations)


def run(out):
    if out.exists():
        raise FileExistsError(out)
    rules = load_config(RULES).rules
    training = rehab26_trials()
    poses, _ = frontal_trials(rules, retain_points=True)
    captures = load_capture(RGB_EVIDENCE / "frontal_poses.jsonl.gz")
    rows = optical_side_audit(rules)
    people = sorted({r["person"] for r in training})
    fits = {}
    for held in [*people, None]:
        learn = [r for r in training if r["person"] != held]
        models = {m: fit(learn, m) for m in MODELS}
        fits[held or "external"] = {m: item[1] for m, item in models.items()}
        if held is None:
            break
        for r in (r for r in training if r["person"] == held):
            t = r["time"]
            side = {k: smooth_supported(r[k]) for k in ("all", "separated")}
            proxies = {k: screen(gap(y), t, rules) for k, y in side.items()}
            ref = proxies["separated"]
            decisions = {}
            for method, (model, _) in models.items():
                delta, angles = predict(model, method, r["features"])
                decisions[method] = compare(
                    delta, angles, side["separated"], ref["windows_ms"], t, rules
                )
            rows.append(
                {
                    "panel": "rehab26",
                    "person": held,
                    "frames": r["frames"],
                    "front_camera": r["front_camera"],
                    "seconds": (t[-1] - t[0]) / 1000,
                    "truth": {"profile": ref["decision"]},
                    "profile_camera": proxies,
                    "methods": decisions,
                }
            )

    for r in (r for r in poses if "rgb" in r["sources"]):
        a, b = r["frames"]
        capture = captures[r["recording"]]
        conf = np.stack([capture[i][:, 3] for i in range(a, b + 1)])
        x = frontal_features(r["image"], r["image_observed"] & (conf >= 0.75))
        windows = signed_runs(gap(r["target"]), r["t"], rules)
        decisions = {}
        for method, (model, _) in models.items():
            delta, angles = predict(model, method, x)
            decisions[method] = compare(
                delta, angles, r["target"], windows, r["t"], rules
            )
        rows.append(
            {
                "panel": "rehab24_rgb",
                "person": r["person"],
                "recording": r["recording"],
                "frames": [a, b],
                "seconds": (b - a) / 30,
                "truth": {"optical": r["truth"]},
                "reference_windows_ms": windows,
                "methods": decisions,
            }
        )
    secondary = list(native_trials())
    for person, (a, b), raw, truth, _ in capital_trials():
        features = frontal_features(*pixel_joints(raw, DIMS[-1], False))
        secondary.append(
            (
                {
                    "panel": "capital_front",
                    "person": person,
                    "frames": [a, b],
                    "seconds": (b - a) / 30,
                    "truth": {"hip_consensus": truth},
                },
                features,
            )
        )
    for r, x in secondary:
        t = clock(*r["frames"])
        r["methods"] = {}
        for method, (model, _) in models.items():
            delta, _ = predict(model, method, x)
            r["methods"][method] = screen(delta, t, rules)
        rows.append(r)

    panels = defaultdict(list)
    for r in rows:
        panels[r["panel"]].append(r)
    tables = {}
    for panel, subset in panels.items():
        refs = (
            ("midpoint", "hip_consensus")
            if panel == "kinect"
            else tuple(subset[0]["truth"])
        )
        tables[panel] = {}
        for ref in refs:
            methods = subset[0]["methods"]
            if panel == "capital_side":
                methods = [f"{k}_{ref}" for k in ("all", "separated")]
            tables[panel][ref] = {m: known_table(subset, m, ref) for m in methods}
    out.mkdir(parents=True)
    path = out / "repetitions.jsonl"
    write_jsonl(path, rows)
    write_json(
        out / "summary.json",
        {
            "plan_sha256": sha256(PLAN),
            "recording_catalog_sha256": sha256(DESCRIPTORS),
            "capital_side_alignment_sha256": sha256(SIDE_MATCHES),
            "kinect_reference_sha256": sha256(NATIVE),
            "repetitions_sha256": sha256(path),
            "samples_fitted_per_person": fits,
            "tables": tables,
            "rows_per_panel": dict(Counter(r["panel"] for r in rows)),
        },
    )
    for panel, by_ref in tables.items():
        for ref, methods in by_ref.items():
            for m, stats in methods.items():
                print(panel, ref, m, stats["macro_f1"], stats["confusion"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    run(parser.parse_args().out)
