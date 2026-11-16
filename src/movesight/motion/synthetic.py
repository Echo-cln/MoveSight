"""Clearly synthetic skeletons for contract demos/tests, never real metrics."""
from __future__ import annotations

import math

from movesight.contracts import SCHEMA_VERSION, FrameMeta, Landmark, PoseFrame, SetContext
from .geometry import JOINTS


def demo_context(exercise: str = "squat") -> SetContext:
    checks = ("squat_depth", "squat_torso_control") if exercise == "squat" else ("pushup_range", "pushup_trunk_control")
    return SetContext("synthetic-session", "synthetic-set", 1, exercise, "manual",
                      f"{exercise}_side_v1", checks,
                      "synthetic-config-not-for-production", "offline")


def synthetic_pose(angle_deg: float, t_ms: int, frame_id: int,
                   context: SetContext, width: int = 640, height: int = 480
                   ) -> PoseFrame:
    """Construct both joint triplets at an exact 2-D angle in pixel space."""
    points = [None] * 33
    theta = math.radians(angle_deg)
    length = min(width, height) * 0.15
    for side, x in (("left", 0.45), ("right", 0.55)):
        coordinates = ((x, 0.5 - length / height), (x, 0.5),
                       (x + math.sin(theta) * length / width,
                        0.5 - math.cos(theta) * length / height))
        for index, (px, py) in zip(JOINTS[context.exercise_id][side], coordinates):
            points[index] = Landmark(px, py, 0.0, 1.0, 1.0)
    meta = FrameMeta(SCHEMA_VERSION, context.session_id, frame_id, t_ms,
                     width, height, 1_000_000_000 + t_ms * 1_000_000)
    return PoseFrame(meta, tuple(points), "tracked", "left_side", "manual", None, ())


def demo_poses(context: SetContext, scenario: str = "complete"):
    """Independent fixed angle sequences, 100ms samples; not a pose model."""
    if context.exercise_id == "squat":
        tail = [160, 145, 140, 120, 90, 90, 105, 130, 160, 170]
        shallow = [160, 145, 140, 130, 120, 120, 140, 150, 160, 170]
    else:
        tail = [150, 130, 125, 110, 85, 85, 100, 125, 150, 170]
        shallow = [150, 130, 125, 120, 115, 115, 135, 145, 150, 170]
    angles = [170] * 4 + (shallow if scenario == "shallow" else tail)
    if scenario == "stop_midway":
        angles = angles[:9]
    for index, angle in enumerate(angles):
        yield synthetic_pose(angle, index * 100, index, context)
