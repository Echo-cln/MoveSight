"""Signal choices for the 42 explicitly selected Excel variants.

The floor is a motion/noise gate in the metric's native units, not a target
exercise range. A detector neither recognizes an implement nor verifies grip.
"""
from __future__ import annotations

from dataclasses import dataclass
from statistics import mean

from ..features import metric_value
from ..geometry import point, torso


@dataclass(frozen=True)
class Profile:
    channels: tuple[str, ...]
    direction: int
    floor: float
    family: str = "excursion"


ARM_PRESS = Profile(("left_elbow", "right_elbow"), 1, 20)
ARM_PULL = Profile(("left_elbow", "right_elbow"), -1, 20)
ELBOW_FLEX = Profile(("elbow", ), -1, 20)
KNEE_FLEX = Profile(("knee", ), -1, 20)
HEEL = Profile(("heel_lift", ), 1, .045)
WRIST = Profile(("wrist_proxy", ), -1, 12)

PROFILES = {
    "standard_push_up": Profile(("elbow_flexion", ), -1, 20),
    "dumbbell_shoulder_press": ARM_PRESS,
    "dumbbell_lateral_raise": Profile(("left_arm_elevation", "right_arm_elevation"), 1, 20),
    "single_arm_dumbbell_row": Profile(("working_elbow", ), -1, 20),
    "dumbbell_curl": ELBOW_FLEX,
    "dumbbell_hammer_curl": ARM_PULL,
    "dumbbell_wrist_curl": WRIST,
    "dumbbell_wrist_extension": WRIST,
    "dumbbell_overhead_triceps_extension": Profile(("elbow", ), 1, 20),
    "machine_shoulder_press": ARM_PRESS,
    "cable_triceps_pushdown": Profile(("elbow", ), 1, 20),
    "low_cable_curl": ELBOW_FLEX,
    "bodyweight_squat": KNEE_FLEX,
    "goblet_squat": KNEE_FLEX,
    "barbell_back_squat": KNEE_FLEX,
    "reverse_lunge": Profile(("left_knee", "right_knee", "stance_span"), -1, 15, "alternating"),
    "barbell_deadlift": Profile(("hip", "knee"), 1, 18),
    "dumbbell_romanian_deadlift": Profile(("hip", ), -1, 18),
    "glute_bridge": Profile(("hip_extension", ), 1, 12),
    "seated_leg_curl": KNEE_FLEX,
    "standing_calf_raise": HEEL,
    "single_leg_calf_raise": HEEL,
    "seated_calf_raise": HEEL,
    "seated_leg_press": Profile(("knee_flexion", ), -1, 20),
    "seated_leg_extension": Profile(("knee_extension", ), 1, 20),
    "seated_hip_abduction": Profile(("knee_spread", ), 1, .10),
    "seated_hip_adduction": Profile(("knee_gap", ), -1, .10),
    "flat_dumbbell_bench_press": ARM_PULL,
    "incline_push_up": Profile(("elbow_depth", ), -1, 20),
    "machine_chest_press": ARM_PRESS,
    "machine_chest_fly": Profile(("hand_gap", ), -1, .14),
    "supine_crunch": Profile(("shoulder_rise", ), 1, .08),
    "reverse_crunch": Profile(("hip_rise", ), 1, .06),
    "forearm_plank": Profile(("body_line", "hip_height", "shoulder_elbow"), 0, 0, "hold"),
    "dead_bug": Profile(("left_arm", "right_arm", "left_knee", "right_knee"), 1, 16, "alternating"),
    "machine_crunch": Profile(("trunk_thigh", ), -1, 12),
    "seated_cable_row": Profile(("elbow_row", ), -1, 20),
    "lat_pulldown": ARM_PULL,
    "assisted_pull_up": ARM_PULL,
    "cable_face_pull": ARM_PULL,
    "jumping_jack": Profile(("left_arm_height", "right_arm_height", "foot_spread"), 1, .3, "jack"),
    "mountain_climber": Profile(("left_knee_chest", "right_knee_chest", "left_knee_angle", "right_knee_angle"),
                                - 1, .18, "alternating"),
}


def sample(frame, size, channels, aid):
    """All signal coordinates are mandatory. Never interpolate a low-confidence joint."""
    values = tuple(metric_value(m, frame, *size) for m in channels)
    if None in values:
        return None
    if aid == "reverse_lunge":
        # Motion of each ankle in the fixed scene, not a moving pelvis frame.
        scale = torso(frame, *size)[2]
        left, right = (point(frame, i, *size) for i in (27, 28))
        return (*values, *left, *right, scale)
    return values


def excursion(profile, row):
    """Reduce only channels describing the same signed movement."""
    if profile.family == "jack":
        left, right, spread = row
        return (left + right) / 2 + spread
    return profile.direction * mean(row)


def start_plausible(aid, row):
    # Broad starting-posture guards avoid counting e.g. a truncated descent
    # that returns to a similarly deep pose. They do not grade form.
    if aid in {"standard_push_up", "incline_push_up", "bodyweight_squat",
               "goblet_squat", "barbell_back_squat", "seated_leg_curl",
               "flat_dumbbell_bench_press", "seated_leg_press", "dumbbell_curl",
               "dumbbell_hammer_curl", "low_cable_curl", "dumbbell_romanian_deadlift"}:
        return min(row) >= 135
    if aid == "dumbbell_lateral_raise":
        return max(row) < 45
    if aid == "jumping_jack":
        return max(row[:2]) < 0
    if aid in {"machine_shoulder_press", "dumbbell_shoulder_press", "seated_leg_extension",
               "dumbbell_overhead_triceps_extension", "cable_triceps_pushdown",
               "machine_chest_press", "barbell_deadlift"}:
        return max(row) < 145
    if aid == "reverse_lunge":
        return min(row[:2]) >= 135
    if aid == "mountain_climber":
        return min(row[2:]) >= 130
    return True
