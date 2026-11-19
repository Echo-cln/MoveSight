"""Capture six detector joints from continuous, subject-cropped REHAB24 camera 17 RGB."""

import csv
import json
from argparse import ArgumentParser
from pathlib import Path

from fetch_c_camera_evidence import DIRECTORY, LOCK
from study_c_side_pushups import MODEL_SHA, ROOT, decoded_frames, pose_output, sha256

ROI = (300, 0, 1380, 1080)
IMAGE_SIZE = (1920, 1080)
JOINTS = (23, 24, 25, 26, 27, 28)
CONTEXT_JOINTS = (11, 12, 29, 30, 31, 32)
SEGMENTS = ROOT / "data/public/rehab24/Segmentation.csv"
SEG_SHA = "72c70bc7e56eafb132452a850f7a56d21c3cb4a602bab1e98370f9b606567100"
FIELDS = ("x", "y", "z", "visibility", "presence", "world_x", "world_y", "world_z")


def segments():
    if sha256(SEGMENTS) != SEG_SHA:
        raise ValueError("Camera segmentation has changed")
    with SEGMENTS.open(encoding="utf-8-sig", newline="") as stream:
        return [
            r
            for r in csv.DictReader(stream, delimiter=";")
            if r["exercise_id"] == "6" and r["cam17_orientation"] == "front" and r["mocap_erroneous"] == "0"
        ]


def capture(model_path, out, *, mirror=False, with_context=False):
    import mediapipe as mp
    import numpy as np
    from PIL import Image

    if sha256(model_path) != MODEL_SHA:
        raise ValueError("Unexpected pose detector")
    clips = json.loads(LOCK.read_text(encoding="utf8"))["camera"]["members"]
    by_rep = segments()
    options = mp.tasks.vision.PoseLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=str(model_path)),
        running_mode=mp.tasks.vision.RunningMode.VIDEO,
        num_poses=1,
    )
    joints = JOINTS + CONTEXT_JOINTS if with_context else JOINTS
    # These MediaPipe pairs have an odd left index immediately before the right index.
    source_joints = tuple(j + (1 if j % 2 else -1) for j in joints) if mirror else joints
    with pose_output(out) as stream:

        def emit(row):
            stream.write((json.dumps(row, separators=(",", ":"), allow_nan=False) + "\n").encode())

        emit(
            {
                "version": 1,
                "model": MODEL_SHA,
                "mediapipe": mp.__version__,
                "roi": ROI,
                "size": IMAGE_SIZE,
                "joints": joints,
                "fields": FIELDS,
                "segments": SEG_SHA,
                "media": {name: row["sha256"] for name, row in clips.items()},
                **({"horizontal_flip_corrected": True} if mirror else {}),
            }
        )
        for name, row in sorted(clips.items()):
            source = DIRECTORY / "camera" / Path(name).name
            if sha256(source) != row["sha256"]:
                raise ValueError("Changed RGB source: " + name)
            key = source.name.split("-")[0]
            windows = [r for r in by_rep if r["video_id"] == key]
            keep = {i for r in windows for i in range(int(r["first_frame"]), int(r["last_frame"]) + 2)}
            last = max(keep)
            with mp.tasks.vision.PoseLandmarker.create_from_options(options) as model:
                for i, pts, img in decoded_frames(source, 0, last):
                    if img.size != IMAGE_SIZE or pts != round(i * 1000 / 30):
                        raise ValueError(f"Unexpected camera timeline at {key}/{i}")
                    # The fixed square contains the participant and stays clear of the assistant.
                    cropped = img.crop(ROI).resize((540, 540))
                    if mirror:
                        cropped = cropped.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
                    rgb = np.ascontiguousarray(cropped)
                    result = model.detect_for_video(
                        mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), pts
                    )
                    if i not in keep:
                        continue
                    points = []
                    if result.pose_landmarks and result.pose_world_landmarks:
                        for j in source_joints:
                            p, w = result.pose_landmarks[0][j], result.pose_world_landmarks[0][j]
                            coords = (
                                (ROI[0] + 1080 * (1.0 - p.x if mirror else p.x)) / 1920,
                                p.y,
                                p.z * 1080 / 1920,
                                p.visibility,
                                p.presence,
                                -w.x if mirror else w.x,
                                w.y,
                                w.z,
                            )
                            points.append([round(v, 7) for v in coords])
                    emit([key, i, pts, points])
            if i != last:
                raise ValueError("Incomplete RGB recording: " + key)
            print(key, len(windows), len(keep), flush=True)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--mirror", action="store_true", help="Flip RGB before inference and restore original coordinates")
    args = parser.parse_args()
    capture(args.model, args.out, mirror=args.mirror)
