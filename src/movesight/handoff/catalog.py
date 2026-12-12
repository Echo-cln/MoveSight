"""Authoritative 42-action registry; configurations are data, not executable text."""
from __future__ import annotations

import importlib.util
import json
import math
import os
from pathlib import Path
import re

KINDS = {"angle": 3, "distance": 2, "vertical_offset": 2,
         "horizontal_offset": 2, "line_offset": 3, "angle_difference": 6,
         "distance_difference": 4, "sync_peak": 4, "stability": 2}
REGIONS = {"left_upper_arm", "right_upper_arm", "left_forearm", "right_forearm", "torso", "pelvis", "left_thigh", "right_thigh", "left_shin", "right_shin", "left_foot", "right_foot"}


def project_root():
    override = os.environ.get("MOVESIGHT_HANDOFF_ROOT")
    if override:
        return Path(override).expanduser().resolve()
    for parent in Path(__file__).resolve().parents:
        if (parent / "configs/handoff/actions").is_dir():
            return parent
    raise FileNotFoundError("Cannot locate configs/handoff/actions. Use the source ZIP / editable install or MOVESIGHT_HANDOFF_ROOT.")


def _safe_id(action_id):
    if not isinstance(action_id, str) or not re.fullmatch(r"[a-z][a-z0-9_]*", action_id):
        raise ValueError("action_id must contain lowercase ASCII letters, digits or underscores")


def load_action(action_id):
    _safe_id(action_id)
    path = project_root() / "configs/handoff/actions" / (action_id + ".json")
    if not path.is_file():
        raise ValueError(f"Unknown action_id: {action_id}")
    action = json.loads(path.read_text(encoding="utf-8"))
    errors = validate_action(action)
    if errors:
        raise ValueError("Invalid action config: " + "; ".join(errors))
    return action


def list_actions():
    paths = (project_root() / "configs/handoff/actions").glob("*.json")
    actions = [load_action(p.stem) for p in paths]
    return sorted(actions, key=lambda a: (a["excel_row"], a["action_id"]))


def validate_action(action):
    errors = []
    if not isinstance(action, dict):
        return ["action config must be an object"]
    aid = action.get("action_id", "<missing>")
    try:
        _safe_id(aid)
    except ValueError as exc:
        errors.append(str(exc))
    for key in ("name_zh", "category", "variant_id"):
        if not isinstance(action.get(key), str) or not action[key]:
            errors.append(f"{aid}: missing {key}")
    if action.get("schema_version") != "1.0":
        errors.append(f"{aid}: schema_version must be 1.0")
    camera = action.get("camera", {})
    if not isinstance(camera, dict) or not camera.get("allowed"):
        errors.append(f"{aid}: camera.allowed required")
    phases = action.get("phases", [])
    phase_ids = [p.get("id") for p in phases if isinstance(p, dict)]
    if not phase_ids or len(phase_ids) != len(phases) or len(set(phase_ids)) != len(phase_ids):
        errors.append(f"{aid}: nonempty unique phase IDs required")
    metrics = action.get("metrics", [])
    if not metrics:
        errors.append(f"{aid}: at least one observable metric required")
    metric_ids = set()
    for metric in metrics:
        if not isinstance(metric, dict):
            errors.append(f"{aid}: metric must be object")
            continue
        mid = metric.get("id")
        if not isinstance(mid, str) or not mid or mid in metric_ids:
            errors.append(f"{aid}: metric IDs must be nonempty and unique")
        metric_ids.add(mid)
        kind, points = metric.get("kind"), metric.get("points", [])
        if kind not in KINDS or not isinstance(points, list) or len(points) != KINDS.get(kind, -1):
            errors.append(f"{aid}/{mid}: unknown kind or wrong number of points")
        elif any(isinstance(i, bool) or not isinstance(i, int) or not 0 <= i < 33 for i in points):
            errors.append(f"{aid}/{mid}: invalid landmark index")
        if metric.get("region") not in REGIONS:
            errors.append(f"{aid}/{mid}: unknown region")
        for key in ("weight", "tolerance", "bad_delta"):
            value = metric.get(key)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                errors.append(f"{aid}/{mid}: {key} must be finite")
        if all(isinstance(metric.get(k), (float, int)) for k in ("weight", "tolerance", "bad_delta")):
            if metric["weight"] <= 0 or metric["tolerance"] < 0 or metric["bad_delta"] <= metric["tolerance"]:
                errors.append(f"{aid}/{mid}: require weight>0 and 0<=tolerance<bad_delta")
        applies = metric.get("phases", [])
        if not isinstance(applies, list) or not applies or any(p != "*" and p not in phase_ids for p in applies):
            errors.append(f"{aid}/{mid}: phases must name configured phases or *")
    if any(r not in REGIONS for r in action.get("regions", [])):
        errors.append(f"{aid}: unknown region in regions")
    return errors


def describe_action(action, *, summary=False):
    """Keep the input configuration stable while exposing runtime capabilities."""
    from .phase_detectors.signals import PROFILES
    from .sides import UNILATERAL
    key = action["action_id"]
    checks = importlib.import_module("movesight.handoff.actions." + key).CHECKS
    profile = PROFILES[key]
    result = {k: action[k] for k in ("action_id", "name_zh", "category", "excel_row",
                                    "implementation_status")} if summary else dict(action)
    result["capabilities"] = {
        "auto_phases": True, "cycle_family": profile.family, "signal_ids": list(profile.channels),
        "special_check_count": len(checks), "special_score_weight": 0,
        "same_right_side_mapping": action["camera"].get("required_visible_side") == "left",
        "requires_working_side_on_right": key in UNILATERAL,
        "calibration": "pending_teacher_confirmation"}
    if not summary:
        result["capabilities"]["special_checks"] = [
            {"id": c.check_id, "label_zh": c.title, "phase_id": c.phase} for c in checks]
    return result


def validate_catalog():
    from .phase_detectors.signals import PROFILES
    errors = []
    root = project_root()
    index = json.loads((root / "configs/handoff/action_index.json").read_text(encoding="utf-8"))
    expected = {a["action_id"]: a for a in index}
    paths = list((root / "configs/handoff/actions").glob("*.json"))
    actual = {p.stem for p in paths}
    if set(PROFILES) != actual:
        errors.append("Motion profile IDs must exactly match action configuration IDs")
    if len(expected) != 42:
        errors.append(f"Authoritative index has {len(expected)} entries; expected 42")
    if actual != set(expected):
        errors.append(f"Catalog mismatch: missing={sorted(set(expected)-actual)}, unexpected={sorted(actual-set(expected))}")
    for path in paths:
        try:
            action = json.loads(path.read_text(encoding="utf-8"))
            errors.extend(validate_action(action))
            source = expected.get(path.stem)
            if source and any(action.get(k) != source.get(k) for k in ("action_id", "name_zh", "category", "excel_row")):
                errors.append(f"{path.stem}: does not match Excel index")
            hook = root / "src/movesight/handoff/actions" / (path.stem + ".py")
            if not hook.is_file():
                errors.append(f"{path.stem}: missing unique action hook")
                continue
            if not list((root / "docs/comparison/actions").glob("??_" + path.stem + ".md")):
                errors.append(f"{path.stem}: missing action documentation")
            module = importlib.import_module("movesight.handoff.actions." + path.stem)
            if module.ACTION_ID != path.stem or not callable(module.additional_checks):
                errors.append(f"{path.stem}: incorrect action hook")
            ids = {c.check_id for c in module.CHECKS}
            if not ids or len(ids) != len(module.CHECKS):
                errors.append(f"{path.stem}: empty or duplicate special checks")
            phases = {p["id"] for p in action["phases"]}
            if any(c.phase not in phases or (c.baseline and c.baseline not in phases) for c in module.CHECKS):
                errors.append(f"{path.stem}: special check phase not in configuration")
            if set(PROFILES[path.stem].channels) - {m["id"] for m in action["metrics"]}:
                errors.append(f"{path.stem}: unknown detector signal")
        except (OSError, ValueError, TypeError, KeyError, ImportError, AttributeError) as exc:
            errors.append(f"{path.name}: {exc}")
    return errors
