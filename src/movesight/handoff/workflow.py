"""Shared preparation for CLI and HTTP. A trace always addresses at most one cycle."""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from .pipeline import compare, _digest
from .sides import action_for_side, working_side_matches
from .trace import validate_trace


def _cycle_number(number):
    if type(number) is not int or number < 1:
        raise ValueError("Cycle numbers start at 1")
    return number


def _select(trace, detection, number):
    cycles = detection["cycles"]
    if cycles and number > len(cycles):
        raise ValueError(f"Requested cycle {number}, detected {len(cycles)}")
    cycle = cycles[number - 1] if cycles else None
    return {**trace, "phases": cycle["phases"] if cycle else [], "phase_source": "automatic",
            "stage_detection": detection, "selected_cycle": number if cycle else None}


def detect_trace(action, trace, *, cycle=1):
    """Generate reviewable boundaries, preserving every frame and original timestamp."""
    from .stages import detect_stages

    validate_trace(trace)
    _cycle_number(cycle)
    if trace["action_id"] != action["action_id"] or trace["variant_id"] != action["variant_id"]:
        raise ValueError("Action or variant mismatch in stage detection")
    action = action_for_side(action, trace.get("visible_side"))
    required = action["camera"].get("required_visible_side")
    if trace["view"] not in action["camera"]["allowed"] or (required and trace.get("visible_side") != required):
        raise ValueError("Unsupported camera for the selected action")
    if not working_side_matches(action, trace):
        raise ValueError("Declare working_side to match the visible working limb")
    raw = {**trace, "phases": []}
    for key in ("stage_detection", "selected_cycle", "phase_source"):
        raw.pop(key, None)
    detection = detect_stages(action, raw)
    return validate_trace(_select(raw, detection, cycle))


def manual_trace(trace, phases):
    reviewed = {**trace, "phase_source": "manual", "phases": phases}
    for key in ("stage_detection", "selected_cycle"):
        reviewed.pop(key, None)
    return validate_trace(reviewed)


def _prepare(action, trace, auto, number):
    validate_trace(trace)
    _cycle_number(number)
    if auto and (not trace["phases"] or trace.get("phase_source") == "automatic"):
        return detect_trace(action, trace, cycle=number)
    if number != 1:
        raise ValueError("Cycle selection requires raw trace and automatic phases")
    return trace


def _detail(trace):
    if trace.get("phase_source") != "automatic":
        return {"source": "manual" if trace["phases"] else "missing"}
    data = trace["stage_detection"]
    number = trace["selected_cycle"]
    detail = {key: value for key, value in data.items() if key != "cycles"}
    if number is not None:
        detail["selected"] = data["cycles"][number - 1]
    return {**detail, "source": "automatic"}


def _window(trace):
    """Use identical, bounded inputs for a selected rep and for that rep in a series."""
    if trace.get("phase_source") != "automatic" or not trace["phases"]:
        return trace
    data = trace["stage_detection"]
    selected = data["cycles"][trace["selected_cycle"] - 1]
    frames = trace["frames"]
    start = bisect_left(frames, trace["phases"][0]["start_frame"], key=lambda f: f["frame_id"])
    end = bisect_right(frames, trace["phases"][-1]["end_frame"], key=lambda f: f["frame_id"])
    return {**trace, "frames": frames[start:end], "selected_cycle": 1,
            "stage_detection": {**data, "cycles": [selected]}}


def _compare_cycle(action, user, reference, allow_provisional, input_hashes):
    report = compare(action, _window(user), _window(reference), allow_provisional=allow_provisional)
    report["provenance"]["input_sha256"] = input_hashes
    report["provenance"]["trace_hash_scope"] = "selected_window_for_auto_full_trace_for_manual"
    for role, trace in (("user", user), ("reference", reference)):
        detail = _detail(trace)
        report["provenance"][role + "_stages"] = detail
        if detail["source"] == "automatic" and not trace["phases"]:
            for code in detail.get("reason_codes", []):
                if code not in report["reason_codes"]:
                    report["reason_codes"].append(code)
            label = "用户" if role == "user" else "参考"
            report["feedback"].insert(0, {"code": "NO_COMPLETE_CYCLE", "severity": "evidence_required",
                "text": f"{label}片段未检出完整周期，请检查起止姿势和关键点，或复核后手工标注。",
                "score_impact": "total_withheld"})
    return report


def compare_inputs(action, user, reference, *, auto_phases=False, cycle=1, reference_cycle=1,
                   all_cycles=False, allow_provisional=False):
    """Keep annotated inputs authoritative. Auto mode segments only the unreviewed side."""
    if any(type(value) is not bool for value in (auto_phases, all_cycles, allow_provisional)):
        raise ValueError("auto_phases, all_cycles and allow_provisional must be booleans")
    if all_cycles and (not auto_phases or cycle != 1):
        raise ValueError("all_cycles requires auto_phases and cannot be combined with a cycle selection")
    # Preserve the comparator's structured camera/variant errors even on raw input.
    for trace in (user, reference):
        validate_trace(trace)
    required = action_for_side(action, user.get("visible_side"))["camera"].get("required_visible_side")
    if any(t["action_id"] != action["action_id"] or t["variant_id"] != action["variant_id"]
           or t["view"] not in action["camera"]["allowed"] or not working_side_matches(action, t)
           or (required and t.get("visible_side") != required)
           or (t["view"] == "side" and not t.get("visible_side"))
           for t in (user, reference)) or any(user.get(k) != reference.get(k)
                                              for k in ("view", "facing", "visible_side")):
        return compare(action, user, reference, allow_provisional=allow_provisional), user, reference
    hashes = {"user": _digest(user), "reference": _digest(reference)}
    user = _prepare(action, user, auto_phases, cycle)
    reference = _prepare(action, reference, auto_phases, reference_cycle)
    if all_cycles and user.get("phase_source") != "automatic":
        raise ValueError("For all_cycles use an unannotated user trace or an automatic trace")
    report = _compare_cycle(action, user, reference, allow_provisional, hashes)
    if all_cycles:
        detection = user["stage_detection"]
        # Top-level data is cycle 1. Never publish it as an aggregate over the recording.
        count = len(detection["cycles"])
        report["series"] = {"detected_cycles": count, "reference_cycle": reference.get("selected_cycle"),
                            "primary_cycle": 1 if count else None, "additional_reports": []}
        for number in range(2, count + 1):
            other = _select(user, detection, number)
            extra = _compare_cycle(action, other, reference, allow_provisional, hashes)
            report["series"]["additional_reports"].append(extra)
    return report, user, reference
