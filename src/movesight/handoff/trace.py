"""Validate the explicit pose/phase interchange format (JSON, not pickle)."""
from __future__ import annotations

import json
import math
from pathlib import Path

VIEWS = {"front", "side", "oblique", "rear_oblique"}
FACINGS = {"left", "right", "front", "rear"}


def _number(value, where):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{where}: expected a finite number")


def _integer(value, where, minimum=0):
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ValueError(f"{where}: expected integer >= {minimum}")


def validate_trace(trace):
    """Return the original dict on success; raise ValueError for invalid input.

    Valid but empty/no-person/partially annotated traces are assessed by compare
    as insufficient evidence. Structural corruption is never silently repaired.
    """
    if not isinstance(trace, dict):
        raise ValueError("trace: expected an object")
    if trace.get("schema_version") != "1.0":
        raise ValueError("trace.schema_version must be 1.0")
    for key in ("action_id", "variant_id"):
        if not isinstance(trace.get(key), str) or not trace[key]:
            raise ValueError(f"trace.{key}: required nonempty string")
    if trace.get("view") not in VIEWS:
        raise ValueError(f"trace.view must be one of {sorted(VIEWS)}")
    if trace.get("facing") not in FACINGS:
        raise ValueError(f"trace.facing must be one of {sorted(FACINGS)}")
    if "visible_side" in trace and trace["visible_side"] not in {"left", "right", "both"}:
        raise ValueError("trace.visible_side must be left, right or both")
    if "working_side" in trace and trace["working_side"] not in ("left", "right"):
        raise ValueError("trace.working_side must be left or right")
    if trace.get("phase_source", "manual") not in ("manual", "automatic"):
        raise ValueError("Invalid trace.phase_source")
    if trace.get("phase_source") == "automatic":
        detection, selected = trace.get("stage_detection"), trace.get("selected_cycle")
        if not isinstance(detection, dict) or not isinstance(detection.get("cycles"), list):
            raise ValueError("Automatic trace requires its stage detection result")
        cycles = detection["cycles"]
        if cycles:
            if type(selected) is not int or not 1 <= selected <= len(cycles):
                raise ValueError("Invalid automatic cycle number")
            if not isinstance(cycles[selected - 1], dict) or cycles[selected - 1].get("phases") != trace.get("phases"):
                raise ValueError("Use annotate to replace detected boundaries with reviewed phases")
        elif selected is not None or trace.get("phases"):
            raise ValueError("No detected cycle for selected phases")
        codes = detection.get("reason_codes", [])
        if not isinstance(codes, list) or not all(isinstance(code, str) for code in codes):
            raise ValueError("Invalid stage reason codes")
    for key in ("width", "height"):
        _integer(trace.get(key), f"trace.{key}", 1)
    source = trace.get("source")
    if not isinstance(source, dict) or source.get("kind") not in {"synthetic", "video", "imported"}:
        raise ValueError("trace.source.kind must be synthetic, video or imported")
    if "path" in source and not isinstance(source["path"], str):
        raise ValueError("trace.source.path: expected string")
    frames, phases = trace.get("frames"), trace.get("phases")
    if not isinstance(frames, list) or not isinstance(phases, list):
        raise ValueError("trace.frames and trace.phases must be arrays")
    previous_id, previous_time = -1, -1
    ids = set()
    for n, frame in enumerate(frames):
        where = f"frames[{n}]"
        if not isinstance(frame, dict):
            raise ValueError(f"{where}: expected object")
        fid, time = frame.get("frame_id"), frame.get("t_ms")
        _integer(fid, where + ".frame_id")
        _number(time, where + ".t_ms")
        if fid <= previous_id or time <= previous_time or time < 0:
            raise ValueError(f"{where}: frame IDs and timestamps must strictly increase")
        previous_id, previous_time = fid, time
        ids.add(fid)
        landmarks = frame.get("landmarks")
        if not isinstance(landmarks, list) or len(landmarks) != 33:
            raise ValueError(f"{where}.landmarks: expected exactly 33 slots")
        for i, p in enumerate(landmarks):
            if p is None:
                continue
            if not isinstance(p, dict):
                raise ValueError(f"{where}.landmarks[{i}]: expected object or null")
            for key in ("x", "y", "visibility"):
                _number(p.get(key), f"{where}.landmarks[{i}].{key}")
            if not 0 <= p["visibility"] <= 1:
                raise ValueError(f"{where}.landmarks[{i}].visibility outside [0,1]")
            for key in ("z", "presence"):
                if key in p:
                    _number(p[key], f"{where}.landmarks[{i}].{key}")
            if "presence" in p and not 0 <= p["presence"] <= 1:
                raise ValueError(f"{where}.landmarks[{i}].presence outside [0,1]")
    previous_end, phase_ids = -1, set()
    for n, phase in enumerate(phases):
        where = f"phases[{n}]"
        if not isinstance(phase, dict) or not isinstance(phase.get("id"), str) or not phase["id"]:
            raise ValueError(f"{where}.id: expected nonempty string")
        if phase["id"] in phase_ids:
            raise ValueError(f"{where}: duplicate phase id (one annotated repetition per trace)")
        phase_ids.add(phase["id"])
        start, end = phase.get("start_frame"), phase.get("end_frame")
        _integer(start, where + ".start_frame")
        _integer(end, where + ".end_frame")
        if start > end or start <= previous_end:
            raise ValueError(f"{where}: phases must be ordered, nonoverlapping and start <= end")
        if start not in ids or end not in ids:
            raise ValueError(f"{where}: phase boundary must reference an existing original frame ID")
        previous_end = end
    return trace


def phase_frames(trace, phase_id):
    phase = next((p for p in trace["phases"] if p["id"] == phase_id), None)
    if phase is None:
        return []
    return [f for f in trace["frames"] if phase["start_frame"] <= f["frame_id"] <= phase["end_frame"]]


def load_trace(path):
    def invalid_constant(value):
        raise ValueError(f"JSON non-finite constant {value} is prohibited")
    trace = json.loads(Path(path).read_text(encoding="utf-8"), parse_constant=invalid_constant)
    return validate_trace(trace)
