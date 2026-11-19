"""Learn camera-to-anatomical joint offsets only from independently checked other people."""

import argparse
import json
from pathlib import Path

import numpy as np
from c_squat_optical_pelvis import capture_reference
from report_c_effectiveness import summarize
from study_c_capital10_joint_errors import CROSS, METHOD, SOURCE
from study_c_capital_cross_ankle import ANCHORS, EARLIER, EVIDENCE, recordings
from study_c_capital_upper_calibration import source_optical
from study_c_continuous_leg_optics import ridge_fit
from study_c_dual_squat import COCO, DIMS, camera
from study_c_frontal_context import pose_features
from study_c_frontal_joint_error_budget import (
    basis,
    corrected,
    offsets,
    paired_inputs,
    phone_result,
)
from study_c_frontal_knee_alignment import RULES
from study_c_profile_knee_transfer import clock, pixel_joints
from study_c_projection_knee_ambiguity import project
from study_c_side_camera_squat import supported_sizes
from study_c_side_pushups import ROOT, load_config, read, sha256, write_json

PLAN = ROOT / "configs/c_capital_camera_donor_transfer.json"
TEN = EVIDENCE / "capital10_joint_errors.json"
UPPER = EVIDENCE / "capital10_upper_calibration.json"


def targets(legs, lag, old, crossed):
    n = len(legs["bell"]) // 4
    target = np.full((n, 6, 2), np.nan)
    sources = []
    for original, extra in zip(old, crossed, strict=True):
        if original["test_frames"] != extra["frames"]:
            raise ValueError("Camera half or temporal boundaries differ")
        if original["models"]["perspective"]["passed"]:
            matrices = [original["models"]["perspective"]["matrix"]]
            source = "upper"
        elif extra["qualified"]:
            matrices = [extra["fits"][side]["matrix"] for side in ANCHORS]
            source = "cross_ankle"
        else:
            sources.append("unavailable")
            continue
        a, b = extra["frames"]
        ids = np.arange(a, b + 1)
        ids = ids[((ids + lag) >= 0) & ((ids + lag) < n)]
        native = (ids + lag) * 4
        target[ids] = np.mean(
            [
                project(np.asarray(p), xyz[native])
                for p in matrices
                for xyz in legs.values()
            ],
            axis=0,
        )
        sources.append(source)
    return target, sources


def run(extension, phones, out):
    if out.exists():
        raise FileExistsError(out)
    rules = load_config(RULES).rules
    rehab = [r for r in paired_inputs(extension, rules) if r["source"] == "REHAB24"]
    old = read(EARLIER / "summary.json")
    crossed = read(CROSS)
    frozen_ten = read(TEN)
    original_rows = SOURCE.parent / "repetitions.jsonl"
    if (
        sha256(original_rows) != read(SOURCE)["rows_sha256"]
        or sha256(CROSS) != frozen_ten["source_plans_and_evidence"][CROSS.name]
    ):
        raise ValueError("Earlier model or camera calibration changed")
    comparison = {
        (r["person"], *r["frames"]): r["methods"]["learned_shoulders/image_only"]
        for r in map(json.loads, original_rows.read_bytes().splitlines())
        if r["source"] == "Capital"
    }
    comparison.update(
        {
            ("Capital/10", *r["frames"]): r["camera_only"]["learned"]
            for r in frozen_ten["rows"]
        }
    )
    data, provenance = [], {}
    for who, sec, optical, views, reps in recordings(extension, phones):
        file, lag = views["front"]
        previous = (
            old["camera_checks"][who + "/front"]["halves"]
            if who != "10"
            else read(UPPER)["views"]["front"]["halves"]
        )
        current = crossed["people"][who]
        if current["optical_sha256"] != sha256(optical) or current["phones"]["front"][
            "sha256"
        ] != sha256(file):
            raise ValueError("Inconsistent camera or optical source")
        _, legs, signals = source_optical(optical, sec)
        target, provenance[who] = targets(
            legs, lag, previous, current["phones"]["front"]["halves"]
        )
        raw = camera(file, who, sec, joints=(*COCO, 5, 6))
        sizes, _ = supported_sizes(raw[:, :6], rules)
        for row in reps:
            a, b = row["frames"]
            lo, hi = row["optical_frames"]
            if (lo, hi) != ((a + lag) * 4, (b + lag + 1) * 4 - 1):
                raise ValueError("Phone and optical frames differ")
            ref, mask, _ = capture_reference(signals, lo, hi, 120, rules)
            truth = ref["anatomical"]["agreement"]["verdict"]
            if truth != row["reference"]:
                raise ValueError("Changed reference")
            xy, valid = pixel_joints(raw[a : b + 1], DIMS[-1], False)
            measured = np.where(valid[:, :6, None], xy[:, :6], np.nan)
            data.append(
                {
                    "person": "Capital/" + who,
                    "frames": [a, b],
                    "sizes": sizes,
                    "truth": truth,
                    "inputs": pose_features(xy, valid),
                    "observed_xy": measured,
                    "basis": basis(measured),
                    "projected": target[a : b + 1],
                    "ref_mask": mask[::4],
                    "time": clock(a, b),
                }
            )
    folds, rows = {}, []
    for who in sorted({r["person"] for r in data}):
        other = [r for r in data if r["person"] != who]
        held = [r for r in data if r["person"] == who]
        local = [
            {k: r[k] for k in ("person", "frames", "truth", "sizes")}
            | {"predictions": {}}
            for r in held
        ]
        for mode, donors in (
            ("rehab", rehab),
            ("other_phones", other),
            ("both", rehab + other),
        ):
            fit, counts = ridge_fit(
                [(r["person"], r["inputs"][METHOD], offsets(r)) for r in donors], False
            )
            if who in counts or not counts:
                raise ValueError(
                    "Test participant entered training or no eligible donor"
                )
            folds[who + "/" + mode] = counts
            for r, pred in zip(held, local, strict=True):
                xy = corrected(r, fit, METHOD)
                result = phone_result(r, xy, r["sizes"], rules)
                if mode == "rehab" and result != comparison.pop((who, *r["frames"])):
                    raise ValueError(
                        "Earlier real phone predictions were not reproduced"
                    )
                pred["predictions"][mode] = result
        rows.extend(local)
    if comparison:
        raise ValueError("Incomplete prior comparison")
    tables = {}
    for k in ("rehab", "other_phones", "both"):
        table = summarize(
            [
                (
                    r["truth"],
                    r["predictions"][k]["decision"],
                    (r["frames"][1] - r["frames"][0]) / 30,
                    r["person"],
                )
                for r in rows
            ]
        )
        table["same_side_frames"] = sum(
            r["predictions"][k]["same_side_frames"]
            for r in rows
            if r["truth"] == "fail"
        )
        tables[k] = table
        print(k, table["macro_f1"], table["confusion"], table["same_side_frames"])
    write_json(
        out,
        {
            "sha256": {p.name: sha256(p) for p in (PLAN, CROSS, TEN, UPPER, SOURCE)},
            "training_projection_by_phone_half": provenance,
            "folds_leg_observations": folds,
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
