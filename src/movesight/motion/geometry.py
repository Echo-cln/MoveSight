"""Shared 2-D geometry: unmirrored image coordinates, angles in degrees."""
from __future__ import annotations

import math
from typing import Literal

from movesight.contracts import Landmark, PoseFrame

Side = Literal["left", "right"]
JOINTS = {
    "squat": {"left": (23, 25, 27), "right": (24, 26, 28)},
    "pushup": {"left": (11, 13, 15), "right": (12, 14, 16)},
}


def joint_angle_2d(a: Landmark, b: Landmark, c: Landmark,
                   width: int, height: int) -> float | None:
    """Angle ABC after aspect correction; degenerate vectors have no angle.

    Landmark.z is deliberately unused: it is not a calibrated metric axis.
    Visibility and in-frame checks belong to signal_for_side().
    """
    if width <= 0 or height <= 0:
        return None
    values = (a.x, a.y, b.x, b.y, c.x, c.y)
    if not all(math.isfinite(x) for x in values):
        return None
    u = ((a.x - b.x) * width, (a.y - b.y) * height)
    v = ((c.x - b.x) * width, (c.y - b.y) * height)
    scale = math.hypot(*u) * math.hypot(*v)
    if scale <= 1e-12:
        return None
    cosine = (u[0] * v[0] + u[1] * v[1]) / scale
    return math.degrees(math.acos(max(-1.0, min(1.0, cosine))))


def signal_for_side(pose: PoseFrame, exercise: str, side: Side,
                    visibility_min: float, presence_min: float, min_segment_ratio: float = 0.02
                    ) -> tuple[float, float] | None:
    """Return (angle_deg, mean_visibility) only for three usable joints."""
    points = tuple(pose.landmarks[i] for i in JOINTS[exercise][side])
    for point in points:
        if (point is None or point.visibility < visibility_min
                or (point.presence is not None and point.presence < presence_min)
                or not (0 <= point.x <= 1 and 0 <= point.y <= 1)):
            return None
    a, b, c = points
    w, h = pose.meta.width, pose.meta.height
    minimum = min_segment_ratio * max(w, h)
    if min(math.hypot((a.x-b.x)*w, (a.y-b.y)*h),
           math.hypot((c.x-b.x)*w, (c.y-b.y)*h)) < minimum:
        return None
    angle = joint_angle_2d(*points, w, h)
    if angle is None:
        return None
    return angle, sum(p.visibility for p in points) / 3


def select_signal(pose: PoseFrame, exercise: str, visibility_min: float,
                  presence_min: float, locked_side: Side | None = None,
                  min_segment_ratio: float = 0.02
                  ) -> tuple[Side, float] | None:
    """Choose by the action's own joints; never swap sides during a cycle."""
    confirmed = {"left_side": "left", "right_side": "right"}.get(pose.view)
    selected = locked_side or confirmed
    sides = (selected,) if selected else ("left", "right")
    candidates = []
    for side in sides:
        signal = signal_for_side(pose, exercise, side, visibility_min, presence_min, min_segment_ratio)
        if signal is not None:
            candidates.append((signal[1], side, signal[0]))
    if not candidates:
        return None
    # Stable left-side tie break, not a frame-to-frame preference oscillation.
    best = max(candidates, key=lambda item: item[0])
    return best[1], best[2]
