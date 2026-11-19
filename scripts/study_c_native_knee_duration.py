"""Estimate optical knee-gap amplitude from paired native Kinect squat repetitions."""

import argparse
from pathlib import Path

import numpy as np
from compare_c_optical_knees import SIDES, knee_flexion
from report_c_effectiveness import summarize
from study_c_continuous_leg_optics import frontal_trials, ridge_fit, smooth_supported
from study_c_frontal_knee_alignment import RULES
from study_c_frontal_rgb import EVIDENCE as CAMERA
from study_c_frontal_stance_geometry import camera_inputs, signal, train
from study_c_rotation_order import band, knee_gap, legs, sources
from study_c_side_pushups import ROOT, load_config, read, sha256, write_json
from study_c_signed_knee_gap import verdict

PLAN = ROOT / "configs/c_native_knee_duration_transfer.json"


def measure(delta, t, rules):
    """The maximum threshold supportable for a continuous 100 ms window."""
    d = abs(delta)
    if len(d) < 2 or not np.isfinite(d).all():
        return None
    starts = np.arange(len(t))
    stops = np.searchsorted(t, t + rules.stable_window_ms)
    amplitudes = [
        np.min(d[a : b + 1])
        for a, b in zip(starts, stops)
        if b < len(t) and np.all(np.diff(t[a : b + 1]) <= rules.max_gap_ms)
    ]
    if not amplitudes:
        return None
    return [float(np.max(d)), float(np.max(amplitudes))]


def classify(values, rules):
    if values is None or not np.isfinite(values).all():
        return "unknown"
    peak, sustained = values
    if sustained >= rules.squat_symmetry_fail_min_deg:
        return "fail"
    if peak <= rules.squat_symmetry_pass_max_deg:
        return "pass"
    return "unknown"


def observations(rules, rgb):
    rows = []
    seen = set()
    for panel in ("reviewed", "confirmation"):
        old = read(CAMERA / f"ui_{panel}.json")
        ref = {(r["form"], r["person"], r["rep"]): r for r in old["trials"]}
        for key, paths in sorted(sources(panel, False, False).items()):
            if key in seen:
                raise ValueError("Overlapping native trials")
            seen.add(key)
            pos, ang = [np.loadtxt(p, delimiter=",") for p in paths[:2]]
            optical = np.loadtxt(paths[2], delimiter=",").reshape(-1, 39, 3)
            kin = legs(pos, ang, old["selection"]["chosen"])
            tk = np.rint(np.arange(len(kin)) * 1000 / 30).astype(int)
            tv = np.arange(len(optical)) * 10
            raw = knee_gap(kin)
            smooth = smooth_supported(raw[:, None])[:, 0]
            first, second = measure(raw, tk, rules), measure(smooth, tk, rules)
            xs = None
            if first is not None and second is not None:
                xs = [
                    *first,
                    *second,
                    *np.percentile(abs(raw), [50, 90]).tolist(),
                    *np.percentile(abs(smooth), [50, 90]).tolist(),
                ]
            truth, targets = {}, {}
            for h in ("midpoint", "anterior", "posterior"):
                hip = 1 if h == "posterior" else 0
                ids = (
                    SIDES
                    if h == "midpoint"
                    else [(s[hip], s[hip], *s[2:]) for s in SIDES]
                )
                left, right = [knee_flexion(optical, s) for s in ids]
                gap = right - left  # internal left minus right
                targets[h] = measure(gap, tv, rules)
                truth[h] = band(gap, tv, rules)["verdict"]
            src = ref.pop(key)
            original = src["methods"][old["selection"]["chosen"]]["reconstructed_3d"][
                "verdict"
            ]
            if (
                truth["midpoint"] != src["optical"]
                or classify(first, rules) != original
                or (
                    targets["midpoint"] is not None
                    and classify(targets["midpoint"], rules) != truth["midpoint"]
                )
            ):
                raise ValueError(
                    "Native sensor or optical reference failed to reproduce"
                )
            xy = kin[:, :, :2] * [10.0, -10.0]
            features = camera_inputs(xy, np.isfinite(xy).all(axis=2))
            decisions = {
                name: verdict(signal(model, m, features[m]), tk, rules)
                for name, (m, model) in rgb.items()
            }
            decisions.update(native_raw=original, native_median=classify(second, rules))
            agreement = set(truth.values())
            truth["hip_consensus"] = (
                agreement.pop() if len(agreement) == 1 else "unknown"
            )
            rows.append(
                {
                    "person": key[1],
                    "form": key[0],
                    "rep": key[2],
                    "panel": panel,
                    "duration_seconds": float(tv[-1] / 1000),
                    "source_sha256": [sha256(p) for p in paths],
                    "kinect_frames": len(tk),
                    "vicon_frames": len(tv),
                    "features": xs,
                    "optical_measurements": targets,
                    "reference": truth,
                    "decisions": decisions,
                    "calibrated_amplitudes": {},
                }
            )
        if ref:
            raise ValueError("Missing paired trials")
    return rows


def metrics(rows, name, ref):
    return summarize(
        [
            (
                r["reference"][ref],
                r["decisions"][name],
                r["duration_seconds"],
                r["person"],
            )
            for r in rows
        ]
    )


def run(out):
    rules = load_config(RULES).rules
    trials, _ = frontal_trials(rules, retain_points=True)
    real = [r for r in trials if "rgb" in r["sources"]]
    for r in real:
        r["original"] = camera_inputs(r["image"], r["image_observed"])
    rgb = {
        "rehab_projected_" + m: (m, train(real, "original", m)[0])
        for m in ("legs", "stance")
    }
    rows = observations(rules, rgb)
    groups = sorted({r["person"] for r in rows})
    folds = {}
    for p in groups:
        eligible = [
            r
            for r in rows
            if r["person"] != p
            and r["features"] is not None
            and r["optical_measurements"]["midpoint"] is not None
        ]
        for name, n in (("calibrated_raw", 2), ("calibrated_full", 8)):
            chunks = [
                (
                    r["person"],
                    np.asarray([r["features"][:n]]),
                    np.asarray([r["optical_measurements"]["midpoint"]]),
                )
                for r in eligible
            ]
            model, counts = ridge_fit(chunks, False)
            if p in counts:
                raise ValueError("Held person used by the sensor calibration")
            folds.setdefault(name, {})[p] = counts
            for r in (r for r in rows if r["person"] == p):
                val = (
                    model(np.asarray([r["features"][:n]]))[0].tolist()
                    if r["features"] is not None
                    else None
                )
                r["calibrated_amplitudes"][name] = val
                r["decisions"][name] = classify(val, rules)
    panels = {}
    for name in rows[0]["decisions"]:
        panels[name] = {
            "by_reference": {
                ref: metrics(rows, name, ref) for ref in rows[0]["reference"]
            },
            "per_person_midpoint": {
                p: metrics([r for r in rows if r["person"] == p], name, "midpoint")
                for p in groups
            },
        }
    write_json(
        out,
        {
            "plan_sha256": sha256(PLAN),
            "training_repetitions": folds,
            "rows": rows,
            "methods": panels,
            "scope": "Validation of individual instrument modalities on same-repetition references, without assuming frame-to-frame synchronization.",
        },
    )
    for name, p in panels.items():
        m = p["by_reference"]["midpoint"]
        print(
            name,
            m["macro_f1"],
            m["confusion"],
            p["by_reference"]["hip_consensus"]["confusion"],
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    if a.out.exists():
        raise FileExistsError(a.out)
    run(a.out)
