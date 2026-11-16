"""Versioned, immutable definitions. Experimental proxies are not clinical labels."""
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class CheckDefinition:
    check_id: str
    check_version: str
    exercise_id: str
    applicable_views: tuple[str, ...]
    required_landmarks: tuple[tuple[int, ...], ...]
    metric_definition: str
    unit: str
    pass_semantics: str
    fail_semantics: str
    unknown_conditions: tuple[str, ...]
    threshold_keys: tuple[str, ...]
    validation_status: str = "experimental"


_UNKNOWN = ("unsupported/uncertain/changing view", "missing/out-of-image joints",
            "low visibility/presence", "degenerate geometry", "tracking gap",
            "insufficient coverage or stable duration", "borderline feature",
            "rule not enabled/validated")
_SIDE = ("left_side", "right_side")


def _definition(key, exercise, views, joints, metric, unit, passing, failing, keys):
    range_rule=key in ("squat_depth","pushup_range")
    unknown=_UNKNOWN+(("turning blind interval can hide a stable target window",) if range_rule else
                     ("unobserved interval can hide a stable deviation",))
    return CheckDefinition(key, "1.1.0", exercise, views, joints, metric, unit,
                           passing, failing, unknown, keys)


CHECKS = {d.check_id: d for d in (
    _definition("squat_depth", "squat", _SIDE, ((23,25,27),(24,26,28)),
        "Image-aspect-corrected hip-knee-ankle angle during B turning phase; knee-angle depth proxy.",
        "degree", "A sustained turning window reaches the configured small angle.",
        "Sustained large angle with sufficient turning-phase coverage after rep completion.",
        ("squat_depth_pass_max_deg", "squat_depth_fail_min_deg")),
    _definition("pushup_range", "pushup", _SIDE, ((11,13,15),(12,14,16)),
        "Image-aspect-corrected shoulder-elbow-wrist angle during B turning phase; elbow-angle range proxy.",
        "degree", "A sustained turning window reaches the configured small angle.",
        "Sustained large angle with sufficient turning-phase coverage after rep completion.",
        ("pushup_range_pass_max_deg", "pushup_range_fail_min_deg")),
    _definition("pushup_trunk_control", "pushup", _SIDE, ((11,23,27),(12,24,28)),
        "Projected shoulder-hip-ankle angle; this does not distinguish all anatomical causes of deviation.",
        "degree", "Near-straight projection for the configured fraction of the completed rep.",
        "A sustained deviation from a straight projection.",
        ("pushup_trunk_pass_min_deg", "pushup_trunk_fail_max_deg")),
    _definition("squat_torso_control", "squat", _SIDE, ((11,23),(12,24)),
        "Absolute rotation of projected hip-to-shoulder vector relative to the configured initial stable window.",
        "degree", "Small relative torso rotation for the configured fraction of a completed rep.",
        "Sustained relative torso rotation exceeds the experimental threshold; not a universal squat-form standard.",
        ("squat_torso_pass_max_deg", "squat_torso_fail_min_deg", "baseline_max_spread_deg")),
    _definition("squat_knee_alignment", "squat", ("front",), ((23,24,25,26,27,28),),
        "Maximum inward knee x displacement from its projected hip-ankle line at knee y, divided by hip width; clipped at zero.",
        "ratio", "Small inward projected displacement across the completed rep.",
        "Sustained inward displacement; a 2D alignment proxy, not a 3D joint diagnosis.",
        ("squat_knee_pass_max_ratio", "squat_knee_fail_min_ratio")),
    _definition("squat_symmetry", "squat", ("front",), ((23,24,25,26,27,28),),
        "Absolute difference between left and right projected hip-knee-ankle angles.",
        "degree", "Small projected knee-angle difference across the completed rep.",
        "Sustained left/right projected knee-angle difference; does not measure out-of-plane symmetry.",
        ("squat_symmetry_pass_max_deg", "squat_symmetry_fail_min_deg")),
)}

PROFILES = {
    "squat_side_v1": ("squat", ("squat_depth", "squat_torso_control")),
    "squat_side_demo_v1": ("squat", ("squat_depth",)),
    "squat_front_v1": ("squat", ("squat_knee_alignment", "squat_symmetry")),
    "pushup_side_v1": ("pushup", ("pushup_range", "pushup_trunk_control")),
    "pushup_range_demo_v1": ("pushup", ("pushup_range",)),
}
PROFILE_VERSIONS = {key: "1.1.0" for key in PROFILES}
