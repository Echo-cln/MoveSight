"""Train on phase-offset legs from other people, then test real simultaneous bilateral errors."""

import argparse
from pathlib import Path

import numpy as np
from c_squat_optical_pelvis import optical_inventory
from report_c_effectiveness import summarize
from study_c_capital_cross_ankle import recordings
from study_c_capital_upper_calibration import source_optical
from study_c_continuous_leg_optics import (
    frontal_features,
    frontal_trials,
    smooth_supported,
)
from study_c_dual_squat import DIMS, camera
from study_c_frontal_knee_alignment import RULES
from study_c_frontal_rgb import EVIDENCE as RGB_EVIDENCE
from study_c_frontal_rgb import load_capture
from study_c_profile_knee_transfer import gap, pixel_joints, screen
from study_c_projection_knee_ambiguity import angle
from study_c_side_pushups import ROOT, load_config, read, sha256, write_json
from study_c_temporal_optical_knees import (
    camera_trials,
    feature_sets,
    fit,
    signed_comparison,
)
from study_c_two_positive_phone_transfer import add_phone

PLAN = ROOT / "configs/c_squat_paired_leg_training.json"
EARLIER = ROOT / "docs/C/evidence/effectiveness/two_positive_phone_transfer.json"
SHIFTS = (-6, -3, 0, 3, 6)


def paired(observed, angles, shift):
    """Keep both original legs and targets inside this repetition; no wrap at its boundaries."""
    n = len(observed)
    if angles.shape != (n, 2) or observed.ndim != 3 or observed.shape[1] != 2:
        raise ValueError(
            "Left/right features and optical angles must share the same clock"
        )
    first, last = max(0, -shift), min(n, n - shift)
    if first >= last:
        return np.empty((0, 2, observed.shape[2])), np.empty(0)
    left, right = slice(first, last), slice(first + shift, last + shift)
    features = np.stack((observed[left, 0], observed[right, 1]), axis=1)
    return features, angles[left, 0] - angles[right, 1]


def leg_series(rules, extension, phones):
    result = {}
    recorded, _ = frontal_trials(rules, retain_points=True)
    captures = load_capture(RGB_EVIDENCE / "frontal_poses.jsonl.gz")
    for r in recorded:
        if "rgb" not in r["sources"]:
            continue
        a, b = r["frames"]
        conf = np.stack([captures[r["recording"]][i][:, 3] for i in range(a, b + 1)])
        x = frontal_features(r["image"], r["image_observed"] & (conf >= 0.75))
        result["REHAB24/" + r["person"], a, b] = x, r["target"]
    for who, sec, optical, views, reps in recordings(extension, phones):
        path, lag = views["front"]
        raw = camera(path, who, sec)
        _, legs, _ = source_optical(optical, sec)
        angles = np.mean(
            [angle(xyz[:, :2], xyz[:, 2:4], xyz[:, 4:]) for xyz in legs.values()],
            axis=0,
        )
        for rep in reps:
            a, b = rep["frames"]
            lo, hi = rep["optical_frames"]
            if (lo, hi) != (4 * (a + lag), 4 * (b + 1 + lag) - 1):
                raise ValueError("Clock differs from the paired phone reference")
            x = frontal_features(*pixel_joints(raw[a : b + 1], DIMS[-1], False))
            result["Capital/" + who, a, b] = x, angles[lo : hi + 1 : 4]
    return result


def score(records, method):
    measures = summarize(
        [
            (
                r["reference"],
                r[method]["decision"],
                (r["frames"][1] - r["frames"][0]) / 30,
                r["person"],
            )
            for r in records
        ]
    )
    positive = [r[method] for r in records if r["reference"] == "fail"]
    for k in (
        "same_side_frames",
        "opposite_side_frames",
        "native_reference_active_camera_frames",
        "sustained_same_side",
    ):
        measures[k] = sum(r[k] for r in positive)
    return measures


def run(extension, phones, out):
    if out.exists():
        raise FileExistsError(out)
    rules = load_config(RULES).rules
    _, signals = optical_inventory(extension, rules)
    trials = camera_trials(signals, rules)
    add_phone(trials, phones, signals, rules)
    by_leg = leg_series(rules, extension, phones)
    previous = {(r["person"], *r["frames"]): r for r in read(EARLIER)["rows"]}
    augment = []
    for r in trials:
        key = r["person"], *r["frames"]
        observed, angles = by_leg.pop(key)
        np.testing.assert_allclose(gap(angles), r["target"], rtol=0, atol=1e-7)
        np.testing.assert_allclose(
            feature_sets(observed)["temporal"],
            r["features"]["temporal"],
            rtol=0,
            atol=1e-10,
        )
        for shift in SHIFTS:
            if shift == 0:
                continue
            legs, target = paired(observed, angles, shift)
            if len(target):
                augment.append(
                    {
                        "person": r["person"],
                        "features": feature_sets(legs),
                        "target": target,
                    }
                )
    if by_leg or len(previous) != len(trials):
        raise ValueError("Missing or duplicate real repetition")
    groups = sorted({r["person"] for r in trials})
    rows, folds = [], {}
    for who in groups:
        held = [r for r in trials if r["person"] == who]
        local = [
            {
                "person": who,
                "source": r["source"],
                "frames": r["frames"],
                "reference": r["truth"].get("anatomical", r["truth"]["original"]),
            }
            for r in held
        ]
        for method, train in (
            ("simultaneous", trials),
            ("with_offsets", trials + augment),
        ):
            coef, counts = fit(
                [r for r in train if r["person"] != who],
                "temporal",
                rules.squat_symmetry_fail_min_deg,
            )
            if coef is None or who in counts:
                raise ValueError("Incomplete held-person training")
            folds[who + "/" + method] = counts
            for r, rec in zip(held, local, strict=True):
                pred = r["features"]["temporal"] @ coef
                obs = screen(smooth_supported(pred[:, None])[:, 0], r["time"], rules)
                detail = {
                    **obs,
                    **signed_comparison(obs, r["ref_mask"], r["time"], rules),
                }
                if method == "simultaneous":
                    old = previous.pop((who, *r["frames"]))
                    if (
                        detail != old["methods"]["both_sources_temporal"]
                        or rec["reference"] != old["truth_primary"]
                    ):
                        raise ValueError("Earlier real-pair transfer did not reproduce")
                rec[method] = detail
        rows.extend(local)
    if previous:
        raise ValueError("A previous repetition was omitted")
    tables = {}
    for field, labels in (
        ("source", sorted({r["source"] for r in rows})),
        ("person", groups),
    ):
        tables[field] = {}
        for label in labels:
            subset = [r for r in rows if r[field] == label]
            tables[field][label] = {
                m: score(subset, m) for m in ("simultaneous", "with_offsets")
            }
            if field == "source":
                for m, t in tables[field][label].items():
                    print(
                        label,
                        m,
                        t["macro_f1"],
                        t["false_positive"],
                        t["rejected_known"],
                        t["same_side_frames"],
                        t["native_reference_active_camera_frames"],
                        t["sustained_same_side"],
                    )
    write_json(
        out,
        {
            "plan_sha256": sha256(PLAN),
            "previous_sha256": sha256(EARLIER),
            "training": folds,
            "tables": tables,
            "rows": rows,
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capital-extension", type=Path, required=True)
    parser.add_argument("--phones", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    run(args.capital_extension, args.phones, args.out)
