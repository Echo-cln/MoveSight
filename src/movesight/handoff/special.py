"""Unscored per-action diagnostics on the original, unwarped video timeline."""
from __future__ import annotations

from dataclasses import dataclass
from math import atan2, degrees, fsum
from statistics import median

from .features import metric_value
from .geometry import distance, point, torso
from .trace import phase_frames


@dataclass(frozen=True)
class Check:
    method: str
    signal: str
    phase: str
    title: str
    cue: str
    baseline: str = ""
    pair: str = ""

    @property
    def check_id(self):
        return "_".join(filter(None, (self.signal, self.pair, self.method, self.phase)))


def _signal(action, key):
    """Use already side-adapted point indices, including for secondary signals."""
    metrics = {metric["id"]: metric for metric in action["metrics"]}
    if key in metrics:
        return metrics[key]

    # Derived signals are named separately from configured score components.
    if key in ("shoulder_y", "hip_y"):
        axis = metrics.get("body_line", metrics.get("top_line"))
        index = 0 if key == "shoulder_y" else 1
        return dict(kind="image_y", points=[axis["points"][index]], region="torso", unit="image_height")
    if key == "hip_sag":
        return dict(metrics["body_line"], kind="signed_sag")
    if key == "wrist_turn":
        return dict(metrics["wrist_proxy"], kind="projected_wrist_turn")
    if key == "right_upperarm_proxy":
        return dict(kind="angle", points=[24, 12, 14], region="right_upper_arm", unit="degree")
    if key in ("left_wrist_y", "right_wrist_y"):
        wrist = metrics[key.split("_")[0] + "_elbow"]["points"][-1]
        return dict(kind="image_y", points=[wrist], region="torso", unit="image_height")
    if key == "wrist_elevation":
        return dict(kind="wrist_mean", points=[15, 16, 11, 12], region="torso", unit="torso_length")
    if key == "ankle_separation":
        return dict(kind="absolute_x", points=[27, 28], region="pelvis", unit="torso_length")
    if key in {"left_hand_reach", "right_hand_reach"}:
        indices = [15, 11] if key == "left_hand_reach" else [16, 12]
        return dict(kind="horizontal_offset", points=indices, region="torso", unit="torso_length")
    raise ValueError(f"Unknown signal {key!r} for {action['action_id']}")


def _value(signal, frame, width, height):
    kind = signal["kind"]
    if kind not in {"image_y", "signed_sag", "projected_wrist_turn", "absolute_x", "wrist_mean"}:
        return metric_value(signal, frame, width, height)
    points = [point(frame, i, width, height) for i in signal["points"]]
    if any(p is None for p in points):
        return None
    if kind == "image_y":
        return points[0][1] / height
    if kind == "projected_wrist_turn":
        elbow, wrist, index = points
        if min(distance(elbow, wrist), distance(wrist, index)) < 5:
            return None
        ux, uy = wrist[0] - elbow[0], wrist[1] - elbow[1]
        vx, vy = index[0] - wrist[0], index[1] - wrist[1]
        # Reject a reversed/foreshortened finger projection at the angle wrap.
        if ux * vx + uy * vy <= 0:
            return None
        return degrees(atan2(ux * vy - uy * vx, ux * vx + uy * vy))
    normalized = torso(frame, width, height)
    if normalized is None:
        return None
    scale = normalized[2]
    if kind == "absolute_x":
        return abs(points[0][0] - points[1][0]) / scale
    if kind == "wrist_mean":
        left, right, ls, rs = points
        return (ls[1] + rs[1] - left[1] - right[1]) / (2 * scale)

    # Normalize perpendicular distance to shoulder–ankle axis, positive down
    # in the image for either facing. A vertical axis has no stable down side.
    shoulder, hip, ankle = points
    dx, dy = ankle[0] - shoulder[0], ankle[1] - shoulder[1]
    if abs(dx) < 5:
        return None
    cross = dx * (hip[1] - shoulder[1]) - dy * (hip[0] - shoulder[0])
    return (cross if dx > 0 else -cross) / (distance(shoulder, ankle) * scale)


def _anchor(frame, value):
    return {"frame_id": frame["frame_id"], "t_ms": frame["t_ms"], "value": value}


def _series(trace, signal, phase):
    return [_anchor(f, _value(signal, f, trace["width"], trace["height"]))
            for f in phase_frames(trace, phase)]


def _representative(samples):
    # Anchor a median to an actual observation, not an invented intermediate frame.
    center = median(x["value"] for x in samples)
    return min(samples, key=lambda x: abs(x["value"] - center))


def _crossing(samples, unit, fraction):
    start = samples[0]["value"]
    change = samples[-1]["value"] - start
    # Noise floors are engineering gates on event observability, never grading thresholds.
    floor = {"degree": 2.0, "torso_length": 0.02, "image_height": 0.005}[unit]
    if abs(change) < floor:
        return None
    for left, right in zip(samples, samples[1:]):
        if min((left["value"] - start) / change, (right["value"] - start) / change) >= fraction:
            return left
    return None


def _measure(trace, check, first, second):
    samples = _series(trace, first, check.phase)
    paired = _series(trace, second, check.phase) if second else []
    baseline = _series(trace, first, check.baseline) if check.baseline else []
    if not samples or (check.baseline and not baseline):
        return {"reason": "MISSING_PHASE"}
    for sample in samples + paired + baseline:
        if sample["value"] is None:
            return {"reason": "MISSING_LANDMARK_OR_DEGENERATE_PROJECTION", "missing": sample}
    op = check.method
    if op == "change":
        start, end = _representative(baseline), _representative(samples)
        return {"value": end["value"] - start["value"], "anchor": end, "baseline": start}
    if op == "peak":
        peak = max(samples, key=lambda x: abs(x["value"]))
        return {"value": peak["value"], "anchor": peak}
    if op == "gap":
        pairs = zip(samples, paired)
        left, right = max(pairs, key=lambda p: abs(p[0]["value"] - p[1]["value"]))
        return {"value": left["value"] - right["value"], "anchor": left, "other": right}
    if len(samples) < 2:
        return {"reason": "SEQUENCE_TOO_SHORT"}
    if op == "range":
        high = max(samples, key=lambda x: x["value"])
        low = min(samples, key=lambda x: x["value"])
        return {"value": high["value"] - low["value"], "anchor": high, "minimum": low}
    if len(samples) < 3:
        return {"reason": "SEQUENCE_TOO_SHORT"}
    if any(b["t_ms"] - a["t_ms"] > 250 for a, b in zip(samples, samples[1:])):
        return {"reason": "TIMELINE_GAP"}
    if op in {"lag25", "lag75"}:
        fraction = 0.25 if op == "lag25" else 0.75
        a = _crossing(samples, first["unit"], fraction)
        b = _crossing(paired, second["unit"], fraction)
        if not a or not b:
            return {"reason": "NO_STABLE_CROSSING"}
        return {"value": a["t_ms"] - b["t_ms"], "anchor": a, "other": b,
                "fraction": fraction, "first_unit": first["unit"], "second_unit": second["unit"]}
    start, end = samples[0], samples[-1]
    if op in {"speed", "turnback"}:
        total = fsum(abs(b["value"] - a["value"]) for a, b in zip(samples, samples[1:]))
        if op == "speed":
            value = 1000 * total / (end["t_ms"] - start["t_ms"])
        else:
            value = max(0, total - abs(end["value"] - start["value"])) / 2
        return {"value": value, "anchor": end, "start": start, "total_variation": total}
    raise ValueError(f"Unknown diagnostic method {op}")


def _side(indices):
    sides = {"left" if i % 2 else "right" for i in indices if i >= 7}
    return next(iter(sides)) if len(sides) == 1 else "both"


def _paired_check(check, action, user, reference):
    first = _signal(action, check.signal)
    second = _signal(action, check.pair) if check.pair else None
    unit = first["unit"]
    if check.method in {"lag25", "lag75"}:
        unit = "ms"
    elif check.method == "speed":
        unit += "_per_second"
    indices = first["points"] + (second["points"] if second else [])
    result = dict(check_id=check.check_id, label_zh=check.title, phase_id=check.phase,
                  region=first["region"], side=_side(indices), unit=unit, score_weight=0,
                  method=check.method, points=indices, baseline_phase=check.baseline or None,
                  status="observed", reason=None, suggestion=check.cue, signed_delta=None)
    for name, trace in (("user", user), ("reference", reference)):
        observation = _measure(trace, check, first, second)
        anchor = observation.get("anchor") or observation.get("missing", {})
        result[name + "_frame_id"] = anchor.get("frame_id")
        result[name + "_t_ms"] = anchor.get("t_ms")
        result[name + "_value"] = observation.get("value")
        result[name + "_evidence"] = observation
        if "reason" in observation:
            result.update(status="unknown", reason=result["reason"] or observation["reason"],
                          suggestion="请核对阶段边界、相邻帧间隔和所需点位，证据不足时补拍。")
    if result["status"] == "observed":
        result["signed_delta"] = result["user_value"] - result["reference_value"]
    return result


def _unavailable(extension):
    return dict(check_id=extension["id"], label_zh=extension["description"], status="unknown",
                reason="EXTERNAL_EVIDENCE_REQUIRED", suggestion=extension["required_evidence"],
                phase_id=None, region=None, side=None, unit=None, score_weight=0,
                user_frame_id=None, user_t_ms=None, reference_frame_id=None, reference_t_ms=None,
                user_value=None, reference_value=None, signed_delta=None)


def evaluate(checks, user, reference, action):
    """A partial geometric proxy never resolves a stronger unobserved claim."""
    findings = [_paired_check(check, action, user, reference) for check in checks]
    findings.extend(_unavailable(extension) for extension in action.get("extensions", ()))
    return findings
