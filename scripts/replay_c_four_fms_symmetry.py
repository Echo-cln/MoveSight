"""Replay the approved front RGB sequences through C's public squat symmetry entry point."""

import argparse
from collections import Counter
from pathlib import Path

import numpy as np
from report_c_effectiveness import summarize
from study_c_continuous_leg_optics import EVIDENCE
from study_c_frontal_knee_alignment import RULES
from study_c_frontal_rgb import SetContext, current_result
from study_c_side_pushups import load_config, read, sha256, write_json

from movesight.coaching._core.config import PROFILES


def run(out):
    poses_file = EVIDENCE / "fms_four_poses.json"
    paired_file = EVIDENCE / "fms_four_native.json"
    pose = read(poses_file)
    if pose["native_sha256"] != sha256(paired_file):
        raise ValueError("Kinect and front RGB were not paired to this acquisition")
    cfg = load_config(RULES)
    rows = []
    for r in read(paired_file)["people"]:
        ids = r["front_ids"]
        n = len(ids)
        t = [round(v / 1000) for v in r["front_times_usec"]]
        raw = np.full((n, 6, 5), np.nan)
        selected = set()
        for det in (v for v in pose["rows"] if v["person"] == r["person"]):
            j = det["ordinal"] - 1
            if (
                j in selected
                or ids[j] != det["front_frame"]
                or t[j] != det["timestamp_ms"]
            ):
                raise ValueError("Duplicate or mistimed photograph")
            selected.add(j)
            if det["points"]:
                raw[j] = det["points"]
        profile = "squat_front_v1"
        exercise, checks = PROFILES[profile]
        ctx = SetContext(
            "fms-" + r["person"],
            "front",
            1,
            exercise,
            "manual",
            profile,
            checks,
            cfg.digest(),
            "offline",
        )
        check = current_result(
            raw, ids[0], [*t, t[-1] + 1], ctx, cfg, frame_ids=ids, public=True
        )
        ref = r["side_band"] if r["side_band"] == r["front_band"] else "unknown"
        rows.append(
            {
                "person": r["person"],
                "frame_ids": [ids[0], ids[-1]],
                "native_clock_ms": [t[0], t[-1]],
                "received_images": len(selected),
                "explicit_empty_rgb_inputs": n - len(selected),
                "side_reference": r["side_band"],
                "front_reference": r["front_band"],
                "consensus": ref,
                "duration_seconds": (
                    r["front_times_usec"][-1] - r["front_times_usec"][0]
                )
                / 1e6,
                "check": check,
            }
        )
    metrics = {
        ref: summarize(
            [
                (r[ref], r["check"]["verdict"], r["duration_seconds"], r["person"])
                for r in rows
            ]
        )
        for ref in ("side_reference", "front_reference", "consensus")
    }
    write_json(
        out,
        {
            "config_digest": cfg.digest(),
            "poses_sha256": sha256(poses_file),
            "native_sha256": sha256(paired_file),
            "scope": "Public C engine with offline author episode bounds and the recorded millisecond clock; no external A/B/D participants.",
            "rows": rows,
            "metrics": metrics,
        },
    )
    print(Counter((r["check"]["verdict"], r["check"]["reason"]) for r in rows))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    if a.out.exists():
        raise FileExistsError(a.out)
    run(a.out)
