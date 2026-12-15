"""Observable projected-skeleton metrics. No force, contact, grip or muscle inference."""
from __future__ import annotations

from statistics import mean, pstdev

from .geometry import EPS, angle, distance, line_offset, point, torso

SEQUENCE_KINDS = {"sync_peak", "stability"}


def metric_value(metric, frame, width, height):
    kind = metric["kind"]
    if kind in SEQUENCE_KINDS:
        raise ValueError(f"{kind} is a sequence metric")
    p = [point(frame, i, width, height) for i in metric["points"]]
    if any(v is None for v in p):
        return None
    if kind == "angle":
        return angle(*p)
    if kind == "angle_difference":
        a, b = angle(*p[:3]), angle(*p[3:])
        return None if a is None or b is None else a - b
    t = torso(frame, width, height)
    if t is None:
        return None
    scale = t[2]
    if kind == "distance":
        return distance(*p) / scale
    if kind == "vertical_offset":
        return (p[1][1] - p[0][1]) / scale
    if kind == "horizontal_offset":
        return (p[0][0] - p[1][0]) / scale
    if kind == "line_offset":
        value = line_offset(*p)
        return None if value is None else value / scale
    if kind == "distance_difference":
        return (distance(*p[:2]) - distance(*p[2:])) / scale
    raise ValueError(f"Unsupported metric kind: {kind}")


def sequence_value(metric, frames, width, height):
    """Return scalar and diagnostics; never DTW away temporal coordination.

    Every source frame must be observable. For flat signals sync timing is
    undefined, not zero. Plateau peak timestamps use their mean timestamp.
    """
    if len(frames) < 3 or frames[-1]["t_ms"] <= frames[0]["t_ms"]:
        return None, {"reason": "SEQUENCE_TOO_SHORT", "minimum_frames": 3}
    if metric["kind"] == "stability":
        proxy = dict(metric, kind="vertical_offset")
        values = [metric_value(proxy, f, width, height) for f in frames]
        usable = [v for v in values if v is not None]
        if len(usable) != len(frames):
            return None, {"reason": "MISSING_SEQUENCE_LANDMARKS", "coverage": len(usable) / len(frames)}
        return pstdev(usable), {"definition": "population_stddev_vertical_offset", "frames": len(frames)}
    if metric["kind"] != "sync_peak":
        raise ValueError("sequence_value expects sync_peak or stability")
    arms, legs = [], []
    for f in frames:
        p = [point(f, i, width, height) for i in metric["points"]]
        t = torso(f, width, height)
        ls, rs = point(f, 11, width, height), point(f, 12, width, height)
        if any(v is None for v in p) or t is None or ls is None or rs is None:
            return None, {"reason": "MISSING_SEQUENCE_LANDMARKS"}
        shoulder_y = (ls[1] + rs[1]) / 2
        arms.append((shoulder_y - (p[0][1] + p[1][1]) / 2) / t[2])
        legs.append(abs(p[2][0] - p[3][0]) / t[2])
    if max(arms) - min(arms) <= 1e-6 or max(legs) - min(legs) <= 1e-6:
        return None, {"reason": "NO_DYNAMIC_PEAK", "detail": "Static arms/legs cannot establish synchrony."}
    def peak(values):
        vmax = max(values)
        indices = [i for i, x in enumerate(values) if abs(x - vmax) <= 1e-8]
        time = mean(frames[i]["t_ms"] for i in indices)
        index = min(indices, key=lambda i: abs(frames[i]["t_ms"] - time))
        return time, frames[index]["frame_id"]
    arm_t, arm_f = peak(arms)
    leg_t, leg_f = peak(legs)
    duration = frames[-1]["t_ms"] - frames[0]["t_ms"]
    return abs(arm_t - leg_t) / duration, {
        "arm_peak_t_ms": arm_t, "arm_peak_frame": arm_f,
        "leg_peak_t_ms": leg_t, "leg_peak_frame": leg_f,
        "signed_arm_minus_leg_ms": arm_t - leg_t,
        "phase_duration_ms": duration,
        "definition": "absolute_peak_lag_divided_by_phase_duration",
        "limitation": "Single main peak only; opening/closing transitions require separate phases and extra event checks.",
    }
