"""Transport the earlier three-person pixel correction to the two optical errors in Capital 10."""

import argparse
from pathlib import Path

import numpy as np
from c_squat_optical_pelvis import capture_reference
from report_c_effectiveness import summarize
from study_c_ankle_grounded_knees import (
    body_lengths,
    camera_decision,
    camera_rays,
    inverse,
)
from study_c_capital_cross_ankle import ANCHORS, EVIDENCE, LEG, PHONE10
from study_c_capital_upper_calibration import source_optical
from study_c_continuous_leg_optics import ridge_fit
from study_c_dual_squat import COCO, DIMS, camera
from study_c_frontal_context import pose_features
from study_c_frontal_joint_error_budget import (
    PLAN,
    basis,
    corrected,
    offsets,
    paired_inputs,
    phone_result,
)
from study_c_frontal_knee_alignment import RULES
from study_c_profile_knee_transfer import clock, pixel_joints
from study_c_projection_knee_ambiguity import project, quantiles
from study_c_side_camera_squat import supported_sizes
from study_c_side_pushups import load_config, read, sha256, write_json

CROSS = EVIDENCE / "capital_cross_ankle_stereo.json"
SOURCE = EVIDENCE / "frontal_joint_error_budget/summary.json"
METHOD = "shoulders"


def substitutions(measured, projected, learned):
    """Use identical detector visibility for the four pixel-substitution controls."""
    available = np.isfinite(measured).all(axis=2) & np.isfinite(projected).all(axis=2)
    for name, part in (
        ("raw", ()),
        ("hips", (0, 1)),
        ("knees", (2, 3)),
        ("hips_and_knees", (0, 1, 2, 3)),
    ):
        value = measured.copy()
        value[:, part] = projected[:, part]
        yield name, np.where(available[..., None], value, np.nan)
    yield "learned", np.where(available[..., None], learned, np.nan)


def optical_controls(measured, learned, xyz, halves, a, b, target, rules):
    t = clock(a, b)
    estimates = {
        side + "/" + k: np.full((len(t), 2), np.nan)
        for side in ANCHORS
        for k in ("raw", "hips", "knees", "hips_and_knees", "learned")
    }
    residuals = {
        side + "/" + k: np.full((len(t), 6), np.nan)
        for side in ANCHORS
        for k in ("raw", "learned")
    }
    for half in halves:
        lo, hi = max(a, half["frames"][0]), min(b, half["frames"][1])
        if not half["qualified"] or lo > hi:
            continue
        sl = slice(lo - a, hi - a + 1)
        world = xyz[sl]
        for side in ANCHORS:
            p = np.array(half["fits"][side]["matrix"])
            expected = project(p, world)
            for name, points in substitutions(measured[sl], expected, learned[sl]):
                key = side + "/" + name
                center, rays = camera_rays(p, points)
                angles = inverse(center, rays, world[:, 4:], *body_lengths(world))
                angles[~np.isfinite(points[:, 4:]).all(axis=2)] = np.nan
                estimates[key][sl] = angles
                if name in ("raw", "learned"):
                    residuals[key][sl] = np.linalg.norm(points - expected, axis=-1)
    return {
        "with_optical_ankles_and_lengths": {
            k: camera_decision(v, t, target, rules) for k, v in estimates.items()
        },
        "active_joint_residual_px": {
            k: {
                part: quantiles(d[target != 0, 2 * j : 2 * j + 2])
                for j, part in enumerate(LEG)
            }
            for k, d in residuals.items()
        }
        if (target != 0).any()
        else {},
    }


def run(extension, phones, out):
    if out.exists():
        raise FileExistsError(out)
    rules = load_config(RULES).rules
    earlier = [r for r in paired_inputs(extension, rules) if r["source"] == "REHAB24"]
    model, donors = ridge_fit(
        [(r["person"], r["inputs"][METHOD], offsets(r)) for r in earlier], False
    )
    cross = read(CROSS)["people"]["10"]
    old, frozen = read(SOURCE), read(PHONE10)
    if donors != old["fit_frames_per_person"]["all_rgb/shoulders"]:
        raise ValueError("The previously frozen pixel-correction training pool changed")
    member = "03_markerless_data/10/front/Squat.csv"
    path = phones / member
    trc = extension / "02_markerbased_data/10/Squat.trc"
    if not (
        sha256(path)
        == cross["phones"]["front"]["sha256"]
        == frozen["input_files"][member]["sha256"]
        and sha256(trc) == cross["optical_sha256"] == frozen["optical_sha256"]
    ):
        raise ValueError("Calibration, optical markers or phone prefix changed")
    raw = camera(path, "10", 12, joints=(*COCO, 5, 6))
    sizes, _ = supported_sizes(raw[:, :6], rules)
    if not sizes:
        raise ValueError("Unavailable camera canvases for the pixel-only condition")
    _, legs, signals = source_optical(trc, 12)
    fronts = frozen["views"]["front"]
    lag = cross["phones"]["front"]["lag"]
    if lag != fronts["clock"]["lag_frames"]:
        raise ValueError("Registered clock changed")
    rows = []
    for item in fronts["matched"]:
        a, b = item["phone_frames"]
        lo, hi = item["optical_frames"]
        if (lo, hi) != (4 * (a + lag), 4 * (b + lag + 1) - 1):
            raise ValueError("Mismatched per-repetition clocks")
        ref, mask, _ = capture_reference(signals, lo, hi, 120, rules)
        if ref != item["reference"]:
            raise ValueError("Changed optical reference")
        xy, valid = pixel_joints(raw[a : b + 1], DIMS[-1], False)
        raw_leg = np.where(valid[:, :6, None], xy[:, :6], np.nan)
        trial = {
            "time": clock(a, b),
            "ref_mask": mask[::4],
            "observed_xy": raw_leg,
            "basis": basis(raw_leg),
            "inputs": pose_features(xy, valid),
        }
        learned = corrected(trial, model, METHOD)
        rows.append(
            {
                "frames": [a, b],
                "optical_frames": [lo, hi],
                "truth": ref["anatomical"]["agreement"]["verdict"],
                "camera_only": {
                    k: phone_result(trial, v, sizes, rules)
                    for k, v in (("raw", raw_leg), ("learned", learned))
                },
                "diagnostic": {
                    label: optical_controls(
                        raw_leg,
                        learned,
                        world[lo : hi + 1 : 4],
                        cross["phones"]["front"]["halves"],
                        a,
                        b,
                        mask[::4],
                        rules,
                    )
                    for label, world in legs.items()
                },
            }
        )
    scores = {
        k: summarize(
            [
                (
                    r["truth"],
                    r["camera_only"][k]["decision"],
                    (r["frames"][1] - r["frames"][0]) / 30,
                    "Capital/10",
                )
                for r in rows
            ]
        )
        for k in ("raw", "learned")
    }
    write_json(
        out,
        {
            "source_plans_and_evidence": {
                p.name: sha256(p) for p in (PLAN, CROSS, PHONE10, SOURCE)
            },
            "training_leg_frames": donors,
            "compatible_sizes": sizes,
            "rows": rows,
            "camera_only_scores": scores,
        },
    )
    for k, metric in scores.items():
        print(k, metric["macro_f1"], metric["confusion"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capital-extension", type=Path, required=True)
    parser.add_argument("--phones", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    run(args.capital_extension, args.phones, args.out)
