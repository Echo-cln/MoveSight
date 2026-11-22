"""Recover missing ear, knee and heel observations on the previously registered native frames."""

import argparse
import gzip
import json
import math
from pathlib import Path

from capture_c_floor_contours import EXTRA_REVIEW, MEMBERS, all_segments
from capture_c_floor_relative_depth import external_inputs
from capture_c_floor_support_chain import capture_archived, catalog
from confirm_c_external_floor import hmdb_frames, panel
from study_c_external_floor_panels import EVIDENCE, floor

PLAN = floor.ROOT / "configs/c_floor_ear_heel_chain.json"
HOME = EVIDENCE / "ear_heel"
EXTRA = (7, 8, 25, 26, 29, 30)
EXTERNAL = {
    "ucf": ("ucf_blind_review.json", "ucf_external_poses.jsonl.gz", "ucf"),
    "hmdb": ("hmdb_blind_review.json", "hmdb_external_poses.jsonl.gz", "hmdb"),
    "ucf_target": ("ucf_hip_group_review.json", "ucf_hip_group_poses.jsonl.gz", "ucf"),
    "kaggle": ("kaggle_new_review.json", "kaggle_new_poses.jsonl.gz", "kaggle_target"),
}


SOURCES = {
    **EXTERNAL,
    "kaggle_confirmation": (
        "chain_new_review.json",
        "chain_new_poses.jsonl.gz",
        "kaggle_confirmation",
    ),
}


def identity(name):
    if name == "mendeley":
        sources = {
            "episodes": floor.sha256(MEMBERS),
            "extra_episodes": floor.sha256(EXTRA_REVIEW),
        }
    else:
        review, poses, _ = SOURCES[name]
        sources = {
            "review": floor.sha256(EVIDENCE / review),
            "poses": floor.sha256(EVIDENCE / poses),
        }
    return {
        "kind": "ear_knee_heel_landmarks",
        "panel": name,
        "plan_sha256": floor.sha256(PLAN),
        **sources,
    }


def extra(detection, points, clip, frame, agrees):
    if not agrees or not points:
        return []
    x0, y0, x1, y1 = clip["roi"]
    w, h = frame[2:4]
    result = []
    for ix in EXTRA:
        p = detection.pose_landmarks[0][ix]
        data = [
            round((x0 + p.x * (x1 - x0)) / w, 7),
            round((y0 + p.y * (y1 - y0)) / h, 7),
            round(p.z * (x1 - x0), 5),
            round(p.visibility, 7),
            round(p.presence, 7),
        ]
        if not all(map(math.isfinite, data)):
            return []
        result.append(data)
    return result


def capture(name, model, cache, out, workers):
    paths = None
    if name == "mendeley":
        segments = all_segments()
    else:
        review, poses, area = SOURCES[name]
        clips, _ = panel(EVIDENCE / review)
        paths = {k: cache / area / v.get("file", k + ".avi") for k, v in clips.items()}
        segments = external_inputs(EVIDENCE / review, EVIDENCE / poses)
    capture_archived(
        model,
        out,
        workers,
        catalog(segments),
        identity(name),
        extra,
        {
            "joints": list(EXTRA),
            "fields": [
                "x_normalized",
                "y_normalized",
                "z_crop_pixels",
                "visibility",
                "presence",
            ],
        },
        paths=paths,
        frame_reader=hmdb_frames if name == "hmdb" else None,
    )


def load(name):
    with gzip.open(HOME / (name + ".jsonl.gz"), "rt", encoding="utf8") as f:
        header = json.loads(next(f))
        expected = {
            **identity(name),
            "model_sha256": floor.MODEL_SHA,
            "joints": list(EXTRA),
        }
        if any(header.get(k) != v for k, v in expected.items()):
            raise ValueError("Additional joints disagree with the locked sources")
        records = {}
        for line in f:
            key, i, t, agrees, values = json.loads(line)
            if (
                key not in header["movies"]
                or (key, i) in records
                or (
                    values
                    and (
                        not agrees
                        or len(values) != len(EXTRA)
                        or any(
                            len(p) != 5 or not all(map(math.isfinite, p))
                            for p in values
                        )
                    )
                )
            ):
                raise ValueError("Invalid native landmark observation")
            records[key, i] = (t, dict(zip(EXTRA, values)))
    for key, meta in header["movies"].items():
        if sum(k == key for k, _ in records) != meta["unique_action_frames"]:
            raise ValueError("Incomplete extra observation set")
    return records


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("panel", choices=["mendeley", *SOURCES])
    p.add_argument("--model", type=Path, required=True)
    p.add_argument("--cache", type=Path, default=floor.ROOT / "outputs/c_external_200m")
    p.add_argument("--out", type=Path)
    p.add_argument("--workers", type=int, default=3)
    a = p.parse_args()
    capture(
        a.panel, a.model, a.cache, a.out or HOME / (a.panel + ".jsonl.gz"), a.workers
    )
