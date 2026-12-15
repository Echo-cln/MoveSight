"""CPU video -> Pose33 adapter, independent of the legacy two-exercise gate.

Decoding reuses MoveSight RGBFrameSource and its presentation timestamps. The
model is never used to infer exercise type, camera angle, phases or correctness.
"""
from __future__ import annotations

from collections import Counter
import math
from pathlib import Path
from statistics import median
from time import monotonic_ns, perf_counter
from uuid import uuid4

from .io import file_hash


def default_model_path() -> Path:
    return Path(__file__).resolve().parents[3] / "models" / "pose_landmarker_lite.task"


def _extract_video_inprocess(video: str | Path, action: dict, *, view: str, facing: str,
                  visible_side: str, phases: list[dict] | None = None,
                  model: str | Path | None = None, max_frames: int = 18000,
                  stride: int = 1, rotation_degrees: int = 0) -> tuple[dict, dict]:
    if type(max_frames) is not int or max_frames < 1 or type(stride) is not int or stride < 1:
        raise ValueError("max_frames and stride must be positive integers")
    if rotation_degrees not in (0, 90, 180, 270):
        raise ValueError("rotation_degrees must be 0, 90, 180 or 270 clockwise")
    if view not in action["camera"]["allowed"]:
        raise ValueError(f"Unsupported configured camera view: {view}")
    if facing not in ("left", "right", "front", "rear") or visible_side not in ("left", "right", "both"):
        raise ValueError("Explicit facing and visible_side metadata required")
    from .sides import action_for_side
    required = action_for_side(action, visible_side)["camera"].get("required_visible_side")
    if required and visible_side != required:
        raise ValueError(f"This configured prototype requires visible_side={required}")
    source_path = Path(video).resolve(strict=True)
    model_path = Path(model or default_model_path()).resolve(strict=True)
    if not source_path.is_file():
        raise ValueError("Expected a local video file")
    try:
        import mediapipe as mp
        import numpy as np
        import av
    except ImportError as exc:
        raise RuntimeError("Video dependencies missing. Install the MoveSight project with its [web] extra.") from exc
    from movesight.contracts.models import SourceSpec
    from movesight.vision.source import RGBFrameSource, SourceError

    vision = mp.tasks.vision
    options = vision.PoseLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_buffer=model_path.read_bytes()),
        running_mode=vision.RunningMode.VIDEO,
        num_poses=2,  # Ambiguous multiple people => missing evidence, not arbitrary first person.
        min_pose_detection_confidence=0.5,
        min_pose_presence_confidence=0.5,
        min_tracking_confidence=0.5,
        output_segmentation_masks=False,
    )
    source = RGBFrameSource()
    frames, latencies = [], []
    reasons = Counter()
    dims = None
    started = perf_counter()
    decoded_count = 0
    try:
        source.open(SourceSpec("file", file_path=str(source_path)), str(uuid4()), monotonic_ns())
        with vision.PoseLandmarker.create_from_options(options) as detector:
            while True:
                read = source.read()
                if read.status == "eof":
                    break
                if read.status == "failed":
                    raise SourceError(read.reason_code, "Video decoding stopped; no partial score was produced")
                if read.status != "frame" or read.frame is None:
                    raise RuntimeError(f"Unexpected offline frame-source state: {read.status}")
                frame = read.frame
                decoded_count += 1
                if decoded_count > max_frames:
                    raise ValueError(f"Video exceeds {max_frames} decoded frames. Cut one complete repetition or raise --max-frames.")
                if frame.meta.frame_id % stride:
                    continue
                rgb = frame.rgb
                if rotation_degrees:
                    rgb = np.rot90(rgb, k=-(rotation_degrees // 90))
                rgb = np.ascontiguousarray(rgb)
                h, w = rgb.shape[:2]
                if dims is None:
                    dims = (w, h)
                if dims != (w, h):
                    raise ValueError("Frame resolution changes within video; normalize the source first")
                start = perf_counter()
                result = detector.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), frame.meta.t_ms)
                latencies.append((perf_counter() - start) * 1000)
                people = len(result.pose_landmarks)
                points = [None] * 33
                reason_codes = []
                if people == 1 and len(result.pose_landmarks[0]) == 33:
                    for i, p in enumerate(result.pose_landmarks[0]):
                        if not all(math.isfinite(x) for x in (p.x, p.y, p.z)):
                            continue
                        if p.visibility is None or not math.isfinite(p.visibility):
                            continue
                        points[i] = {"x": float(p.x), "y": float(p.y), "z": float(p.z),
                                     "visibility": float(p.visibility)}
                        if p.presence is not None and math.isfinite(p.presence):
                            points[i]["presence"] = float(p.presence)
                elif people > 1:
                    reason_codes.append("MULTIPLE_PEOPLE")
                else:
                    reason_codes.append("NO_PERSON")
                # Image quality diagnostics. Score gating remains per landmark.
                if float(rgb[::16, ::16].mean()) < 45:
                    reason_codes.append("LOW_LIGHT")
                reasons.update(reason_codes)
                frames.append({"frame_id": frame.meta.frame_id, "t_ms": frame.meta.t_ms,
                               "landmarks": points, "reason_codes": reason_codes,
                               "people_detected": people})
    finally:
        source.close()
    if not frames or dims is None:
        raise ValueError("Video contains no decodable frames")
    trace = {
        "schema_version": "1.0", "action_id": action["action_id"], "variant_id": action["variant_id"],
        "view": view, "facing": facing, "visible_side": visible_side,
        "width": dims[0], "height": dims[1],
        "source": {"kind": "video", "path": source_path.name, "sha256": file_hash(source_path),
                   "timestamp_quality": "source_pts_relative_ms", "stride": stride,
                   "rotation_degrees_clockwise_after_metadata_rotation": rotation_degrees,
                   "model_sha256": file_hash(model_path), "mediapipe_version": mp.__version__,
                   "reference_approval": "not_reviewed_by_this_program"},
        "frames": frames, "phases": phases or [],
    }
    ordered = sorted(latencies)
    stats = {"decoded_frames": decoded_count, "retained_frames": len(frames),
             "people_or_lighting_diagnostics": dict(reasons),
             "inference_p50_ms": round(median(latencies), 3),
             "inference_p95_ms": round(ordered[min(len(ordered)-1, int(0.95*len(ordered)))], 3),
             "elapsed_s": round(perf_counter()-started, 3), "device": "CPU",
             "mediapipe_version": mp.__version__, "numpy_version": np.__version__, "av_version": av.__version__,
             "model_sha256": trace["source"]["model_sha256"],
             "real_motion_accuracy_measured": False}
    return trace, stats


def extract_video(video: str | Path, action: dict, *, view: str, facing: str,
                  visible_side: str, phases: list[dict] | None = None,
                  model: str | Path | None = None, max_frames: int = 18000,
                  stride: int = 1, rotation_degrees: int = 0) -> tuple[dict, dict]:
    """Isolate native inference so a model/runtime crash cannot kill the HTTP service."""
    import os
    import subprocess
    import sys
    from tempfile import TemporaryDirectory
    from .io import load_json, write_json

    request = {"video": str(Path(video).resolve()), "action": action, "view": view,
               "facing": facing, "visible_side": visible_side, "phases": phases,
               "model": str(Path(model).resolve()) if model else str(default_model_path()),
               "max_frames": max_frames, "stride": stride, "rotation_degrees": rotation_degrees}
    with TemporaryDirectory(prefix="movesight-vision-") as scratch:
        root = Path(scratch)
        write_json(root / "request.json", request)
        environment = dict(os.environ)
        source_root = str(Path(__file__).resolve().parents[2])
        environment["PYTHONPATH"] = source_root + os.pathsep + environment.get("PYTHONPATH", "")
        try:
            run = subprocess.run([sys.executable, "-m", "movesight.handoff.video_worker",
                                  str(root / "request.json"), str(root)],
                                 env=environment, capture_output=True, text=True, encoding="utf-8",
                                 errors="replace", timeout=900, check=False)
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError("Video worker exceeded 900 seconds. Cut a shorter clip or change the worker timeout.") from exc
        if run.returncode:
            detail = run.stderr.strip()[-1800:]
            raise RuntimeError(f"Video worker failed (exit {run.returncode}); no poses or score were fabricated. {detail}")
        return load_json(root / "trace.json"), load_json(root / "stats.json")


def _decode_pose_row(row, index):
    """Use the same public schema, enum decoder and numeric invariants as A/B/C."""
    from movesight.coaching.io import decode
    from movesight.contracts import PoseFrame, validate

    if not isinstance(row, dict):
        raise ValueError(f"PoseFrame row {index} must be an object")
    if "kind" in row or "pose" in row or "motion" in row:
        raise ValueError("Expected raw schema2 PoseFrame rows. For a replay stream, first select "
                         "one completed rep by session_id, set_id, context_rev and rep_id, "
                         "then pass only its pose objects.")
    payload = dict(row)
    # SQLite stores JSON arrays. Also accept dataclasses.asdict() tuple fields.
    for field in ("landmarks", "reason_codes"):
        if isinstance(payload.get(field), tuple):
            payload[field] = list(payload[field])
    pose = decode(PoseFrame, payload, path=f"poses[{index}]")
    if pose.tracking_status == "no_person" and len(pose.landmarks) == 33:
        # Compatibility with older exporters that left stale coordinates on a
        # no-person frame. Never use them or modify the source object.
        from dataclasses import replace
        pose = replace(pose, landmarks=(None,) * 33)
    validate(pose)
    return pose


def import_pose_rows(rows, action: dict, *, view: str, facing: str,
                     visible_side: str, phases: list[dict], source: dict) -> dict:
    """Import ordered public PoseFrames. Selecting a single rep is the caller's job.

    Keep all original frame addresses, even for missing evidence. Mask unusable
    observations before segmentation, alignment, and scoring. No side is inferred
    from the image direction, and no pixels or landmark indices are flipped.
    """
    from movesight.coaching.config import RuleSettings
    from .trace import validate_trace

    if not isinstance(source, dict):
        raise ValueError("PoseFrame source must be an object")
    if view not in action["camera"]["allowed"]:
        raise ValueError("Unsupported camera for the selected action")
    if view == "side" and (visible_side not in ("left", "right") or facing not in ("left", "right")):
        raise ValueError("A side recording needs a declared anatomical side and image direction")
    if view == "front" and (visible_side != "both" or facing != "front"):
        raise ValueError("A front recording requires visible_side=both and facing=front")
    expected = {"left_side": ("side", "left"), "right_side": ("side", "right"),
                "front": ("front", "both"), "oblique": ("oblique", visible_side)}
    settings = RuleSettings()
    first = None
    frames = []
    masked = Counter()
    for index, row in enumerate(rows):
        pose = _decode_pose_row(row, index)
        meta = pose.meta
        if first is None:
            first = meta
            for key in ("session_id", "original_session_id"):
                if key in source and source[key] != first.session_id:
                    raise ValueError("PoseFrame session differs from requested source")
        if meta.session_id != first.session_id or (meta.width, meta.height) != (first.width, first.height):
            raise ValueError("One trace requires a single session and a consistent resolution")
        if pose.view != "unknown" and expected.get(pose.view) != (view, visible_side):
            raise ValueError(f"Frame {meta.frame_id}: declared camera disagrees with original {pose.view}")
        reasons = list(pose.reason_codes)
        blocked = []
        if pose.tracking_status != "tracked":
            blocked.append("NO_PERSON" if pose.tracking_status == "no_person" else "LOW_QUALITY")
        if pose.view == "unknown" or pose.view_source == "unknown":
            blocked.append("UNSUPPORTED_VIEW")
        if ((pose.view_source == "estimated" and pose.view_confidence is None)
                or (pose.view_confidence is not None and pose.view_confidence < settings.min_view_confidence)):
            blocked.append("UNCERTAIN_VIEW")
        masked.update(blocked)
        points = [None] * 33
        if not blocked:
            for i, point in enumerate(pose.landmarks):
                if point is None or point.visibility < settings.min_visibility:
                    continue
                if point.presence is not None and point.presence < settings.min_presence:
                    continue
                points[i] = {"x": point.x, "y": point.y, "z": point.z, "visibility": point.visibility}
                if point.presence is not None:
                    points[i]["presence"] = point.presence
        frames.append({"frame_id": meta.frame_id, "t_ms": meta.t_ms, "captured_mono_ns": meta.captured_mono_ns,
                       "view": pose.view, "view_source": pose.view_source, "view_confidence": pose.view_confidence,
                       "tracking_status": pose.tracking_status, "landmarks": points,
                       "reason_codes": list(dict.fromkeys([*reasons, *blocked]))})
    if first is None:
        raise ValueError("Empty PoseFrame input")
    provenance = {**source, "kind": "imported", "original_schema": first.schema_version,
                  "original_session_id": first.session_id,
                  "pose_gate": {"min_view_confidence": settings.min_view_confidence,
                                "min_visibility": settings.min_visibility, "min_presence": settings.min_presence,
                                "masked_frames_by_reason": dict(masked)}}
    return validate_trace({"schema_version": "1.0", "action_id": action["action_id"],
                           "variant_id": action["variant_id"], "view": view, "facing": facing,
                           "visible_side": visible_side, "width": first.width, "height": first.height,
                           "source": provenance, "frames": frames, "phases": phases})


def import_legacy_jsonl(path: str | Path, action: dict, *, view: str, facing: str,
                        visible_side: str, phases: list[dict]) -> dict:
    from movesight.coaching.io import loads

    with Path(path).open(encoding="utf-8-sig") as stream:
        rows = (loads(line) for line in stream if line.strip())
        return import_pose_rows(rows, action, view=view, facing=facing,
                                visible_side=visible_side, phases=phases,
                                source={"path": Path(path).name, "sha256": file_hash(path)})
