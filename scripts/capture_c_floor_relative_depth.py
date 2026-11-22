"""Recover MediaPipe relative depth at verified native frames of the floor benchmark."""

import argparse
import gzip
import json
import math
from pathlib import Path

from capture_c_floor_contours import EXTRA_REVIEW, MEMBERS, all_segments
from capture_c_floor_support_chain import capture_archived, catalog
from confirm_c_external_floor import hmdb_frames, panel
from study_c_side_pushups import JOINTS, MODEL_SHA, ROOT, load_poses, read, sha256

PLAN = ROOT / "configs/c_floor_relative_depth.json"


def depths(detection, points, clip, frame, agrees):
    if not agrees or not points:
        return []
    width = clip["roi"][2] - clip["roi"][0]
    values = [detection.pose_landmarks[0][j].z * width for j in JOINTS]
    return [round(v, 5) for v in values] if all(map(math.isfinite, values)) else []


def identity():
    return dict(
        kind="relative_landmark_depth",
        plan_sha256=sha256(PLAN),
        membership_sha256=sha256(MEMBERS),
        last_review_sha256=sha256(EXTRA_REVIEW),
    )


def load_depths(path, expected=None):
    with gzip.open(path, "rt", encoding="utf8") as fp:
        header = json.loads(next(fp))
        if (
            any(header.get(k) != v for k, v in (expected or identity()).items())
            or header["model_sha256"] != MODEL_SHA
            or header["joints"] != list(JOINTS)
        ):
            raise ValueError("Relative-depth capture does not match the frozen sources")
        records = {}
        for line in fp:
            key, i, t, agrees, v = json.loads(line)
            if (
                (key, i) in records
                or key not in header["movies"]
                or v
                and (
                    not agrees
                    or len(v) != len(JOINTS)
                    or not all(map(math.isfinite, v))
                )
            ):
                raise ValueError("Conflicting or invalid depth observation")
            records[key, i] = t, dict(zip(JOINTS, v))
        for key, info in header["movies"].items():
            if sum(k == key for k, _ in records) != info["unique_action_frames"]:
                raise ValueError("Incomplete depth observations")
    return records


def external_inputs(review, poses, *, with_closing=False):
    clips, sources = panel(review)
    tracks = load_poses(poses, clips, sources)
    for key, clip in clips.items():
        for ref in clip["reps"]:
            yield (
                "external",
                key,
                clip,
                tracks[key][ref["first"] : ref["last"] + 1 + with_closing],
                key,
            )


def external_identity(review, poses):
    return dict(
        kind="external_relative_landmark_depth",
        plan_sha256=sha256(PLAN),
        review_sha256=sha256(review),
        poses_sha256=sha256(poses),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--workers", type=int, default=3)
    p.add_argument("--review", type=Path)
    p.add_argument("--poses", type=Path)
    p.add_argument("--cache", type=Path)
    args = p.parse_args()
    fields = {
        "joints": list(JOINTS),
        "units": "crop-normalized z multiplied by crop width in pixels",
    }
    if args.review or args.poses or args.cache:
        if not (args.review and args.poses and args.cache):
            p.error("External movies require --review, --poses and --cache")
        clips, _ = panel(args.review)
        paths = {
            k: args.cache / clip.get("file", k + ".avi") for k, clip in clips.items()
        }
        hmdb = read(args.review).get("plan_sha256") == sha256(
            ROOT / "configs/c_hmdb_floor_confirmation.json"
        )
        capture_archived(
            args.model,
            args.out,
            args.workers,
            catalog(external_inputs(args.review, args.poses)),
            external_identity(args.review, args.poses),
            depths,
            fields,
            paths=paths,
            frame_reader=hmdb_frames if hmdb else None,
        )
    else:
        capture_archived(
            args.model,
            args.out,
            args.workers,
            catalog(all_segments()),
            identity(),
            depths,
            fields,
        )
