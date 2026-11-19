"""Measure cross-person transfer of signed knee differences after the Capital 10 confirmation."""

import argparse
from collections import defaultdict
from math import ceil, sqrt
from pathlib import Path

import numpy as np
from c_squat_optical_pelvis import capture_reference, optical_inventory
from confirm_c_capital10_phone_knees import PLAN as PHONE_PLAN
from confirm_c_capital10_phone_knees import phone
from report_c_effectiveness import summarize
from study_c_continuous_leg_optics import frontal_features, smooth_supported
from study_c_dual_squat import DIMS
from study_c_frontal_knee_alignment import RULES
from study_c_profile_knee_transfer import clock, pixel_joints, screen
from study_c_side_pushups import ROOT, load_config, read, sha256, write_json
from study_c_temporal_optical_knees import (
    camera_trials,
    feature_sets,
    fit,
    signed_comparison,
)

PLAN = ROOT / "configs/c_two_positive_phone_transfer.json"
EXTERNAL = ROOT / "docs/C/evidence/effectiveness/capital10_phone_confirmation.json"


def add_phone(trials, folder, capital, rules):
    frozen, plan = read(EXTERNAL), read(PHONE_PLAN)
    member = plan["source_members"][0]
    if (
        any(r["person"] == "Capital/10" for r in trials)
        or sha256(folder / member) != frozen["input_files"][member]["sha256"]
    ):
        raise ValueError("Duplicate test recording or changed phone keypoints")
    raw = phone(folder / member, "10", "front", plan["duration_seconds"])
    for row in frozen["views"]["front"]["matched"]:
        a, b = row["phone_frames"]
        lo, hi = row["optical_frames"]
        ref, marked, target = capture_reference(capital["10"], lo, hi, 120, rules)
        if ref != row["reference"]:
            raise ValueError("Previously frozen reference differs")
        x = frontal_features(*pixel_joints(raw[a : b + 1], DIMS[-1], False))
        trials.append(
            {
                "source": "Capital",
                "person": "Capital/10",
                "recording": "10_front_Squat",
                "frames": [a, b],
                "time": clock(a, b),
                "features": feature_sets(x),
                "motion": x.mean(axis=1)[:, [4, 5, 9]],
                "target": target[::4],
                "truth": {
                    "original": ref["old"]["consensus"],
                    "anatomical": ref["anatomical"]["agreement"]["verdict"],
                },
                "ref_mask": marked[::4],
            }
        )


def neighbor_features(trial):
    motion = trial["motion"]
    speed = np.full_like(motion, np.nan)
    for i in range(len(motion)):
        radius = min(i, len(motion) - i - 1, 3)
        interval = motion[i - radius : i + radius + 1]
        if np.isfinite(interval).all():
            speed[i] = (interval[-1] - interval[0]) / (2 * radius) if radius else 0.0
    return np.column_stack((trial["features"]["temporal"], motion, speed))


def fit_neighbors(training):
    from scipy.spatial.distance import cdist

    chunks = defaultdict(list)
    for r in training:
        x, y = r["neighbors"], r["target"]
        good = np.isfinite(x).all(axis=1) & np.isfinite(y)
        if good.any():
            chunks[r["person"]].append(np.column_stack((x[good], y[good])))
    donors = {p: np.concatenate(v) for p, v in chunks.items()}
    neighbors = []
    if donors:
        features = np.concatenate([d[:, :-1] for d in donors.values()])
        scale = np.sqrt(np.mean(features**2, axis=0))
        scale[scale < 1e-8] = 1.0
        for donor in donors.values():
            u, y = donor[:, :-1] / scale, donor[:, -1]
            reflection = u.copy()
            reflection[:, :-6] *= -1
            neighbors.append(
                (np.vstack((u, reflection)), np.r_[y, -y], ceil(sqrt(len(y))))
            )

    def estimate(query):
        good = np.isfinite(query).all(axis=1)
        result = np.full(len(query), np.nan)
        if not donors or not good.any():
            return result
        x = query[good] / scale
        total, weight = np.zeros(len(x)), np.zeros(len(x))
        for donor, y, k in neighbors:
            distances = cdist(x, donor, metric="sqeuclidean")
            threshold = np.partition(distances, k - 1, axis=1)[:, k - 1 : k]
            use = distances <= threshold
            count = use.sum(axis=1)
            mean_dist = np.where(use, distances, 0).sum(axis=1) / count
            w = 1 / np.maximum(mean_dist, 1e-8)
            total += w * (use @ y) / count
            weight += w
        result[good] = total / weight
        return result

    return estimate, {p: len(d) for p, d in sorted(donors.items())}


def run(extension, phones, out):
    if out.exists():
        raise FileExistsError(out)
    rules = load_config(RULES).rules
    _, capital = optical_inventory(extension, rules)
    trials = camera_trials(capital, rules)
    add_phone(trials, phones, capital, rules)
    for r in trials:
        r["neighbors"] = neighbor_features(r)
    rows, folds = [], {}
    frozen = {
        tuple(r["phone_frames"]): r["methods"]["earlier_people_temporal"]
        for r in read(EXTERNAL)["views"]["front"]["matched"]
    }
    for person in sorted({r["person"] for r in trials}):
        held = [r for r in trials if r["person"] == person]
        source = held[0]["source"]
        predictions = [
            {
                "person": person,
                "source": source,
                "frames": r["frames"],
                "truth": r["truth"],
                "truth_primary": r["truth"].get("anatomical", r["truth"]["original"]),
                "methods": {},
            }
            for r in held
        ]
        for split in ("same_source", "both_sources"):
            training = [
                r
                for r in trials
                if r["person"] != person
                and (split == "both_sources" or r["source"] == source)
            ]
            coef, counts = fit(training, "temporal", rules.squat_symmetry_fail_min_deg)
            nonlinear, donors = fit_neighbors(training)
            if person in counts or person in donors:
                raise ValueError("Query person present in training")
            folds[person + "/" + split] = {
                "temporal": counts,
                "neighbors_native_frames": donors,
            }
            for r, output in zip(held, predictions, strict=True):
                x = r["features"]["temporal"]
                ridge = x @ coef if coef is not None else np.full(len(x), np.nan)
                for mode, raw in (
                    ("temporal", ridge),
                    ("neighbors", nonlinear(r["neighbors"])),
                ):
                    pred = screen(
                        smooth_supported(raw[:, None])[:, 0], r["time"], rules
                    )
                    metrics = {
                        **pred,
                        **signed_comparison(pred, r["ref_mask"], r["time"], rules),
                    }
                    if (
                        person == "Capital/10"
                        and (split, mode)
                        == (
                            "both_sources",
                            "temporal",
                        )
                        and metrics != frozen.pop(tuple(r["frames"]))
                    ):
                        raise ValueError(
                            "Failed to reproduce the prospective held-person result"
                        )
                    output["methods"][split + "_" + mode] = metrics
        rows.extend(predictions)
    if frozen:
        raise ValueError("A prospective repetition was omitted")
    tables = {}
    for source in sorted({r["source"] for r in rows}):
        panel = [r for r in rows if r["source"] == source]
        tables[source] = {
            name: summarize(
                [
                    (
                        r["truth_primary"],
                        r["methods"][name]["decision"],
                        (r["frames"][1] - r["frames"][0]) / 30,
                        r["person"],
                    )
                    for r in panel
                ]
            )
            for name in panel[0]["methods"]
        }
    write_json(
        out,
        {
            "plan_sha256": sha256(PLAN),
            "external_sha256": sha256(EXTERNAL),
            "training": folds,
            "tables": tables,
            "rows": rows,
        },
    )
    for src, table in tables.items():
        for name, stats in table.items():
            group = [
                r["methods"][name]
                for r in rows
                if r["source"] == src and r["truth_primary"] == "fail"
            ]
            print(
                src,
                name,
                stats["macro_f1"],
                stats["confusion"],
                sum(m["same_side_frames"] for m in group),
                "/",
                sum(m["native_reference_active_camera_frames"] for m in group),
                "sustained",
                sum(m["sustained_same_side"] for m in group),
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capital-extension", type=Path, required=True)
    parser.add_argument("--phones", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    run(args.capital_extension, args.phones, args.out)
