"""MediaPipe Tasks inference and MoveSight's per-frame observation checks."""
from dataclasses import dataclass
from hashlib import sha256
from math import exp, isfinite
from pathlib import Path

from movesight.contracts.models import FramePacket, Landmark, PoseFrame
from movesight.contracts.validation import validate

VIEWS = ("front", "left_side", "right_side", "oblique", "unknown")
# Shoulder, hip, knee and ankle for squat. Shoulder, elbow, wrist, hip and ankle for push-up.
_JOINTS = {"squat": (11, 23, 25, 27), "pushup": (11, 13, 15, 23, 27)}


@dataclass(frozen=True, slots=True)
class PoseSettings:
    exercise: str = "squat"
    view: str = "unknown"
    min_visibility: float = 0.5
    min_presence: float = 0.5
    edge_margin: float = 0.015
    min_span: float = 0.20
    low_light_mean: float = 45.0
    smoothing_ms: float = 35.0
    reset_gap_ms: int = 250


class PoseError(RuntimeError):
    def __init__(self, code: str, detail: str):
        self.code = code
        super().__init__(f"{code}: {detail}")


def _in_bounds(point: Landmark) -> bool:
    return 0 <= point.x <= 1 and 0 <= point.y <= 1


def _landmark(raw) -> Landmark | None:
    coords = raw.x, raw.y, raw.z
    if any(value is None or not isfinite(value) for value in coords):
        return None
    visibility, presence = raw.visibility, raw.presence
    if visibility is None or not isfinite(visibility) or not 0 <= visibility <= 1:
        return None
    if presence is not None and (not isfinite(presence) or not 0 <= presence <= 1):
        return None
    return Landmark(*coords, visibility, presence)


class MediaPipePoseEngine:
    """Call sequentially for frames from one session."""

    def __init__(self, model: str | Path, settings: PoseSettings | None = None):
        self.settings = settings or PoseSettings()
        cfg = self.settings
        if cfg.exercise not in _JOINTS or cfg.view not in VIEWS:
            raise ValueError("Invalid exercise or view")
        if not (
            0 <= cfg.min_visibility <= 1 and 0 <= cfg.min_presence <= 1
            and 0 <= cfg.edge_margin < 0.5 and 0 < cfg.min_span <= 1
            and 0 <= cfg.low_light_mean <= 255
            and isfinite(cfg.smoothing_ms) and cfg.smoothing_ms >= 0
            and cfg.reset_gap_ms > 0
        ):
            raise ValueError("Invalid observation or smoothing settings")

        try:
            import mediapipe as mp

            model_bytes = Path(model).read_bytes()
            self.model_sha256 = sha256(model_bytes).hexdigest()
            self.sdk_version = mp.__version__
            vision = mp.tasks.vision
            options = vision.PoseLandmarkerOptions(
                base_options=mp.tasks.BaseOptions(model_asset_buffer=model_bytes),
                running_mode=vision.RunningMode.VIDEO,
                num_poses=1,
            )
            self._detector = vision.PoseLandmarker.create_from_options(options)
        except (ImportError, OSError, ValueError, TypeError, RuntimeError) as exc:
            raise PoseError("MODEL_UNAVAILABLE", str(exc)) from exc
        self._mp = mp
        self._previous_meta = None
        self._filtered = [None] * 33

    def _visible(self, point: Landmark | None) -> bool:
        cfg = self.settings
        return (
            point is not None and point.visibility >= cfg.min_visibility
            and (point.presence is None or point.presence >= cfg.min_presence)
        )

    def _reason_codes(self, points: tuple[Landmark | None, ...], rgb) -> tuple[str, ...]:
        cfg = self.settings
        sampled = rgb[::16, ::16]
        brightness = sampled.mean(axis=(0, 1)) @ (0.2126, 0.7152, 0.0722)
        lighting = ("LOW_LIGHT",) if brightness < cfg.low_light_mean else ()
        if not any(point is not None for point in points):
            return ("NO_PERSON", *lighting)

        primary = _JOINTS[cfg.exercise]
        left = tuple(points[i] for i in primary)
        right = tuple(points[i + 1] for i in primary)
        if cfg.view == "left_side":
            groups = (left,)
        elif cfg.view == "right_side":
            groups = (right,)
        elif cfg.view == "front":
            groups = (left + right,)
        else:
            groups = (left, right)
        reasons = []
        if not any(all(self._visible(p) and _in_bounds(p) for p in group) for group in groups):
            reasons.append("LOW_VISIBILITY")

        visible = [p for p in points if self._visible(p)]
        margin = cfg.edge_margin
        if any(not (margin <= p.x <= 1 - margin and margin <= p.y <= 1 - margin) for p in visible):
            reasons.append("OUT_OF_FRAME")
        if visible:
            width, height = rgb.shape[1], rgb.shape[0]
            span_x = (max(p.x for p in visible) - min(p.x for p in visible)) * width
            span_y = (max(p.y for p in visible) - min(p.y for p in visible)) * height
            if max(span_x, span_y) / max(width, height) < cfg.min_span:
                reasons.append("SMALL_SUBJECT")
        return (*reasons, *lighting)

    def _filter(self, points: tuple[Landmark | None, ...], gap_ms: int) -> tuple:
        cfg = self.settings
        if gap_ms > cfg.reset_gap_ms:
            self._filtered = [None] * 33
        if cfg.smoothing_ms == 0:
            return points
        alpha = 1 - exp(-gap_ms / cfg.smoothing_ms)
        output = []
        for i, point in enumerate(points):
            previous = self._filtered[i]
            if not self._visible(point) or not _in_bounds(point):
                self._filtered[i] = None
                output.append(point)
                continue
            if previous is not None:
                point = Landmark(
                    previous.x + alpha * (point.x - previous.x),
                    previous.y + alpha * (point.y - previous.y),
                    previous.z + alpha * (point.z - previous.z),
                    point.visibility,
                    point.presence,
                )
            self._filtered[i] = point
            output.append(point)
        return tuple(output)

    def process(self, frame: FramePacket) -> PoseFrame:
        import numpy as np

        validate(frame)
        meta, rgb = frame.meta, frame.rgb
        if rgb.dtype != np.uint8 or rgb.shape != (meta.height, meta.width, 3) or not rgb.flags.c_contiguous:
            raise ValueError("Expected contiguous uint8 RGB pixels matching FrameMeta")
        if self._detector is None:
            raise RuntimeError("Pose engine is closed")
        previous = self._previous_meta
        if previous is not None and (
            meta.session_id != previous.session_id or meta.frame_id <= previous.frame_id
            or meta.t_ms <= previous.t_ms
        ):
            raise PoseError("TIMESTAMP_INVALID", "Expected ordered frames from one session")
        gap_ms = meta.t_ms - previous.t_ms if previous is not None else 0
        try:
            image = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb)
            result = self._detector.detect_for_video(image, meta.t_ms)
        except (ValueError, RuntimeError) as exc:
            raise PoseError("POSE_INFERENCE_FAILED", str(exc)) from exc

        candidates = result.pose_landmarks
        if candidates and len(candidates[0]) != 33:
            raise PoseError("POSE_INFERENCE_FAILED", "MediaPipe did not return 33 landmarks")
        points = tuple(map(_landmark, candidates[0])) if candidates else (None,) * 33
        reasons = self._reason_codes(points, rgb)
        status = "low_quality" if reasons else "tracked"
        if not candidates:
            status = "no_person"
        elif "NO_PERSON" in reasons:
            reasons = ("LOW_VISIBILITY", *reasons[1:])
        view = self.settings.view
        pose = PoseFrame(
            meta, self._filter(points, gap_ms), status, view,
            "unknown" if view == "unknown" else "manual", None, reasons,
        )
        validate(pose)
        self._previous_meta = meta
        return pose

    def close(self) -> None:
        if self._detector is not None:
            self._detector.close()
            self._detector = None
