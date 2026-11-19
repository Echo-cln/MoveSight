"""Locate discrepancies between two depth devices without using legs for registration."""

import argparse
from pathlib import Path

import numpy as np
from study_c_continuous_leg_optics import EVIDENCE
from study_c_fms_timed_depth import SOURCES, native_data
from study_c_side_pushups import ROOT, read, sha256, write_json

PLAN = ROOT / "configs/c_fms_four_geometry_check.json"
TORSO = [0, 1, 2, 3, 5, 12, 26]
ARMS = [6, 7, 13, 14]
LOWER = [18, 22, 19, 23, 20, 24]


def observed(frames, identity):
    result = {}
    for f in frames:
        xyz = np.full((32, 3), np.nan)
        if len(f["bodies"]) == 1 and identity:
            body = f["bodies"][0]
            v = np.asarray(body["joint_positions"], float)
            mask = (np.asarray(body["confidence_level"]) >= 2) & np.isfinite(v).all(
                axis=1
            )
            xyz[mask] = v[mask]
        result[f["frame_id"]] = xyz
    return result


def rigid(source, target):
    a, b = source.reshape(-1, 3), target.reshape(-1, 3)
    ok = np.isfinite(a).all(axis=1) & np.isfinite(b).all(axis=1)
    a, b = a[ok], b[ok]
    if len(a) < 4:
        raise ValueError("Insufficient common torso observations")
    ac, bc = a.mean(axis=0), b.mean(axis=0)
    u, s, vt = np.linalg.svd((a - ac).T @ (b - bc))
    if s[1] <= 1e-6 * s[0]:
        raise ValueError("Collinear registration anchors")
    det = np.linalg.det(u @ vt)
    rot = u @ np.diag([1, 1, np.sign(det)]) @ vt
    shift = bc - ac @ rot
    return rot, shift, len(a)


def middle(v):
    ok = v[np.isfinite(v)]
    return float(np.median(ok)) if len(ok) else None


def run(cache, paired, clock, out):
    q = read(paired)
    if q["clock_index_sha256"] != sha256(clock):
        raise ValueError("Pairing changed")
    skels = {
        r["person"]: r for r in read(SOURCES)["rows"] if r["task"] == "squat_expert"
    }
    fronts = {r["person"]: r["front_skeleton"] for r in read(clock)["people"]}
    result = []
    for r in q["people"]:
        p = r["person"]
        meta = fronts[p]
        fs, _, _, single = native_data(
            {
                "member": {"name": Path(meta["name"]).name},
                "json_sha256": meta["unpacked_sha256"],
            },
            cache / "four",
        )
        front = observed(fs, single)
        ss, _, _, single = native_data(skels[p], cache)
        side = observed(ss, single)
        common = [v for v in r["rows"] if v["front_id"] is not None]
        a = np.stack([side[v["side_id"]] for v in common])
        b = np.stack([front[v["front_id"]] for v in common])
        ids = np.asarray([v["ideal"] for v in common])
        second = ids > (min(ids) + max(ids)) / 2
        dif = np.full_like(b, np.nan)
        folds = []
        for mask in (second, ~second):
            rot, shift, count = rigid(a[~mask][:, TORSO], b[~mask][:, TORSO])
            dif[mask] = a[mask] @ rot + shift - b[mask]
            folds.append(
                {
                    "train_ideal_range": [int(ids[~mask][0]), int(ids[~mask][-1])],
                    "eval_ideal_range": [int(ids[mask][0]), int(ids[mask][-1])],
                    "paired_torso_observations": count,
                    "rotation": rot.tolist(),
                    "translation_mm": shift.tolist(),
                }
            )
        residual = np.linalg.norm(dif, axis=2)
        windows = []
        for w in r["tested_side_windows"]:
            where = np.array([v["side_id"] in w["side_frames"] for v in common])
            conf = [v for v in common if round(v["side_usec"] / 1000) == w["ms"][1]]
            confirm = conf[0] if conf else {}
            # Native Azure Kinect +Z points away from the depth camera.
            depth = a[where, 22:25, 2] - a[where, 18:21, 2]
            windows.append(
                {
                    "side_frames": [w["side_frames"][0], w["side_frames"][-1]],
                    "matched_frames": int(where.sum()),
                    "side_more_flexed": w["more_flexed"],
                    "front_gap_at_side_confirmation_deg": confirm.get("front_gap"),
                    "side_gap_at_confirmation_deg": confirm.get("side_gap"),
                    "right_minus_left_z_mm_hip_knee_ankle": [
                        middle(depth[:, j]) for j in range(3)
                    ],
                    "joint_disagreement_mm_hips_knees_ankles_LR": [
                        middle(residual[where, j]) for j in LOWER
                    ],
                    "unseen_arm_joints_median_mm": middle(residual[where][:, ARMS]),
                }
            )
        result.append(
            {
                "person": p,
                "folds": folds,
                "all_held_arm_median_mm": middle(residual[:, ARMS]),
                "all_held_torso_median_mm": middle(residual[:, TORSO]),
                "windows": windows,
            }
        )
    write_json(
        out,
        {
            "plan_sha256": sha256(PLAN),
            "paired_sha256": sha256(paired),
            "clock_sha256": sha256(clock),
            "people": result,
        },
    )
    for r in result:
        print(
            r["person"],
            round(r["all_held_arm_median_mm"], 1),
            [
                (
                    round(w["right_minus_left_z_mm_hip_knee_ankle"][1]),
                    [
                        round(v) if v is not None else None
                        for v in w["joint_disagreement_mm_hips_knees_ankles_LR"]
                    ],
                )
                for w in r["windows"]
            ],
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cache", type=Path, required=True)
    p.add_argument("--paired", type=Path, default=EVIDENCE / "fms_four_native.json")
    p.add_argument("--clock", type=Path, default=EVIDENCE / "fms_four_clock.json")
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    if a.out.exists():
        raise FileExistsError(a.out)
    run(a.cache, a.paired, a.clock, a.out)
