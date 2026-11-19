"""Recover the first-frame image/matrix correspondence independently in four Move4D scans."""

import argparse
import json
from pathlib import Path

import numpy as np
from fetch_c_move4d_views import CAM_IDS, HEADER
from study_c_side_pushups import ROOT, sha256, write_json


def run(cache, out):
    from scipy.optimize import linear_sum_assignment

    if out.exists():
        raise FileExistsError(out)
    rows = []
    for person in ("001", "002", "006", "007"):
        kpfile = next(cache.glob(f"TDB_{person}_*__SQUATS__KP3D.trc"))
        kp = np.loadtxt(kpfile, skiprows=6, max_rows=1)[2:].reshape(33, 3)
        prefix = (
            cache
            / ("ranges" if person == "001" else "ranges_" + person)
            / "0_163999.partial"
        )
        raw = prefix.read_bytes()
        captures = {}
        for m in HEADER.finditer(raw):
            frame, cam = map(int, m.groups())
            if frame:
                continue
            end = raw.find(b"}", m.end())
            if end >= 0:
                captures[cam] = json.loads(raw[m.start() : end + 1])
        if set(captures) != set(CAM_IDS):
            raise ValueError("Expected all 48 cameras from source frame zero")
        cameras = [captures[i] for i in range(48)]
        mats = np.array([r["proj_matrix"] for r in cameras]).reshape(-1, 3, 4)
        pts = np.array([r["keypoints_scores"] for r in cameras]).reshape(-1, 33, 3)
        projected = mats @ np.column_stack((kp, np.ones(len(kp)))).T
        xy = (projected[:, :2] / projected[:, 2:]).transpose(0, 2, 1)
        errors = np.linalg.norm(pts[:, None, :, :2] - xy[None, :, :, :], axis=3)
        reliable = (pts[:, :, 2] > 0.7) & ~(kp == -1).all(axis=1)[None, :]
        costs = np.nanmedian(np.where(reliable[:, None, :], errors, np.nan), axis=2)
        observed, assigned = linear_sum_assignment(costs)
        fixed = costs[observed, CAM_IDS]
        rows.append(
            {
                "person": person,
                "partial_sha256": sha256(prefix),
                "trc_sha256": sha256(kpfile),
                "matches_registered_mapping": bool(np.array_equal(assigned, CAM_IDS)),
                "per_camera_identity_px": np.diag(costs).tolist(),
                "per_camera_registered_px": fixed.tolist(),
                "median_identity_px": float(np.median(np.diag(costs))),
                "median_registered_px": float(np.median(fixed)),
                "optimal_calibration_ids": assigned.tolist(),
            }
        )
    write_json(
        out,
        {
            "plan_sha256": sha256(ROOT / "configs/c_move4d_camera_order.json"),
            "rows": rows,
            "mapping_image_id_to_matrix_id": CAM_IDS,
        },
    )
    print(
        [
            (r["person"], r["matches_registered_mapping"], r["median_registered_px"])
            for r in rows
        ]
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cache", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    run(args.cache, args.out)
