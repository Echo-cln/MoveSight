"""Export real PoseFrame data for offline A/B/C integration."""
import argparse
from collections import Counter
from contextlib import ExitStack
from dataclasses import asdict
import json
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile
from time import monotonic_ns, sleep
from uuid import uuid4

from movesight.contracts.models import SCHEMA_VERSION, SourceSpec

from .pose import VIEWS, MediaPipePoseEngine, PoseError, PoseSettings
from .source import RGBFrameSource, SourceError


def _save_preview(path: Path, frame, pose) -> None:
    import cv2
    import mediapipe as mp

    image = cv2.cvtColor(frame.rgb, cv2.COLOR_RGB2BGR)
    height, width = image.shape[:2]
    pixels = {
        i: (round(p.x * (width - 1)), round(p.y * (height - 1)))
        for i, p in enumerate(pose.landmarks)
        if p is not None and p.visibility >= 0.5 and 0 <= p.x <= 1 and 0 <= p.y <= 1
        and (p.presence is None or p.presence >= 0.5)
    }
    for edge in mp.tasks.vision.PoseLandmarksConnections.POSE_LANDMARKS:
        if edge.start in pixels and edge.end in pixels:
            cv2.line(image, pixels[edge.start], pixels[edge.end], (65, 210, 255), 2)
    for point in pixels.values():
        cv2.circle(image, point, 3, (20, 145, 245), -1)
    label = f"frame {pose.meta.frame_id} | {pose.meta.t_ms} ms | {pose.tracking_status}"
    cv2.putText(image, label, (12, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (20, 145, 245), 2)
    # Encode before writing so Windows paths with non-ASCII characters work.
    ok, encoded = cv2.imencode(".png", image)
    if not ok:
        raise RuntimeError("Could not encode the PNG preview")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(encoded.tobytes())


def _export(args) -> None:
    settings = PoseSettings(
        exercise=args.exercise, view=args.view, smoothing_ms=0.0 if args.no_smoothing else 35.0
    )
    resolved = [p.resolve() for p in (args.input, args.model, args.out, args.preview) if p is not None]
    if len(resolved) != len(set(resolved)):
        raise ValueError("Video, model, JSONL and preview paths must be distinct")
    if args.preview and args.preview.suffix.lower() != ".png":
        raise ValueError("Preview path must end with .png")

    spec = (
        SourceSpec("file", file_path=str(args.input)) if args.input is not None
        else SourceSpec("camera", device_index=args.camera)
    )
    limit = args.max_frames or (120 if spec.kind == "camera" else None)
    source = RGBFrameSource()
    with ExitStack() as stack:
        engine = MediaPipePoseEngine(args.model, settings)
        stack.callback(engine.close)
        stack.callback(source.close)
        source.open(spec, str(uuid4()), monotonic_ns())
        args.out.parent.mkdir(parents=True, exist_ok=True)
        output = stack.enter_context(NamedTemporaryFile(
            "w", encoding="utf-8", newline="\n", dir=args.out.parent, delete=False,
        ))
        temp = Path(output.name)
        try:
            tracking, reasons = Counter(), Counter()
            frame_count = 0
            inference_ms = []
            preview = None
            started = monotonic_ns()
            while limit is None or frame_count < limit:
                read = source.read()
                if read.status == "waiting":
                    sleep(0.01)
                    continue
                if read.status == "eof":
                    break
                if read.status == "failed":
                    raise SourceError(read.reason_code, "Source stopped during export")
                if read.frame is None:
                    raise RuntimeError("Source returned a frame result without pixels")
                frame = read.frame
                inference_started = monotonic_ns()
                pose = engine.process(frame)
                inference_ms.append((monotonic_ns() - inference_started) / 1_000_000)
                output.write(json.dumps(asdict(pose), allow_nan=False, separators=(",", ":")) + "\n")
                tracking[pose.tracking_status] += 1
                reasons.update(pose.reason_codes)
                frame_count += 1
                if args.preview and (preview is None or (
                    preview[1].tracking_status != "tracked" and pose.tracking_status == "tracked"
                )):
                    preview = frame, pose
            if not frame_count:
                raise SourceError("SOURCE_EMPTY", "No frames were decoded")
            elapsed_s = (monotonic_ns() - started) / 1_000_000_000
            output.close()
            if preview is not None:
                _save_preview(args.preview, *preview)
            temp.replace(args.out)
        finally:
            output.close()
            temp.unlink(missing_ok=True)

        import numpy as np

        print(json.dumps({
            "schema_version": SCHEMA_VERSION,
            "source": spec.kind,
            "timestamp_quality": "source_pts" if spec.kind == "file" else "capture_monotonic",
            "frames": frame_count,
            "tracking": tracking,
            "reasons": reasons,
            "model_sha256": engine.model_sha256,
            "mediapipe_version": engine.sdk_version,
            "settings": asdict(settings),
            "processing_fps": round(frame_count / elapsed_s, 2),
            "pose_process_p50_ms": round(float(np.percentile(inference_ms, 50)), 2),
            "pose_process_p95_ms": round(float(np.percentile(inference_ms, 95)), 2),
        }, ensure_ascii=False))


def main() -> int:
    parser = argparse.ArgumentParser(description="Export schema 2.0.0 PoseFrame JSONL")
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--input", type=Path, help="Local video file with reliable presentation timestamps")
    inputs.add_argument("--camera", type=int, help="OpenCV camera index. Default limit is 120 frames")
    parser.add_argument("--model", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--preview", type=Path, help="Write a single PNG for visual inspection")
    parser.add_argument("--exercise", choices=("squat", "pushup"), default="squat")
    parser.add_argument("--view", choices=VIEWS, default="unknown", help="Confirmed shooting direction")
    parser.add_argument("--max-frames", type=int)
    parser.add_argument("--no-smoothing", action="store_true")
    args = parser.parse_args()
    if args.max_frames is not None and args.max_frames < 1:
        parser.error("--max-frames must be positive")
    try:
        _export(args)
    except (ImportError, OSError, ValueError, SourceError, PoseError) as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
