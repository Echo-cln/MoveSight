"""Compare signed bilateral calibration, sustained error timing and one-joint optical substitutions."""

import argparse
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
    typical_length,
)
from study_c_rotation_order import band
from study_c_side_pushups import ROOT, load_config, read, sha256, write_json

PLAN = ROOT / "configs/c_signed_gap_localization.json"


def depth_inputs(r):
    xy = np.where(r["image_observed"][:, :, None], r["image"], np.nan)
    z = np.where(r["image_observed"], r["image_depth"], np.nan)
    sides = []
    for side in (0, 1):
        segments = []
        for proximal, distal in ((side, 2 + side), (2 + side, 4 + side)):
            length = typical_length(
                np.linalg.norm(xy[:, distal] - xy[:, proximal], axis=1)
            )
            segments.append((z[:, distal] - z[:, proximal]) / length)
        sides.append(np.column_stack(segments))
    return np.concatenate((r["sources"]["rgb"], np.stack(sides, axis=1)), axis=2)


def signed_features(x):
    difference = x[:, 0] - x[:, 1]
    mean = (x[:, 0] + x[:, 1]) / 2
    interactions = (difference[:, :, None] * mean[:, None, :]).reshape(len(x), -1)
    return np.column_stack((difference, interactions))


def fit_gap(trials, group, source):
    chunks = []
    for r in trials:
        if r["person"] == group or source not in r["sources"]:
            continue
        x = signed_features(r["sources"][source])
        y = r["target"][:, 0] - r["target"][:, 1]
        chunks.append((r["person"], np.vstack((x, -x)), np.r_[y, -y][:, None]))
    return ridge_fit(chunks, False)


def fit_legs(trials, group, source):
    return ridge_fit(
        [
            (r["person"], r["sources"][source], r["target"][:, :, None])
            for r in trials
            if r["person"] != group and source in r["sources"]
        ],
        True,
    )


def runs(delta, times, rules):
    active = np.flatnonzero(
        np.isfinite(delta) & (abs(delta) >= rules.squat_symmetry_fail_min_deg)
    )
    split = (np.diff(active) > 1) | (np.diff(times[active]) > rules.max_gap_ms)
    intervals = []
    for block in np.split(active, np.flatnonzero(split) + 1):
        if not len(block):
            continue
        supported = np.flatnonzero(
            times[block] - times[block[0]] >= rules.stable_window_ms
        )
        if len(supported):
            first, confirmed, last = block[0], block[supported[0]], block[-1]
            intervals.append(
                [int(times[first]), int(times[confirmed]), int(times[last])]
            )
    return intervals


def verdict(delta, t, rules):
    _, cov, gap = temporal_support(delta[:, None], t)
    return (
        band(delta, t, rules)["verdict"]
        if cov >= 0.75 and gap is not None and gap <= 100
        else "unknown"
    )


def timed_row(r, delta, rules):
    optical = r["target"][:, 0] - r["target"][:, 1]
    t = r["t"]
    true_runs = runs(optical, t, rules)
    predicted_runs = runs(delta, t, rules)
    decision = verdict(delta, t, rules)
    if bool(true_runs) != (r["truth"] == "fail"):
        raise ValueError("Optical evidence different from registered result")

    def active(intervals):
        return (
            np.logical_or.reduce([(t >= a) & (t <= b) for a, _, b in intervals])
            if intervals
            else np.zeros(len(t), bool)
        )

    overlap = active(true_runs) & active(predicted_runs)
    return {
        **{k: r[k] for k in ("person", "recording", "frames", "truth")},
        "decision": decision,
        "optical_runs_ms": true_runs,
        "predicted_runs_ms": predicted_runs,
        "overlap_frames": int(overlap.sum()),
        "first_confirmation_offset_ms": predicted_runs[0][1] - true_runs[0][1]
        if true_runs and predicted_runs
        else None,
    }


def summary(rows):
    series = [
        (r["truth"], r["decision"], (r["frames"][1] - r["frames"][0]) / 30, r["person"])
        for r in rows
    ]
    matched = [r for r in rows if r["truth"] == r["decision"] == "fail"]
    return {
        "metrics": summarize(series),
        "localized_error_reps": sum(r["overlap_frames"] > 0 for r in matched),
        "detected_reference_errors": len(matched),
        "offset_ms_for_detected": sorted(
            r["first_confirmation_offset_ms"] for r in matched
        ),
        "rows": rows,
    }


def run(out):
    if out.exists():
        raise FileExistsError(out)
    rules = load_config(ROOT / "configs/experimental_shoulder_travel.json").rules
    trials, _ = frontal_trials(rules, retain_points=True)
    for r in trials:
        if "rgb" in r["sources"]:
            r["sources"]["rgb_z"] = depth_inputs(r)
    baseline = read(EVIDENCE / "continuous_symmetry.json")["methods"]
    results = {}
    substitutions = {
        "hips": (0, 1),
        "knees": (2, 3),
        "ankles": (4, 5),
        "all": tuple(range(6)),
    }
    for family, train, test in (
        ("per_leg", "rgb", "rgb"),
        ("per_leg", "projected", "rgb"),
        ("signed", "projected", "projected"),
        ("signed", "projected", "rgb"),
        ("signed", "rgb", "rgb"),
        ("signed", "rgb_z", "rgb_z"),
    ):
        method = f"{family}_{train}_to_{test}"
        eligible = [r for r in trials if test in r["sources"]]
        inputs = {"unaltered": []}
        if (family, train, test) == ("per_leg", "projected", "rgb"):
            inputs.update({key: [] for key in substitutions})
        folds = {}
        for person in sorted({r["person"] for r in eligible}):
            fit = fit_gap if family == "signed" else fit_legs
            predict, counts = fit(trials, person, train)
            folds[person] = {
                p: c // 2 if family == "signed" else c for p, c in counts.items()
            }
            if person in counts:
                raise ValueError("Held person used to fit model")
            for r in (r for r in eligible if r["person"] == person):
                for key, rows in inputs.items():
                    x = r["sources"][test]
                    if key != "unaltered":
                        mix = r["image"].copy()
                        joints = list(substitutions[key])
                        mix[:, joints] = r["optical_pixels"][:, joints]
                        x = frontal_features(mix, r["image_observed"])
                    if family == "per_leg":
                        pred = smooth_supported(predict(x)[:, :, 0])
                        delta = pred[:, 0] - pred[:, 1]
                    else:
                        delta = smooth_supported(predict(signed_features(x)))[:, 0]
                    rows.append(timed_row(r, delta, rules))
        panels = {key: summary(rows) for key, rows in inputs.items()}
        if family == "per_leg":
            original = baseline[f"{train}_to_{test}"]
            if panels["unaltered"]["metrics"] != original["metrics"]:
                raise ValueError("Previously measured per-leg outputs moved")
            if [r["decision"] for r in inputs["unaltered"]] != [
                r["decision"] for r in original["rows"]
            ]:
                raise ValueError(
                    "Per-leg predictions no longer reproduce trial by trial"
                )
        results[method] = {"training_observations": folds, "panels": panels}
    write_json(
        out,
        {
            "plan_sha256": sha256(PLAN),
            "continuous_sha256": sha256(EVIDENCE / "continuous_symmetry.json"),
            "timestamps": "Original camera PTS ms, [first frame, first sustained confirmation, last frame] inclusive, retrospective.",
            "methods": results,
        },
    )
    for name, method in results.items():
        for panel, data in method["panels"].items():
            m = data["metrics"]
            print(
                name,
                panel,
                round(m["macro_f1"], 4),
                m["confusion"],
                "localized",
                data["localized_error_reps"],
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    run(parser.parse_args().out)
