"""Within-repetition depth from vertical leg motion. Source-frame evidence and abstentions are explicit."""

from itertools import pairwise
from math import ceil, isfinite
from statistics import median


def vertical_depth(frame_ids, leg, *, thigh_only=False):
    """Use hip/knee or hip/knee/ankle rows of normalized (x, y, visibility), in source order."""
    projected = []
    for joints in leg:
        if len(joints) != (2 if thigh_only else 3) or not all(
            p is not None
            and len(p) == 3
            and all(isfinite(v) for v in p)
            and 0 <= p[0] <= 1
            and 0 <= p[1] <= 1
            and 0.60 <= p[2] <= 1
            for p in joints
        ):
            projected.append(None)
            continue
        hip, knee = joints[0][1], joints[1][1]
        elevation = -hip if thigh_only else joints[2][1] - hip
        projected.append((knee - hip, elevation))
    return vertical_excursion(frame_ids, projected, thigh_only=thigh_only)


def vertical_excursion(
    frame_ids, projected, *, thigh_only, min_thigh=0.02, min_span=0.05
):
    """Measure observations of (upright-positive thigh span, hip elevation) in a common vertical unit."""
    n = len(frame_ids)
    if n != len(projected) or n < 9 or any(b <= a for a, b in pairwise(frame_ids)):
        return {"value": None, "reason": "invalid_timeline"}
    if any(b - a != 1 for a, b in pairwise(frame_ids)):
        return {"value": None, "reason": "missing_source_frames"}
    valid = sum(p is not None for p in projected)
    if valid < 0.75 * n:
        return {"value": None, "reason": "insufficient_leg_visibility", "valid": valid}
    gap = longest = 0
    for p in projected:
        gap = gap + 1 if p is None else 0
        longest = max(gap, longest)
    if longest > max(2, ceil(0.1 * n)):
        return {"value": None, "reason": "unobserved_interval", "valid": valid}
    edge = max(3, ceil(0.20 * n))
    upright = []
    for part in (projected[:edge], projected[-edge:]):
        rows = sorted(
            (p for p in part if p is not None), key=lambda p: p[1], reverse=True
        )
        if len(rows) < max(3, 0.75 * edge):
            return {"value": None, "reason": "missing_endpoints", "valid": valid}
        top = rows[: max(3, ceil(len(rows) / 3))]
        upright.append((median(p[0] for p in top), median(p[1] for p in top)))
    thigh, span = (median(pair) for pair in zip(*upright, strict=True))
    scale = thigh if thigh_only else span
    if (
        thigh < min_thigh
        or (not thigh_only and span < min_span)
        or abs(upright[0][1] - upright[1][1]) > 0.25 * scale
        or (thigh_only and abs(upright[0][0] - upright[1][0]) > 0.25 * scale)
    ):
        return {"value": None, "reason": "inconsistent_upright", "valid": valid}
    width = max(3, ceil(0.08 * n))
    windows = []
    for left in range(1, n - width):
        vals = projected[left : left + width]
        if all(p is not None for p in vals):
            windows.append(
                (median(p[1] for p in vals), left, median(p[0] for p in vals))
            )
    if not windows:
        return {"value": None, "reason": "missing_bottom", "valid": valid}
    bottom, left, thigh_bottom = min(windows)
    if (
        min(end[1] - bottom for end in upright) < 0.05 * scale
        or left + width / 2 < edge
        or left + width / 2 > n - edge
    ):
        return {"value": None, "reason": "incomplete_excursion", "valid": valid}
    relative_thigh = thigh_bottom / thigh
    result = {
        "value": relative_thigh,
        "reason": None,
        "valid": valid,
        "thigh_fraction": relative_thigh,
        "bottom_frames": [int(frame_ids[left]), int(frame_ids[left + width - 1])],
    }
    if not thigh_only:
        relative_stature = bottom / span
        result.update(
            value=0.5 * (relative_thigh + 2 * relative_stature - 1),
            hip_height_fraction=relative_stature,
        )
    return result


def classify_depth(feature, low, high):
    if not all(isfinite(v) for v in (low, high)) or low >= high:
        raise ValueError("Invalid depth decision limits")
    value = feature["value"]
    if value is None or not isfinite(value):
        return "unknown"
    if value <= low:
        return "pass"
    return "fail" if value >= high else "unknown"
