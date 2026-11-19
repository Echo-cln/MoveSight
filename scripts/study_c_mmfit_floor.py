"""Replay C 0.9.2 on visually screened MM-Fit windows or rebuild the pose fixture."""

import gzip
import hashlib
import json
from argparse import ArgumentParser
from fractions import Fraction
from pathlib import Path

from replay_c_floor_sets import compare_requests, replay_set
from study_c_side_pushups import (
    CHECKS,
    JOINTS,
    MODEL_SHA,
    ROOT,
    SetContext,
    load_config,
    pose_output,
    read,
    score_rep,
    semantic_hash,
    sha256,
    summarize,
    write_json,
)

EVIDENCE = ROOT / "docs/C/evidence/stance_followup"
SOURCES = EVIDENCE / "mmfit_sources.json"
LABEL_FILES = ("mmfit_first_labels.json", "mmfit_remaining_labels.json")
DEFAULT_POSES = EVIDENCE / "mmfit_poses.jsonl.gz"
CACHE = ROOT / "data/public/c_mmfit_windows"


def locked_windows():
    sources = read(SOURCES)["sessions"]
    labels = {}
    for name in LABEL_FILES:
        panel = read(EVIDENCE / name)["sessions"]
        if labels.keys() & panel.keys():
            raise ValueError("A session belongs to two review panels")
        labels.update(panel)
    if set(labels) != set(sources):
        raise ValueError("Source manifest and reviewed recordings differ")
    windows = {}
    for session, clip in sorted(labels.items()):
        source = sources[session]
        if clip["person"] != source["person"]:
            raise ValueError("Incorrect source participant")
        intervals = {(v["first"], v["last"]): v for v in source["windows"]}
        if clip["status"] == "excluded":
            if not all(any(lo <= i <= hi for lo, hi in intervals) for i in clip["review_frames"]):
                raise ValueError("Excluded clip cites an unavailable source frame")
            continue
        if clip["status"] not in ("primary", "diagnostic") or clip["head_side"] not in ("left", "right"):
            raise ValueError("Invalid scoring stratum or facing direction")
        x0, y0, x1, y1 = clip["roi"]
        if not (0 <= x0 < x1 <= source["width"] and 0 <= y0 < y1 <= source["height"]):
            raise ValueError("Crop outside verified source")
        if {(v["first"], v["last"]) for v in clip["windows"]} != set(intervals):
            raise ValueError("A scored session must account for every decoded window")
        for window in clip["windows"]:
            first, last = window["first"], window["last"]
            previous = first - 1
            for rep in window["reps"]:
                start, bottom, end = (rep[k] for k in ("first", "bottom", "last"))
                if not previous < start < bottom < end < last:
                    raise ValueError("Overlapping cycle or missing exclusive closing timestamp")
                if rep["range"] not in ("pass", "shallow", "unknown") or rep["trunk"] not in (
                    "straight",
                    "sag",
                    "pike",
                    "unknown",
                ):
                    raise ValueError("Invalid reference subtype")
                for field in ("range_frames", "trunk_frames"):
                    if not rep[field] or not all(start <= i <= end for i in rep[field]):
                        raise ValueError("Reference evidence outside repetition")
                previous = end
            key = f"{session}_{first}"
            windows[key] = (session, source, clip, window, intervals[first, last]["decoded_rgb24_sha256"])
    return labels, windows


def timestamp(source, frame):
    # frame zero is the movie's first displayed frame, even if the stream starts at a nonzero PTS.
    return round(
        1000 * (source["start_pts"] * Fraction(source["time_base"]) + frame / Fraction(source["rate"]))
    )


def feedback_window(key, clip, window, frames, cfg):
    base = window["first"]
    reps = [
        (n, {"first": r["first"] - base, "last": r["last"] - base}) for n, r in enumerate(window["reps"], 1)
    ]
    times = [f[1] for f in frames[reps[0][1]["first"] : reps[-1][1]["last"] + 2]]
    groups = []
    for ack in ("displayed", "no_ack"):
        continuous = replay_set(key, clip, frames, reps, cfg, ack)
        alone = [r for item in reps for r in replay_set(key, clip, frames, [item], cfg, ack)]
        suppressed, added = compare_requests(alone, continuous, times, ack, cfg.feedback)

        def source_frames(items):
            return [
                dict(
                    {k: v for k, v in r.items() if k != "frame"},
                    source_frame=r["frame"] + base,
                    rep_source_first=window["reps"][r["rep"] - 1]["first"],
                )
                for r in items
            ]

        groups.append(
            {
                "simulated_ack": ack,
                "isolated_requests": len(alone),
                "issued": source_frames(continuous),
                "suppressed": source_frames(suppressed),
                "added": source_frames(added),
            }
        )
    return {
        "window": key,
        "stratum": clip["status"],
        "person": clip["person"],
        "repetitions": len(reps),
        "groups": groups,
    }


def capture(args, windows, identity):
    import mediapipe as mp
    import numpy as np
    from PIL import Image

    if sha256(args.model) != MODEL_SHA:
        raise ValueError("Unexpected Lite model")
    options = mp.tasks.vision.PoseLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=str(args.model)),
        running_mode=mp.tasks.vision.RunningMode.VIDEO,
        num_poses=1,
    )
    with pose_output(args.poses) as stream:

        def emit(row):
            stream.write((json.dumps(row, allow_nan=False, separators=(",", ":")) + "\n").encode())

        emit({"identity": identity, "mediapipe": mp.__version__})
        for key, (session, src, clip, window, expected_rgb) in windows.items():
            digest = hashlib.sha256()
            x0, y0, x1, y1 = clip["roi"]
            w, h = src["width"], src["height"]
            with mp.tasks.vision.PoseLandmarker.create_from_options(options) as model:
                for i in range(window["first"], window["last"] + 1):
                    with Image.open(args.cache / session / f"{i}.png") as frame:
                        if frame.size != (w, h) or frame.mode != "RGB":
                            raise ValueError("Expected original RGB24 frame")
                        digest.update(frame.tobytes())
                        pixels = np.ascontiguousarray(frame.crop(clip["roi"]))
                    pts = timestamp(src, i)
                    result = model.detect_for_video(
                        mp.Image(image_format=mp.ImageFormat.SRGB, data=pixels), pts
                    )
                    points = []
                    if result.pose_landmarks:
                        for j in JOINTS:
                            p = result.pose_landmarks[0][j]
                            points.append(
                                [
                                    round((x0 + p.x * (x1 - x0)) / w, 7),
                                    round((y0 + p.y * (y1 - y0)) / h, 7),
                                    round(p.visibility, 7),
                                    round(p.presence, 7),
                                ]
                            )
                    emit([key, i, pts, points])
            if digest.hexdigest() != expected_rgb:
                raise ValueError("Decoded movie window differs from locked RGB: " + key)


def pose_identity(labels):
    return {
        "schema": 1,
        "joints": list(JOINTS),
        "model": MODEL_SHA,
        "labels": semantic_hash(labels),
        "sources": semantic_hash(read(SOURCES)),
    }


def load_window_poses(path, windows, identity):
    captured = {key: [] for key in windows}
    with gzip.open(path, "rt", encoding="utf8") as stream:
        header = json.loads(next(stream))
        if header["identity"] != identity:
            raise ValueError("Pose archive does not match the reviewed inputs")
        for line in stream:
            key, i, pts, points = json.loads(line)
            _, src, _, window, _ = windows[key]
            local = len(captured[key])
            if (
                i != window["first"] + local
                or pts != timestamp(src, i)
                or len(points) not in (0, len(JOINTS))
            ):
                raise ValueError("Missing, duplicated or mistimed pose frame")
            captured[key].append((local, pts, src["width"], src["height"], dict(zip(JOINTS, points))))
    for key, (_, _, _, window, _) in windows.items():
        if len(captured[key]) != window["last"] - window["first"] + 1:
            raise ValueError("Truncated pose window")
    return header, captured


def score(args, windows, identity):
    cfg = load_config(ROOT / "configs/experimental_shoulder_travel.json")
    header, captured = load_window_poses(args.poses, windows, identity)
    rows, cues = [], []
    for key, (session, src, clip, window, _) in windows.items():
        base = window["first"]
        if args.cues:
            cues.append(feedback_window(key, clip, window, captured[key], cfg))
        ctx = SetContext(
            key, "set", 1, "pushup", "manual", "pushup_side_v1", CHECKS, cfg.digest(), "offline"
        )
        for index, rep in enumerate(window["reps"], 1):
            detail = score_rep(
                captured[key], clip, rep["first"] - base, rep["last"] - base, ctx, cfg, index
            )
            turn = detail.pop("measured_turn_frame")
            rows.append(
                dict(
                    session=session,
                    person_group=src["person"],
                    window_first=base,
                    stratum=clip["status"],
                    support=clip["support"],
                    source_first=rep["first"],
                    source_last=rep["last"],
                    measured_turn_source_frame=None if turn is None else base + turn,
                    reference={k: rep[k] for k in ("bottom", "range", "trunk")},
                    **detail,
                )
            )
    report = {
        "config": cfg.digest(),
        "poses_sha256": sha256(args.poses),
        "identity": identity,
        "mediapipe": header["mediapipe"],
        "primary": summarize([r for r in rows if r["stratum"] == "primary"]),
        "diagnostic": summarize([r for r in rows if r["stratum"] == "diagnostic"]),
        "repetitions": rows,
    }
    if args.out.exists():
        raise FileExistsError(args.out)
    write_json(args.out, report)
    if args.cues:
        write_json(args.cues, {"config": cfg.digest(), "poses_sha256": sha256(args.poses), "windows": cues})
    print(json.dumps(report["primary"]))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=CACHE)
    parser.add_argument("--poses", type=Path, default=DEFAULT_POSES)
    parser.add_argument(
        "--model", type=Path, help="Rebuild a new pose archive from the locked local RGB windows"
    )
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--cues",
        type=Path,
        help="Replay each window as one set under two simulated acknowledgement conditions",
    )
    args = parser.parse_args()
    labels, windows = locked_windows()
    identity = pose_identity(labels)
    outputs = [args.out] + ([args.cues] if args.cues else [])
    if (
        any(path.exists() for path in outputs)
        or len({p.resolve() for p in [args.poses, *outputs]}) != len(outputs) + 1
    ):
        parser.error("Choose separate new output paths")
    if args.model:
        capture(args, windows, identity)
    score(args, windows, identity)
