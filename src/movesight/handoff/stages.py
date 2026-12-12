"""Automatic candidate cycles with traceable frame boundaries, before DTW."""
from __future__ import annotations

from statistics import median

from .phase_detectors.events import alternating, dynamic, filtered, holds
from .phase_detectors.signals import PROFILES, sample
from .trace import validate_trace

DETECTOR_VERSION = "pose33-cycle-1.0"
PARAMETER_VERSION = "provisional-2026-12"


def _segments(rows, frames, max_gap, reasons):
    start = None
    for i, row in enumerate(rows):
        if row is None:
            reasons.add("MISSING_MOTION_EVIDENCE")
        elif start is not None and frames[i]["t_ms"] - frames[i - 1]["t_ms"] > max_gap:
            reasons.add("TIMESTAMP_GAP")
        else:
            if start is None:
                start = i
            continue
        if start is not None:
            yield start, i
        start = None if row is None else i
    if start is not None:
        yield start, len(rows)


def _boundaries(action, cuts, segment):
    if len(cuts) != len(action["phases"]) + 1:
        raise ValueError("Motion profile and configured phase order do not match")
    phases = []
    for phase, a, b in zip(action["phases"], cuts, cuts[1:]):
        if not 0 <= a < b <= len(segment):
            raise ValueError("Invalid event boundaries")
        start, end = segment[a], segment[b - 1]
        phases.append({"id": phase["id"], "start_frame": start["frame_id"], "end_frame": end["frame_id"],
                       "start_t_ms": start["t_ms"], "end_t_ms": end["t_ms"]})
    return phases


def detect_stages(action, trace):
    """Return ordered, disjoint candidates without changing any original frames.

    The caller selects the exercise and variant, including any explicit right-side
    mapping. Existing hand annotations never influence automatic segmentation.
    """
    validate_trace(trace)
    aid = action["action_id"]
    profile = PROFILES[aid]
    frames = trace["frames"]
    cycles = []
    result = {"action_id": aid, "variant_id": action["variant_id"], "mode": "auto",
              "detector_version": DETECTOR_VERSION, "parameter_version": PARAMETER_VERSION,
              "calibration_status": "pending_teacher_confirmation", "family": profile.family,
              "signal": list(profile.channels), "frame_count": len(frames), "valid_frames": 0,
              "status": "insufficient_evidence", "reason_codes": [], "cycle_count": 0, "cycles": cycles}
    camera = action["camera"]
    required = camera.get("required_visible_side")
    if trace["action_id"] != aid:
        result["reason_codes"].append("ACTION_MISMATCH")
    if trace["variant_id"] != action["variant_id"]:
        result["reason_codes"].append("VARIANT_MISMATCH")
    if trace["view"] not in camera["allowed"]:
        result["reason_codes"].append("VIEW_NOT_SUPPORTED")
    if required and trace.get("visible_side") != required:
        result["reason_codes"].append("VISIBLE_SIDE_NOT_SUPPORTED")
    if result["reason_codes"]:
        result["status"] = "rejected"
        return result
    if len(frames) < 2:
        result["reason_codes"].append("TRACE_TOO_SHORT")
        return result
    channels_by_id = {m["id"]: m for m in action["metrics"]}
    channels = [channels_by_id[key] for key in profile.channels]
    result["signal_units"] = [m["unit"] for m in channels]
    size = trace["width"], trace["height"]
    rows = [sample(f, size, channels, aid) for f in frames]
    result["valid_frames"] = sum(r is not None for r in rows)
    intervals = [b["t_ms"] - a["t_ms"] for a, b in zip(frames, frames[1:])]
    max_gap = min(500, max(200, 3 * median(intervals)))
    result["parameters"] = {"min_excursion": profile.floor, "signal_direction": profile.direction,
                            "max_gap_ms": max_gap, "median_window_frames": 3}
    reasons = set()
    for a, b in _segments(rows, frames, max_gap, reasons):
        if b - a < 7:
            reasons.add("SEGMENT_TOO_SHORT")
            continue
        segment = frames[a:b]
        times = [f["t_ms"] for f in segment]
        frame_at_time = {f["t_ms"]: f["frame_id"] for f in segment}
        smooth = filtered(rows[a:b])
        if profile.family == "hold":
            events = holds(smooth, times, reasons)
        elif profile.family == "alternating":
            events = alternating(aid, profile, smooth, times, reasons)
        else:
            events = dynamic(aid, profile, smooth, times, reasons)
        for cuts, evidence in events:
            phases = _boundaries(action, cuts, segment)
            if "peak_t_ms" in evidence:
                evidence["peak_frame"] = frame_at_time[evidence["peak_t_ms"]]
                evidence["channel_peak_frames"] = [frame_at_time[t] for t in evidence["channel_peak_t_ms"]]
            if profile.family == "alternating":
                for side in ("left", "right"):
                    evidence[side + "_peak_frame"] = frame_at_time[evidence[side + "_peak_t_ms"]]
            cycles.append({"index": len(cycles) + 1, "phases": phases, "evidence": evidence,
                           "start_frame": phases[0]["start_frame"], "end_frame": phases[-1]["end_frame"],
                           "start_t_ms": phases[0]["start_t_ms"], "end_t_ms": phases[-1]["end_t_ms"]})
    if cycles:
        result.update(status="detected", cycle_count=len(cycles))
    else:
        reasons.add("NO_COMPLETE_CYCLE")
    result["reason_codes"] = sorted(reasons)
    return result
