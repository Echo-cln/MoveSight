"""Check native bilateral angle observability on all eight preselected side Kinect squats."""

import argparse
from collections import Counter
from itertools import pairwise
from pathlib import Path

import numpy as np
from study_c_continuous_leg_optics import temporal_support
from study_c_fms_timed_depth import ADAPTER, SOURCES, native_data
from study_c_side_pushups import ROOT, load_config, read, sha256, write_json
from study_c_signed_knee_gap import runs, verdict

PLAN = ROOT / "configs/c_fms_side_knee_screen.json"


def knee(frame, indices):
    if len(frame["bodies"]) != 1:
        return np.nan
    body = frame["bodies"][0]
    if any(body["confidence_level"][i] < 2 for i in indices):
        return np.nan
    hip, knee, ankle = np.asarray([body["joint_positions"][i] for i in indices], float)
    a, b = hip - knee, ankle - knee
    lengths = np.linalg.norm([a, b], axis=1)
    if not np.isfinite(lengths).all() or min(lengths) <= 0:
        return np.nan
    return float(
        np.degrees(np.arccos(np.clip(a @ b / (lengths[0] * lengths[1]), -1.0, 1.0)))
    )


def run(cache, out):
    if out.exists():
        raise FileExistsError(out)
    rules = load_config(ROOT / "configs/experimental_shoulder_travel.json").rules
    rows = []
    for item in read(SOURCES)["rows"]:
        if item["task"] != "squat_expert":
            continue
        fs, ids, us, identity = native_data(item, cache)
        t = np.rint(np.asarray(us) / 1000).astype(int)
        angles = np.asarray(
            [[knee(f, (18, 19, 20)), knee(f, (22, 23, 24))] for f in fs]
        )
        if not identity:
            angles[:] = np.nan
        delta = angles[:, 0] - angles[:, 1]
        _, cov, gap = temporal_support(delta[:, None], t)
        if any(b - a != 1 for a, b in pairwise(ids)):
            raise ValueError(
                "The existing band scorer expects the verified contiguous frame IDs of this subset"
            )
        rows.append(
            {
                "person": item["person"],
                "episode": item["episode"],
                "source_json_sha256": item["json_sha256"],
                "frame_ids": [ids[0], ids[-1]],
                "frame_count": len(ids),
                "timestamp_usec": us,
                "left_right_observed": np.isfinite(angles).sum(axis=0).tolist(),
                "bilateral_observed": int(np.isfinite(delta).sum()),
                "coverage": cov,
                "maximum_outage_ms": gap,
                "signed_difference_deg": [
                    float(x) if np.isfinite(x) else None for x in delta
                ],
                "supported_error_windows_ms": runs(delta, t, rules),
                "native_sensor_band": verdict(delta, t, rules),
            }
        )
    counts = Counter(r["native_sensor_band"] for r in rows)
    write_json(
        out,
        {
            "plan_sha256": sha256(PLAN),
            "adapter_sha256": sha256(ADAPTER),
            "source_sha256": sha256(SOURCES),
            "note": "Single side Kinect screening only. No frontal RGB or independent optical reference in these files.",
            "counts": dict(counts),
            "rows": rows,
        },
    )
    print(
        counts, [(r["person"], r["bilateral_observed"], r["frame_count"]) for r in rows]
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cache", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    run(a.cache, a.out)
