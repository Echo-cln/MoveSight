"""Explainable engineering score mapping; all thresholds need calibration."""
from __future__ import annotations

import math


def membership_score(delta, tolerance, bad_delta):
    if not all(math.isfinite(x) for x in (delta, tolerance, bad_delta)):
        raise ValueError("Score parameters must be finite")
    if tolerance < 0 or bad_delta <= tolerance:
        raise ValueError("Require 0 <= tolerance < bad_delta")
    penalty = max(0.0, abs(delta) - tolerance) / (bad_delta - tolerance)
    return 100.0 * max(0.0, 1.0 - min(1.0, penalty))


def provisional_band(score, scoring=None):
    """Return deterministic half-open demo band; policy can be configured.

    The teacher mentioned 60–70/70–80/80–90/90–100 plus 'five levels'.
    No fifth official band is invented. Below 60 is recorded but hidden by the
    tentative display policy. 100 belongs to the last band.
    """
    policy = scoring or {}
    boundaries = policy.get("band_boundaries", [60, 70, 80, 90, 100])
    if len(boundaries) < 2 or any(not isinstance(x, (int, float)) or not math.isfinite(x) for x in boundaries):
        raise ValueError("band_boundaries must be finite numbers")
    if boundaries != sorted(set(boundaries)) or boundaries[-1] != 100:
        raise ValueError("band_boundaries must strictly increase and end at 100")
    if score < boundaries[0]:
        return {"id": "below_display_threshold", "label_zh": f"低于 {boundaries[0]}（显示方式待确认）", "display": not policy.get("hide_below_first_band", True)}
    for low, high in zip(boundaries, boundaries[1:]):
        if low <= score < high or (score == 100 and high == 100):
            return {"id": f"{low}_{high}", "label_zh": f"{low}–{high}（工程示例档）", "display": True}
    raise ValueError("score outside 0..100")
