"""42-action phase-aware reference comparison, with auditable uncertainty.

This is an engineering prototype of visual similarity. It does not certify
exercise safety, reference correctness, muscle recruitment, grip or contact.
"""
from __future__ import annotations

import hashlib
import importlib
import json
from statistics import mean

from .alignment import MAX_PHASE_SAMPLES, dtw_path, sample_indices
from .catalog import validate_action
from .features import SEQUENCE_KINDS, metric_value, sequence_value
from .geometry import VISIBILITY_MIN, point, region_iou, torso
from .scoring import membership_score, provisional_band
from .trace import phase_frames, validate_trace
from .sides import action_for_side, working_side_matches
from . import __version__


def _digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()


def _round(value):
    return round(value, 6) if value is not None else None


def _evidence(user_frame, reference_frame):
    return {
        "user_frame_id": user_frame["frame_id"], "user_t_ms": user_frame["t_ms"],
        "reference_frame_id": reference_frame["frame_id"], "reference_t_ms": reference_frame["t_ms"],
    }


def _applies(metric, phase_id):
    return "*" in metric["phases"] or phase_id in metric["phases"]


def _provenance(action, user_trace, reference_trace):
    scales = {}
    for label, trace in (("user", user_trace), ("reference", reference_trace)):
        sources = {}
        for f in trace["frames"]:
            t = torso(f, trace["width"], trace["height"])
            name = t[3] if t else "unavailable"
            sources[name] = sources.get(name, 0) + 1
        scales[label] = sources
    return {
        "engine": "movesight.handoff", "engine_version": __version__,
        "action_config_sha256": _digest(action),
        "user_trace_sha256": _digest(user_trace), "reference_trace_sha256": _digest(reference_trace),
        "user_source": user_trace["source"], "reference_source": reference_trace["source"],
        "reference_approval": reference_trace.get("reference_approval", "not_provided"),
        "calibration_status": action.get("scoring", {}).get("calibration_status", "pending_teacher_confirmation"),
        "phase_source": {role: trace.get("phase_source", "manual" if trace["phases"] else "missing")
                         for role, trace in (("user", user_trace), ("reference", reference_trace))},
        "measured_landmarks": action.get("required_landmarks", []),
        "anatomical_side": action["camera"].get("required_visible_side", "both"),
        "projection": "aspect_corrected_2d_no_camera_rotation_or_mirroring",
        "normalization_sources": scales,
        "visibility_threshold": VISIBILITY_MIN,
        "required_coverage_for_total": 1.0,
        "max_dtw_samples_per_phase": MAX_PHASE_SAMPLES,
        "score_interpretation": "projected_skeleton_similarity_to_selected_reference_not_accuracy_or_safety_probability",
        "user_camera": {k: user_trace.get(k) for k in ("view", "facing", "visible_side")},
        "reference_camera": {k: reference_trace.get(k) for k in ("view", "facing", "visible_side")},
    }


def _base_report(action, user_trace, reference_trace):
    from .observations import describe_trace

    return {
        "schema_version": "1.0", "action_id": action["action_id"], "name_zh": action["name_zh"],
        "variant_id": action["variant_id"], "implementation_status": action.get("implementation_status", "configured"),
        "status": "pending", "score": None, "provisional_score": None, "diagnostic_score": None,
        "score_status": "pending_calibration", "band": None,
        "coverage": {}, "phases": [], "metrics": [], "differences": [], "feedback": [],
        "region_comparisons": [], "reason_codes": [], "extension_findings": [],
        "unimplemented_checks": action.get("extensions", []),
        "limitations": [
            "百分制、容差、权重和档位均为待老师确认的工程示例；相似度不是正确率或安全概率。",
            "仅比较同动作、同变式、同机位和同朝向；输入的阶段边界和参考动作正确性需人工审核。",
            "投影骨架不能直接确认握法、负重、器械接触、肌肉发力、肩胛或脊柱细节。",
            "区域 IoU 来自固定宽度骨架代理区域，不是真实人体面积，不参与默认总分。",
            "只在同一阶段内配帧，每阶段最多 160 个采样帧，瞬时细节须回看原视频。",
            "每份分项结果对应一个周期或保持时段，自动阶段边界需要复核。",
        ],
        "provenance": _provenance(action, user_trace, reference_trace),
        "observations": {"user": describe_trace(user_trace), "reference": describe_trace(reference_trace)},
        "scoring": {
            "metric_score_formula": "100 * clip(1 - max(0, abs(user-reference)-tolerance)/(bad_delta-tolerance), 0, 1)",
            "aggregation": "mean paired scores within phase; equal mean over each metric's applicable phases; normalized metric weights",
            "missing_policy": "Never replace a missing observation with zero error; withhold full score unless all metric-phase evidence is complete.",
            "region_iou_weight": 0,
        },
    }


def _reject(report, code, message, status="rejected"):
    report["status"] = status
    report["score_status"] = "not_scored"
    report["reason_codes"].append(code)
    report["feedback"].append({"code": code, "text": message, "severity": "evidence_required", "score_impact": "none; total withheld"})
    return report


def _phase_coverage(trace):
    if not trace["phases"]:
        return 0
    start, end = trace["phases"][0]["start_frame"], trace["phases"][-1]["end_frame"]
    inside = [f["frame_id"] for f in trace["frames"] if start <= f["frame_id"] <= end]
    return sum(not any(p["start_frame"] <= fid <= p["end_frame"] for p in trace["phases"]) for fid in inside)


def _motion_observed(action, trace):
    if action["action_id"] == "forearm_plank" or action.get("motion_type") == "hold":
        return True
    for metric in action["metrics"]:
        if metric["kind"] in SEQUENCE_KINDS:
            continue
        values = []
        for phase in action["phases"]:
            if _applies(metric, phase["id"]):
                values.extend(metric_value(metric, f, trace["width"], trace["height"]) for f in phase_frames(trace, phase["id"]))
        visible = [v for v in values if v is not None]
        if len(visible) >= 2 and max(visible) - min(visible) > 1e-6:
            return True
    return False


def _pointwise_result(metric, user_frames, reference_frames, user_values, reference_values, path, ui, ri):
    pairs = []
    for i, j in path:
        u, r = user_values[ui[i]], reference_values[ri[j]]
        if u is None or r is None:
            continue
        delta = u - r
        pairs.append({"user_value": u, "reference_value": r, "signed_delta": delta,
                      "score": membership_score(delta, metric["tolerance"], metric["bad_delta"]),
                      **_evidence(user_frames[ui[i]], reference_frames[ri[j]])})
    u_count = sum(v is not None for v in user_values)
    r_count = sum(v is not None for v in reference_values)
    coverage = min(u_count / len(user_frames), r_count / len(reference_frames))
    if not pairs:
        return {"status": "unknown", "reason": "NO_VALID_PAIRED_OBSERVATIONS", "score": None,
                "coverage": coverage, "user_valid_frames": u_count, "reference_valid_frames": r_count,
                "user_total_frames": len(user_frames), "reference_total_frames": len(reference_frames)}
    worst = max(pairs, key=lambda p: abs(p["signed_delta"]))
    return {
        "status": "complete" if coverage == 1.0 else "partial",
        "score": mean(p["score"] for p in pairs),
        "coverage": coverage, "user_valid_frames": u_count, "reference_valid_frames": r_count,
        "user_total_frames": len(user_frames), "reference_total_frames": len(reference_frames),
        "comparison_count": len(pairs), "mean_signed_delta": mean(p["signed_delta"] for p in pairs),
        "mean_absolute_delta": mean(abs(p["signed_delta"]) for p in pairs),
        "user_value": mean(p["user_value"] for p in pairs), "reference_value": mean(p["reference_value"] for p in pairs),
        "max_absolute_delta": abs(worst["signed_delta"]), "worst_evidence": worst,
        "difference_summary": "Mean of shared-path comparisons; worst evidence retains the original frame and timestamp.",
    }


def _sequence_result(metric, user_frames, reference_frames, user_size, reference_size):
    u, ud = sequence_value(metric, user_frames, *user_size)
    r, rd = sequence_value(metric, reference_frames, *reference_size)
    if u is None or r is None:
        return {"status": "unknown", "reason": "SEQUENCE_EVIDENCE_UNAVAILABLE", "score": None, "coverage": 0.0,
                "user_sequence_evidence": ud, "reference_sequence_evidence": rd}
    delta = u - r
    # Sequence evidence retains exact peak event frames; a phase-center frame
    # supplies an address for metrics such as variance that have no single cause.
    uf = next((f for f in user_frames if f["frame_id"] == ud.get("arm_peak_frame")), user_frames[len(user_frames) // 2])
    rf = next((f for f in reference_frames if f["frame_id"] == rd.get("arm_peak_frame")), reference_frames[len(reference_frames) // 2])
    score = membership_score(delta, metric["tolerance"], metric["bad_delta"])
    return {"status": "complete", "score": score, "coverage": 1.0, "comparison_count": 1,
            "mean_signed_delta": delta, "mean_absolute_delta": abs(delta), "max_absolute_delta": abs(delta),
            "user_value": u, "reference_value": r,
            "user_sequence_evidence": ud, "reference_sequence_evidence": rd,
            "worst_evidence": {**_evidence(uf, rf), "user_value": u, "reference_value": r, "signed_delta": delta, "score": score,
                               "evidence_scope": "whole_annotated_phase_before_dtw"}}


def compare(action, user_trace, reference_trace, *, allow_provisional=False):
    """Compare an explicitly annotated action repetition/hold to its reference.

    Invalid JSON/schema/config => ValueError. Incompatible metadata or missing
    evidence => structured report with score=None. No hidden data substitution.
    """
    if not isinstance(allow_provisional, bool):
        raise ValueError("allow_provisional must be an explicit boolean")
    errors = validate_action(action)
    if errors:
        raise ValueError("Invalid action: " + "; ".join(errors))
    validate_trace(user_trace)
    validate_trace(reference_trace)
    original_action = action
    if user_trace.get("visible_side") == reference_trace.get("visible_side"):
        action = action_for_side(action, user_trace.get("visible_side"))
    report = _base_report(action, user_trace, reference_trace)
    report["provenance"]["base_config_sha256"] = _digest(original_action)
    report["provenance"]["right_side_mapping"] = action is not original_action
    for label, trace in (("user", user_trace), ("reference", reference_trace)):
        if trace["action_id"] != action["action_id"]:
            return _reject(report, "ACTION_MISMATCH", f"{label} 的动作 ID 与配置不一致。")
        if trace["variant_id"] != action["variant_id"]:
            return _reject(report, "VARIANT_MISMATCH", f"{label} 的参考变式不同；请选相同器械/练法/目标范围的参考。")
        if trace["view"] not in action["camera"]["allowed"]:
            return _reject(report, "VIEW_NOT_SUPPORTED", f"{label} 的机位不在该动作已配置机位内。")
        if not working_side_matches(action, trace):
            return _reject(report, "WORKING_SIDE_MISMATCH", f"{label} 需记录与当前机位相符的训练侧，并使用同侧参考。")
        if trace["view"] == "side":
            if trace.get("visible_side") not in {"left", "right", "both"}:
                return _reject(report, "VISIBLE_SIDE_REQUIRED", f"{label} 侧拍须声明 visible_side；画面朝向 facing 不能替代人体可见侧。")
        required = action["camera"].get("required_visible_side")
        if required and trace.get("visible_side") != required:
            return _reject(report, "VISIBLE_SIDE_NOT_SUPPORTED", "请明确可见侧并使用同一解剖侧的参考视频。")
    if any(user_trace[k] != reference_trace[k] for k in ("view", "facing")):
        return _reject(report, "CAMERA_MISMATCH", "两路机位或画面朝向不同，不能直接进行当前 2D 比较。")
    if user_trace.get("visible_side") != reference_trace.get("visible_side"):
        return _reject(report, "VISIBLE_SIDE_MISMATCH", "两路人体可见侧不同，当前入口不执行左右镜像。")
    expected_phases = [p["id"] for p in action["phases"]]
    for label, trace in (("user", user_trace), ("reference", reference_trace)):
        actual_phases = [p["id"] for p in trace["phases"]]
        if actual_phases != expected_phases:
            return _reject(report, "PHASES_INCOMPLETE_OR_OUT_OF_ORDER", f"{label} 必须按顺序标注阶段 {expected_phases}；现有 {actual_phases}。", "insufficient_evidence")
        if not trace["frames"]:
            return _reject(report, "NO_FRAMES", f"{label} 没有可比较帧。", "insufficient_evidence")
        if not any(point(f, i, trace["width"], trace["height"]) is not None for f in trace["frames"] for i in range(33)):
            return _reject(report, "NO_VISIBLE_PERSON", f"{label} 无可见点位，请检查是否有人体、遮挡、照明和视频提取。", "insufficient_evidence")
        if _phase_coverage(trace):
            return _reject(report, "UNANNOTATED_GAPS", f"{label} 第一阶段和末阶段之间有未标注帧；先补齐阶段，避免遗漏动作差异。", "insufficient_evidence")
        if not _motion_observed(action, trace):
            return _reject(report, "NO_OBSERVED_MOTION", f"{label} 的已配置动态指标没有可见变化；静态截图不能证明完成动态动作。", "insufficient_evidence")
    user_size, reference_size = (user_trace["width"], user_trace["height"]), (reference_trace["width"], reference_trace["height"])
    records = {m["id"]: [] for m in action["metrics"]}
    total_pairs, complete_pairs, covered_pairs = 0, 0, 0
    for phase in action["phases"]:
        pid = phase["id"]
        uf, rf = phase_frames(user_trace, pid), phase_frames(reference_trace, pid)
        metrics = [m for m in action["metrics"] if _applies(m, pid)]
        per_frame = [m for m in metrics if m["kind"] not in SEQUENCE_KINDS]
        u_values = {m["id"]: [metric_value(m, f, *user_size) for f in uf] for m in per_frame}
        r_values = {m["id"]: [metric_value(m, f, *reference_size) for f in rf] for m in per_frame}
        ui, ri = sample_indices(len(uf)), sample_indices(len(rf))
        uv = [[u_values[m["id"]][i] for m in per_frame] for i in ui]
        rv = [[r_values[m["id"]][i] for m in per_frame] for i in ri]
        path = dtw_path(uv, rv, [m["bad_delta"] for m in per_frame])
        phase_results = []
        for metric in metrics:
            if metric["kind"] in SEQUENCE_KINDS:
                result = _sequence_result(metric, uf, rf, user_size, reference_size)
            else:
                result = _pointwise_result(metric, uf, rf, u_values[metric["id"]], r_values[metric["id"]], path, ui, ri)
            result.update({"metric_id": metric["id"], "label_zh": metric["label_zh"], "phase_id": pid,
                           "phase_name_zh": phase.get("name_zh", pid), "region": metric["region"], "unit": metric["unit"]})
            records[metric["id"]].append(result)
            phase_results.append(result)
            total_pairs += 1
            complete_pairs += result["status"] == "complete"
            covered_pairs += result["score"] is not None
            if result["score"] is not None and result.get("max_absolute_delta", 0) > metric["tolerance"]:
                worst = result["worst_evidence"]
                direction = "higher" if worst["signed_delta"] > 0 else "lower"
                tip = metric.get("feedback", {}).get(direction, "请对照同阶段参考，检查该区域的位置与动作范围。")
                difference = {"metric_id": metric["id"], "label_zh": metric["label_zh"], "phase_id": pid,
                              "phase_name_zh": phase.get("name_zh", pid), "region": metric["region"], "unit": metric["unit"],
                              "mean_signed_delta": _round(result["mean_signed_delta"]),
                              "max_absolute_delta": _round(result["max_absolute_delta"]), "score": _round(result["score"]),
                              "tolerance": metric["tolerance"], "bad_delta": metric["bad_delta"],
                              "evidence": {k: _round(v) if isinstance(v, float) else v for k, v in worst.items()},
                              "suggestion": tip, "observability": "projected_skeleton_only"}
                report["differences"].append(difference)
            if result["status"] != "complete":
                report["feedback"].append({"code": "METRIC_EVIDENCE_INCOMPLETE", "phase_id": pid, "metric_id": metric["id"],
                                           "text": f"{phase.get('name_zh', pid)}：{metric['label_zh']} 的证据不完整，检查点位可见度或补拍。",
                                           "severity": "evidence_required", "score_impact": "total_withheld"})
        denominator = sum(m["weight"] for m in metrics if next(r for r in phase_results if r["metric_id"] == m["id"])["score"] is not None)
        phase_score = sum(m["weight"] * next(r for r in phase_results if r["metric_id"] == m["id"])["score"] for m in metrics if next(r for r in phase_results if r["metric_id"] == m["id"])["score"] is not None) / denominator if denominator else None
        report["phases"].append({"id": pid, "name_zh": phase.get("name_zh", pid),
                                 "status": ("not_scored" if not phase_results else "complete" if all(r["status"] == "complete" for r in phase_results) else "partial"),
                                 "score_scope_note": ("此阶段用于动作顺序/回看；配置未给该阶段分配评分指标。" if not phase_results else "仅评分配置中适用于本阶段的指标。"),
                                 "diagnostic_score": _round(phase_score), "metrics": phase_results,
                                 "user_start_frame": uf[0]["frame_id"], "user_end_frame": uf[-1]["frame_id"],
                                 "reference_start_frame": rf[0]["frame_id"], "reference_end_frame": rf[-1]["frame_id"],
                                 "user_duration_ms": uf[-1]["t_ms"] - uf[0]["t_ms"],
                                 "reference_duration_ms": rf[-1]["t_ms"] - rf[0]["t_ms"],
                                 "sampled_user_frames": len(ui), "sampled_reference_frames": len(ri),
                                 "original_user_frames": len(uf), "original_reference_frames": len(rf),
                                 "alignment": [{**_evidence(uf[ui[i]], rf[ri[j]])} for i, j in path]})
        for region in action.get("regions", []):
            observations = []
            for i, j in path:
                value = region_iou(uf[ui[i]], rf[ri[j]], user_size, reference_size, region)
                if value is not None:
                    observations.append({"iou": value, **_evidence(uf[ui[i]], rf[ri[j]])})
            report["region_comparisons"].append({"phase_id": pid, "region": region,
                                                  "mean_iou": _round(mean(o["iou"] for o in observations)) if observations else None,
                                                  "valid_pairs": len(observations), "total_pairs": len(path),
                                                  "status": "observed" if observations else "unknown",
                                                  "worst_evidence": min(observations, key=lambda o: o["iou"]) if observations else None,
                                                  "score_weight": 0, "proxy_thickness_torso_units": 0.12,
                                                  "method": "global_hip_translation_torso_scale_fixed_skeleton_strip_no_limb_refit"})
    weight_total, weight_observed, weighted = 0.0, 0.0, 0.0
    for metric in action["metrics"]:
        values = records[metric["id"]]
        available = [r for r in values if r["score"] is not None]
        score = mean(r["score"] for r in available) if available else None
        weight_total += metric["weight"]
        if score is not None:
            weighted += score * metric["weight"]
            weight_observed += metric["weight"]
        report["metrics"].append({"id": metric["id"], "label_zh": metric["label_zh"], "kind": metric["kind"], "region": metric["region"],
                                  "score": _round(score), "weight": metric["weight"], "unit": metric["unit"],
                                  "tolerance": metric["tolerance"], "bad_delta": metric["bad_delta"],
                                  "status": "complete" if values and all(r["status"] == "complete" for r in values) else "partial",
                                  "phases_observed": len(available), "phases_expected": len(values),
                                  "phase_scores": [{"phase_id": r["phase_id"], "score": _round(r["score"]), "coverage": r["coverage"]} for r in values],
                                  "calibration_status": "pending_teacher_confirmation"})
    complete = total_pairs > 0 and complete_pairs == total_pairs and all(r["phases_expected"] > 0 for r in report["metrics"])
    diagnostic = weighted / weight_observed if weight_observed else None
    report["diagnostic_score"] = _round(diagnostic)
    report["coverage"] = {"complete_metric_phase_pairs": complete_pairs, "expected_metric_phase_pairs": total_pairs,
                          "observed_metric_phase_pairs": covered_pairs,
                          "complete_fraction": _round(complete_pairs / total_pairs) if total_pairs else 0.0,
                          "all_core_evidence_complete": complete, "required_fraction_for_full_score": 1.0,
                          "metric_weight_total": weight_total, "metric_weight_observed": weight_observed}
    report["scoring"].update(metric_weight_total=weight_total, metric_weight_observed=weight_observed,
                             full_score_weight_denominator=weight_total if complete else None)
    for metric in report["metrics"]:
        metric["weighted_deduction_from_100"] = _round((100 - metric["score"]) * metric["weight"] / weight_total) if metric["score"] is not None and complete else None
    if complete:
        raw = _round(diagnostic)
        report["provisional_score"] = raw
        band = provisional_band(raw, action.get("scoring"))
        report["band"] = {**band, "calibration_status": "pending_teacher_confirmation"}
        report["status"] = "compared"
        report["score_status"] = "provisional_opt_in" if allow_provisional else "pending_calibration"
        if allow_provisional and band["display"]:
            report["score"] = raw
        elif allow_provisional:
            report["score_status"] = "below_provisional_display_threshold"
    else:
        report["status"] = "insufficient_evidence"
        report["score_status"] = "withheld_incomplete_evidence"
        report["reason_codes"].append("INCOMPLETE_CORE_EVIDENCE")
    # Rank by the same metric and phase weights as the total. Missing observations
    # may support local feedback but cannot be assigned a total score deduction.
    definitions = {m["id"]: m for m in report["metrics"]}
    for d in report["differences"]:
        metric = definitions[d["metric_id"]]
        share = metric["weight"] / weight_total / metric["phases_expected"]
        d["weighted_deduction_from_100"] = _round(share * (100 - d["score"])) if complete else None
        d["severity"] = ("priority_review" if d["max_absolute_delta"] >= d["bad_delta"]
                         else "review" if d["max_absolute_delta"] >= (d["bad_delta"]+d["tolerance"])/2
                         else "minor")
    report["differences"].sort(key=lambda d: (-(d["weighted_deduction_from_100"] or 0), d["score"]))
    for difference in report["differences"][:5]:
        severity = difference["severity"]
        cue = {"priority_review": "优先回看", "review": "对照检查", "minor": "留意细微差异"}[severity]
        ev = difference["evidence"]
        detail = (f"{cue} · {difference['phase_name_zh']} · {difference['label_zh']}。"
                  f"用户第 {ev['user_frame_id']} 帧与参考第 {ev['reference_frame_id']} 帧相差 "
                  f"{ev['signed_delta']:+.3f} {difference['unit']}（用户减参考）。{difference['suggestion']}")
        report["feedback"].append({"code": "REFERENCE_DEVIATION", "phase_id": difference["phase_id"], "region": difference["region"],
                                   "metric_id": difference["metric_id"], "text": detail,
                                   "evidence": ev, "severity": severity, "score_impact": "observable_metric_only"})
    if complete and not report["differences"]:
        report["feedback"].append({"code": "WITHIN_DEMO_TOLERANCE", "text": "可见指标在当前示例容差内接近参考；仍需确认参考版本及未观测细节。", "severity": "info", "score_impact": "none"})
    report["unimplemented_checks"] = action.get("extensions", [])
    try:
        hook = importlib.import_module("movesight.handoff.actions." + action["action_id"])
    except ModuleNotFoundError as exc:
        if exc.name != "movesight.handoff.actions." + action["action_id"]:
            raise
        report["provenance"]["action_hook_status"] = "missing"
        report["limitations"].append("动作扩展入口文件缺失；当前仅运行通用指标。")
    else:
        findings = hook.additional_checks(user_trace, reference_trace, {"action": action, "report": report})
        if not isinstance(findings, list):
            raise ValueError("additional_checks must return a list")
        report["extension_findings"] = findings
        report["provenance"]["action_hook_status"] = "invoked"
        report["provenance"]["extension_score_weight"] = 0
    # Ensure the complete report can be serialized as standards-compliant JSON.
    json.dumps(report, ensure_ascii=False, allow_nan=False)
    return report
