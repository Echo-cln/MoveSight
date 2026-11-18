"""Offline personal knee-spacing cue. Inputs are one complete, frontal repetition."""
from math import isfinite

SHORTFALL = .175


def measure_spacing(pixels, usable, image_width, first_frame):
    """Measure L/R hips, knees and ankles. Usability comes from the source adapter."""
    import numpy as np

    xy = np.asarray(pixels, dtype=float)
    mask = np.asarray(usable, dtype=bool)
    if xy.ndim != 3 or xy.shape[1:] != (6, 2) or mask.shape != xy.shape[:2]:
        raise ValueError("Expected six bilateral pixel coordinates and a joint mask per frame")
    if not isfinite(image_width) or image_width <= 0:
        raise ValueError("Image width must be positive and finite")
    mask = mask & np.isfinite(xy).all(axis=2)
    result = {"spacing": None, "window_first": None, "window_last": None, "reason": None}
    if len(xy) < 5 or not mask[:, [0, 1, 4, 5]].all():
        return dict(result, reason="BOTTOM_LOCATION_UNOBSERVED")
    descent = xy[:, :2, 1].mean(axis=1) - xy[:, 4:, 1].mean(axis=1)
    i = int(np.argmax(np.convolve(descent, np.ones(5) / 5, mode="valid")))
    result.update(window_first=first_frame + i, window_last=first_frame + i + 4)
    hips = xy[:, 0, 0] - xy[:, 1, 0]
    ankles = xy[:, 4, 0] - xy[:, 5, 0]
    floor = max(5, .02 * image_width)
    valid = mask.all(axis=1) & (np.abs(hips) >= floor) & (np.abs(ankles) >= floor) & (hips * ankles > 0)
    result["valid_fraction"] = float(valid.mean())
    window = slice(i, i + 5)
    if valid.mean() < .75 or not valid[window].all() or len(np.unique(np.sign(hips[valid]))) != 1:
        return dict(result, reason="UNRESOLVED_FRONTAL_SPACING")
    knees = np.abs(xy[window, 2, 0] - xy[window, 3, 0])
    return dict(result, spacing=float(np.median(knees / np.abs(ankles[window]))))


def personal_cue(measured, reference_pair):
    """Return evidence for a possible failure; a non-trigger carries no pass semantics."""
    if len(reference_pair) != 2:
        raise ValueError("Expected exactly two confirmed reference repetitions")
    values = [r["spacing"] for r in reference_pair]
    if any(v is None or not isfinite(v) or v <= 0 for v in values):
        return {"cue": "unavailable", "shortfall": None, "reason": "REFERENCE_SPACING_UNOBSERVED"}
    if measured["spacing"] is None:
        return {"cue": "unavailable", "shortfall": None, "reason": measured["reason"]}
    if not isfinite(measured["spacing"]) or measured["spacing"] < 0:
        return {"cue": "unavailable", "shortfall": None, "reason": "UNRESOLVED_FRONTAL_SPACING"}
    value = 1 - measured["spacing"] / (sum(values) / 2)
    return {"cue": "trigger" if value >= SHORTFALL else "no_trigger", "shortfall": value, "reason": None}
