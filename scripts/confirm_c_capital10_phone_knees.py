"""Evaluate the locked external phone participant from two local 12-second keypoint files."""

import argparse
import csv
from pathlib import Path

import numpy as np
from c_squat_optical_pelvis import capture_reference, optical_inventory
from report_c_effectiveness import summarize
from study_c_continuous_leg_optics import frontal_features, smooth_supported
from study_c_dual_squat import DIMS, align, optical_markers, smooth
from study_c_dual_squat import camera as front_camera
from study_c_frontal_knee_alignment import RULES
from study_c_profile_knee_transfer import (
    COCO,
    clock,
    gap,
    pixel_joints,
    profile_angles,
    screen,
)
from study_c_side_camera_squat import camera as side_camera
from study_c_side_pushups import ROOT, load_config, read, sha256, write_json
from study_c_temporal_optical_knees import (
    camera_trials,
    feature_sets,
    fit,
    signed_comparison,
)

PLAN = ROOT / "configs/c_capital10_frontal_confirmation.json"


def phone(path, person, view, seconds):
    # Verify records ignored by the six-joint front reader as well as those used for fitting.
    expected = 30 * seconds
    seen = set()
    with path.open(newline="", encoding="utf8") as stream:
        for r in csv.DictReader(stream):
            if (
                r["person"] != "0"
                or int(r["subject_id"]) != int(person)
                or r["view_type"] != view[0]
            ):
                raise ValueError("Unexpected participant or phone view")
            if r["action_type"].lower() not in {"蹲起", "squat"}:
                raise ValueError("Unexpected action")
            frame, joint = int(r["frame"]), int(r["keypoint"])
            if (
                not (0 <= frame < expected and 0 <= joint < 17)
                or (frame, joint) in seen
            ):
                raise ValueError("Invalid or repeated native phone keypoint")
            seen.add((frame, joint))
    if len(seen) != 17 * expected:
        raise ValueError("Incomplete native phone keypoint interval")
    if view == "front":
        return front_camera(path, person, seconds)
    return side_camera(path, person, seconds)[:, COCO]


def view_clock(raw, optical_height, rules):
    observed = (raw[:, [0, 1, 4, 5], 2] >= rules.min_visibility).all(axis=1)
    height = (raw[:, 4:, 1] - raw[:, :2, 1]).mean(axis=1)
    try:
        qa, lag, matches, _ = align(
            smooth(np.where(observed, height, np.nan)), smooth(optical_height[::4])
        )
    except ValueError as exc:
        return {"accepted": False, "reason": str(exc)}, []
    return qa, [
        (a, b, (a + lag) * 4, (b + lag + 1) * 4 - 1, turn * 4)
        for a, _, b, turn in matches
    ] if qa["accepted"] else []


def frozen_estimators(training, rules):
    fits = {}
    for group in ("REHAB24_only", "earlier_people"):
        subset = [
            r for r in training if group == "earlier_people" or r["source"] == "REHAB24"
        ]
        for method in ("static", "temporal"):
            coef, counts = fit(subset, method, rules.squat_symmetry_fail_min_deg)
            if "Capital/10" in counts or coef is None:
                raise ValueError(
                    "Prospective test subject leaked or missing training signal"
                )
            fits[group + "_" + method] = (method, coef, counts)
    return fits


def evaluate_view(person, view, raw, signals, height, cycles, models, rules):
    qa, matches = view_clock(raw, height, rules)
    rows, seen = [], set()
    for a, b, lo, hi, turn in matches:
        belongs = [
            i for i, r in enumerate(cycles) if r["frames"][0] <= turn <= r["frames"][1]
        ]
        if len(belongs) > 1 or (belongs and belongs[0] in seen):
            raise ValueError("One optical cycle was assigned twice")
        if belongs:
            seen.add(belongs[0])
        t = clock(a, b)
        ref, mask, _ = capture_reference(signals, lo, hi, 120, rules)
        xy, valid = pixel_joints(raw[a : b + 1], DIMS[-1], False)
        predictions = {}
        if view == "front":
            inputs = feature_sets(frontal_features(xy, valid))
            for name, (method, coef, _) in models.items():
                predictions[name] = smooth_supported((inputs[method] @ coef)[:, None])[
                    :, 0
                ]
        else:
            for name, angles in zip(
                ("all_legs", "separated_legs"), profile_angles(xy, valid), strict=True
            ):
                predictions[name] = gap(smooth_supported(angles))
        methods = {}
        for name, delta in predictions.items():
            pred = screen(delta, t, rules)
            methods[name] = {**pred, **signed_comparison(pred, mask[::4], t, rules)}
        rows.append(
            {
                "phone_frames": [a, b],
                "optical_frames": [lo, hi],
                "optical_turn": turn,
                "frozen_cycle_index": belongs[0] if belongs else None,
                "reference": ref,
                "methods": methods,
            }
        )
    methods = list(models) if view == "front" else ["all_legs", "separated_legs"]
    tables = {}
    for key, tag in [("anatomical", "agreement"), ("old", "consensus")]:
        tables[key] = {}
        for name in methods:
            series = []
            for r in rows:
                target = r["reference"][key][tag]
                target = target["verdict"] if key == "anatomical" else target
                a, b = r["phone_frames"]
                series.append(
                    (target, r["methods"][name]["decision"], (b - a) / 30, person)
                )
            tables[key][name] = summarize(series)
    return {
        "clock": qa,
        "matched": rows,
        "unmatched_frozen_optical_cycles": sorted(set(range(len(cycles))) - seen),
        "tables": tables,
    }


def run(extension, phones, out):
    if out.exists():
        raise FileExistsError(out)
    plan = read(PLAN)
    rules = load_config(RULES).rules
    person, seconds = plan["person"], plan["duration_seconds"]
    optical, capital = optical_inventory(extension, rules)
    cycles = [r for r in optical if r["source"] == "Capital" and r["person"] == person]
    opt_path = extension / "02_markerbased_data" / person / "Squat.trc"
    if sha256(opt_path) != plan["existing_optical_sha256"] or len(cycles) != 6:
        raise ValueError("External optical reference changed")
    pelvis, _, ankles = optical_markers(opt_path, seconds)
    height = pelvis[:, :, 1].mean(axis=1) - ankles[:, :, 1].mean(axis=1)
    estimators = frozen_estimators(camera_trials(capital, rules), rules)
    views, files = {}, {}
    for view, member in zip(("front", "side"), plan["source_members"], strict=True):
        path = phones / member
        raw = phone(path, person, view, seconds)
        views[view] = evaluate_view(
            person, view, raw, capital[person], height, cycles, estimators, rules
        )
        files[member] = {"sha256": sha256(path), "unpacked_bytes": path.stat().st_size}
    write_json(
        out,
        {
            "plan_sha256": sha256(PLAN),
            "optical_sha256": sha256(opt_path),
            "input_files": files,
            "frozen_optical_cycles": cycles,
            "training_counts": {k: v[2] for k, v in estimators.items()},
            "views": views,
        },
    )
    for view, v in views.items():
        print(
            view,
            v["clock"],
            "missing optical cycles",
            v["unmatched_frozen_optical_cycles"],
        )
        for name, metrics in v["tables"]["anatomical"].items():
            print(name, metrics["macro_f1"], metrics["confusion"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capital-extension", type=Path, required=True)
    parser.add_argument("--phones", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    run(args.capital_extension, args.phones, args.out)
