"""Anatomical side selection. Original pixels and source frame IDs are never flipped."""
from copy import deepcopy

# Pose33 eye triplets are the only bilateral group that is not interleaved.
OPPOSITE = (0, 4, 5, 6, 1, 2, 3, 8, 7, 10, 9,
            12, 11, 14, 13, 16, 15, 18, 17, 20, 19, 22, 21,
            24, 23, 26, 25, 28, 27, 30, 29, 32, 31)
UNILATERAL = {"single_arm_dumbbell_row", "single_leg_calf_raise"}


def _side_text(text):
    # Preserve the bilateral word 左右 and the numerals in the original documentation.
    return text.replace("左右", "双侧").translate(str.maketrans("左右", "右左"))


def _other_region(name):
    if name.startswith("left_"):
        return "right_" + name[5:]
    if name.startswith("right_"):
        return "left_" + name[6:]
    return name


def action_for_side(action, visible_side):
    """Derive the measurement config for a same-side recording, never a cross-side match."""
    if visible_side != "right" or action["camera"].get("required_visible_side") != "left":
        return action
    mapped = deepcopy(action)
    mapped["camera"]["required_visible_side"] = "right"
    mapped["required_landmarks"] = [OPPOSITE[i] for i in action["required_landmarks"]]
    mapped["regions"] = [_other_region(name) for name in action["regions"]]
    for metric in mapped["metrics"]:
        metric["points"] = [OPPOSITE[i] for i in metric["points"]]
        metric["region"] = _other_region(metric["region"])
        metric["label_zh"] = _side_text(metric["label_zh"])
        metric["feedback"] = {key: _side_text(text) for key, text in metric.get("feedback", {}).items()}
    for phase in mapped["phases"]:
        phase["name_zh"] = _side_text(phase["name_zh"])
    for check in mapped.get("extensions", []):
        for field in ("description", "required_evidence"):
            check[field] = _side_text(check[field])
    return mapped


def working_side_matches(action, trace):
    """Original unilateral configs assume the left working side. Right must be declared."""
    if action["action_id"] not in UNILATERAL:
        return True
    return trace.get("working_side", "left") == trace.get("visible_side")
