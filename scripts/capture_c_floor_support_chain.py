"""Extract bilateral knees and foot indices on the reviewed floor frames, checking the original track."""

import argparse
import gzip
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from study_c_external_floor_panels import EVIDENCE, floor, inputs

PLAN = floor.ROOT / "configs/c_floor_support_chain.json"
MEMBERS = EVIDENCE / "floor_evidence_frame_transfer.json"
EXTRA = (25, 26, 31, 32)


def catalog(segments=None):
    if segments is None:
        segments = inputs()
    movies = {}
    for _, key, clip, segment, _ in segments:
        entry = movies.setdefault(key, (clip, {}))
        if any(entry[0][k] != clip[k] for k in ("source_sha256", "roi", "head_side")):
            raise ValueError("Clip identity, crop or direction changed")
        for f in segment:
            if entry[1].setdefault(f[0], f) != f:
                raise ValueError("Shared native frame has conflicting observations")
    return movies


def capture_archived(
    model_path, out, workers, movies, header, measure, fields, *, masks=False,
    paths=None, frame_reader=None
):
    import mediapipe as mp
    import numpy as np

    if out.exists() or workers < 1:
        raise ValueError("Expected a new output path and at least one worker")
    if floor.sha256(model_path) != floor.MODEL_SHA:
        raise ValueError("MediaPipe Lite model differs from original extraction")
    if paths is None:
        paths = {key: item[0] for key, item in floor.inventory().items()}
    if frame_reader is None:
        frame_reader = floor.decoded_frames

    def capture_movie(key):
        clip, expected = movies[key]
        path = paths[key]
        if floor.sha256(path) != clip["source_sha256"]:
            raise ValueError("Movie contents changed: " + key)
        x0, y0, x1, y1 = clip["roi"]
        result = []
        options = mp.tasks.vision.PoseLandmarkerOptions(
            base_options=mp.tasks.BaseOptions(model_asset_path=str(model_path)),
            running_mode=mp.tasks.vision.RunningMode.VIDEO,
            num_poses=1,
            output_segmentation_masks=masks,
        )
        with mp.tasks.vision.PoseLandmarker.create_from_options(options) as tracker:
            for i, t, image in frame_reader(path, 0, max(expected)):
                w, h = image.size
                patch = np.ascontiguousarray(image.crop(clip["roi"]).convert("RGB"))
                det = tracker.detect_for_video(
                    mp.Image(image_format=mp.ImageFormat.SRGB, data=patch), t
                )
                if i not in expected:
                    continue
                idx, pts, width, height, old = expected[i]
                if (idx, pts, width, height) != (i, t, w, h):
                    raise ValueError(f"Source geometry or clock differs at {key}/{i}")
                current = {}
                if det.pose_landmarks:
                    for j in (*floor.JOINTS, *EXTRA):
                        p = det.pose_landmarks[0][j]
                        current[j] = [
                            round((x0 + p.x * (x1 - x0)) / w, 7),
                            round((y0 + p.y * (y1 - y0)) / h, 7),
                            round(p.visibility, 7),
                            round(p.presence, 7),
                        ]
                agrees = {j: current[j] for j in floor.JOINTS if j in current} == old
                new = measure(det, current, clip, expected[i], agrees)
                result.append([key, i, t, agrees, new])
        if [r[1] for r in result] != sorted(expected):
            raise ValueError("Missing source frame in " + key)
        print(key, len(result), sum(r[3] for r in result), flush=True)
        return result

    header = {
        **header,
        "model_sha256": floor.MODEL_SHA,
        "mediapipe": mp.__version__,
        **fields,
        "movies": {
            k: {
                "sha256": v[0]["source_sha256"],
                "roi": v[0]["roi"],
                "unique_action_frames": len(v[1]),
            }
            for k, v in sorted(movies.items())
        },
    }
    with (
        floor.pose_output(out) as stream,
        ThreadPoolExecutor(max_workers=workers) as pool,
    ):

        def save(value):
            stream.write(
                (
                    json.dumps(value, separators=(",", ":"), allow_nan=False) + "\n"
                ).encode()
            )

        save(header)
        for values in pool.map(capture_movie, sorted(movies)):
            for rec in values:
                save(rec)


def capture(model_path, out, workers):
    def extra(det, current, clip, frame, agrees):
        return [current[j] for j in EXTRA] if agrees and current else []

    header = {
        "kind": "floor_support_chain",
        "plan_sha256": floor.sha256(PLAN),
        "reviewed_rows_sha256": floor.sha256(MEMBERS),
    }
    capture_archived(
        model_path, out, workers, catalog(), header, extra, {"joints": list(EXTRA)}
    )


def read_tracks(path):
    records = {}
    with gzip.open(path, "rt", encoding="utf-8") as f:
        header = json.loads(next(f))
        if (
            header["kind"],
            header["plan_sha256"],
            header["reviewed_rows_sha256"],
            header["model_sha256"],
            header["joints"],
        ) != (
            "floor_support_chain",
            floor.sha256(PLAN),
            floor.sha256(MEMBERS),
            floor.MODEL_SHA,
            list(EXTRA),
        ):
            raise ValueError("Unexpected landmark extraction or population")
        for line in f:
            k, i, t, matched, extra = json.loads(line)
            if (
                k not in header["movies"]
                or (k, i) in records
                or len(extra) not in (0, len(EXTRA))
                or any(len(point) != 4 for point in extra)
                or (extra and not matched)
            ):
                raise ValueError("Invalid or repeated support-chain observation")
            records[k, i] = (t, matched, dict(zip(EXTRA, extra)))
    for k, meta in header["movies"].items():
        if sum(key == k for key, _ in records) != meta["unique_action_frames"]:
            raise ValueError("Incomplete support-chain extraction")
    return header, records


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--workers", type=int, default=3)
    args = p.parse_args()
    capture(args.model, args.out, args.workers)
