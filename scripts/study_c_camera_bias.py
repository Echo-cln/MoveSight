"""Check whether an upright per-repetition offset separates independent camera knee errors."""

import gzip
import json
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path

import numpy as np
from study_c_frontal_rgb import (
    EVIDENCE,
    IMAGE_SIZE,
    ROOT,
    SetContext,
    current_result,
    knee_gap,
    load_capture,
    load_config,
    observed_band,
    read,
    write_json,
)


def sensitivity(poses, refs, baseline):
    cfg = load_config(ROOT / "configs/experimental_shoulder_travel.json")
    rules = cfg.rules
    detections = load_capture(poses)
    original = {(r["clip"], r["rep"]): r for r in read(baseline)["rows"]}
    rows = []
    with gzip.open(refs, "rt", encoding="utf8") as stream:
        next(stream)
        for line in stream:
            r = json.loads(line)
            key, first, last = r["clip"], r["first"], r["last"]
            raw = np.stack([detections[key][i] for i in range(first, last + 1)])
            times = np.rint(np.arange(first, last + 2) * 1000 / 30).astype(int)
            ctx = SetContext(
                key,
                "set",
                1,
                "squat",
                "manual",
                "squat_front_v1",
                ("squat_symmetry",),
                cfg.digest(),
                "offline",
            )
            xy = current_result(raw, first, times, ctx, cfg, components=True)
            base = original.pop((key, r["rep"]))
            if (
                xy["verdict"] != base["current_xy"]["verdict"]
                or xy["reason"] != base["current_xy"]["reason"]
            ):
                raise ValueError("Baseline changed")
            methods = {}
            seen = (
                (raw[:, :, 3] >= rules.min_visibility)
                & (raw[:, :, 4] >= rules.min_presence)
                & (raw[:, :, :2] >= 0).all(axis=2)
                & (raw[:, :, :2] <= 1).all(axis=2)
            ).all(axis=1)
            edge = (times[-1] - times[0]) * 0.2
            edges = (times[:-1] < times[0] + edge, times[:-1] >= times[-1] - edge)
            for m, points in (
                ("image_xyz", raw[:, :, :3] * [IMAGE_SIZE[0], IMAGE_SIZE[1], IMAGE_SIZE[0]]),
                ("model_world", raw[:, :, 5:]),
            ):
                signal = knee_gap(points)
                signal[~seen] = np.nan
                valid = np.isfinite(signal)
                bias = None
                if all(valid[e].mean() >= rules.min_valid_coverage for e in edges):
                    bias = float(np.median(signal[valid & (edges[0] | edges[1])]))
                score = observed_band(
                    signal - bias if bias is not None else np.full_like(signal, np.nan), times, rules
                )
                methods[m] = {
                    "standing_signed_offset_deg": None if bias is None else round(bias, 3),
                    "adjusted": score,
                }
            rows.append(
                {
                    "clip": key,
                    "rep": r["rep"],
                    "optical": base["reference"]["verdict"],
                    "components": xy,
                    "methods": methods,
                }
            )
    if original:
        raise ValueError("Missing baseline cases")
    table = {
        m: {
            kind: dict(
                Counter(r["methods"][m]["adjusted"]["verdict"] for r in rows if r["optical"] == kind)
            )
            for kind in ("pass", "fail", "unknown")
        }
        for m in ("image_xyz", "model_world")
    }
    return {"rows": rows, "tables": table}


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    if args.out.exists():
        p.error("Use a new output file")
    result = sensitivity(
        EVIDENCE / "frontal_poses.jsonl.gz",
        EVIDENCE / "frontal_optical.jsonl.gz",
        EVIDENCE / "frontal_results.json",
    )
    write_json(args.out, result)
    print(result["tables"])
