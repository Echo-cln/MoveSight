"""Recover MediaPipe relative depth at verified native frames of the floor benchmark."""

import argparse
import gzip
import json
import math
from pathlib import Path

from capture_c_floor_contours import EXTRA_REVIEW, MEMBERS, all_segments
from capture_c_floor_support_chain import capture_archived, catalog
from study_c_side_pushups import JOINTS, MODEL_SHA, ROOT, sha256

PLAN = ROOT / "configs/c_floor_relative_depth.json"


def depths(detection, points, clip, frame, agrees):
    if not agrees or not points:
        return []
    width = clip["roi"][2] - clip["roi"][0]
    values = [detection.pose_landmarks[0][j].z * width for j in JOINTS]
    return [round(v, 5) for v in values] if all(map(math.isfinite, values)) else []


def identity():
    return dict(kind="relative_landmark_depth", plan_sha256=sha256(PLAN),
                membership_sha256=sha256(MEMBERS), last_review_sha256=sha256(EXTRA_REVIEW))


def load_depths(path):
    with gzip.open(path, "rt", encoding="utf8") as fp:
        header = json.loads(next(fp))
        if (any(header.get(k) != v for k, v in identity().items())
                or header["model_sha256"] != MODEL_SHA or header["joints"] != list(JOINTS)):
            raise ValueError("Relative-depth capture does not match the frozen sources")
        records = {}
        for line in fp:
            key, i, t, agrees, v = json.loads(line)
            if ((key, i) in records or key not in header["movies"] or
                    v and (not agrees or len(v) != len(JOINTS) or not all(map(math.isfinite, v)))):
                raise ValueError("Conflicting or invalid depth observation")
            records[key, i] = t, dict(zip(JOINTS, v))
        for key, info in header["movies"].items():
            if sum(k == key for k, _ in records) != info["unique_action_frames"]:
                raise ValueError("Incomplete depth observations")
    return records


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--workers", type=int, default=3)
    args = p.parse_args()
    capture_archived(args.model, args.out, args.workers, catalog(all_segments()), identity(), depths,
                     {"joints": list(JOINTS), "units": "crop-normalized z multiplied by crop width in pixels"})
