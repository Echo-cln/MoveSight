"""Post-training comparisons for the local workbench. Never emits B/C events."""
from __future__ import annotations

from threading import Lock
from uuid import uuid4

from movesight.handoff.catalog import describe_action, list_actions, load_action
from movesight.handoff.compatibility import compatibility
from movesight.handoff.report import evidence_svg, report_markdown
from movesight.handoff.trace import validate_trace
from movesight.handoff.video import extract_video, import_pose_rows
from movesight.handoff.workflow import compare_inputs, detect_trace
from .storage import utc_now


class Busy(RuntimeError):
    pass


def catalog(key=None):
    def describe(action):
        return {**describe_action(action, summary=key is None), "variant_id": action["variant_id"],
                "compatibility": compatibility(action["action_id"])}
    if key is not None:
        return describe(load_action(key))
    return {"actions": [describe(a) for a in list_actions()], "mode": "post_training_only"}


def _string(value, name):
    if not isinstance(value, str) or not value.strip() or len(value) > 160:
        raise ValueError(f"Invalid {name}")
    return value


def _camera(spec, action):
    camera = {k: _string(spec.get(k), k) for k in ("view", "visible_side", "facing")}
    if camera["view"] not in action["camera"]["allowed"]:
        raise ValueError("机位与动作版本不符")
    if camera["view"] == "side" and (camera["visible_side"] not in ("left", "right")
                                     or camera["facing"] not in ("left", "right")):
        raise ValueError("侧拍要分别注明人体可见侧和画面朝向")
    if camera["view"] == "front" and (camera["visible_side"], camera["facing"]) != ("both", "front"):
        raise ValueError("正拍应注明双侧和正面朝向")
    return camera


def _rep(store, spec, action):
    ids = {k: _string(spec.get(k), k) for k in ("session_id", "set_id", "rep_id")}
    data = store.record(ids["session_id"])
    if not data or data["status"] not in ("completed", "stopped", "ended", "interrupted", "error"):
        raise ValueError("请选择已结束的训练记录")
    matches = [r for r in data["attempts"] if r["event_type"] == "rep.closed"
               and r["status"] == "completed" and r["rep_id"] == ids["rep_id"]
               and r["meta"]["set_id"] == ids["set_id"] and r["meta"]["session_id"] == ids["session_id"]]
    if len(matches) != 1:
        raise ValueError("本组没有唯一对应的已完成动作")
    event = matches[0]
    if compatibility(action["action_id"])["live_id"] != event["exercise_id"]:
        raise ValueError("复盘动作与这次实时训练的动作不一致")
    # Check the original camera declaration for the matching group, not plan[0].
    for i, part in enumerate(data.get("plan", [])):
        if ids["set_id"].startswith(f"set-{i}-"):
            expected = {"left_side": ("side", "left"), "right_side": ("side", "right"),
                        "front": ("front", "both")}.get(part.get("view"))
            if expected and expected != (spec["view"], spec["visible_side"]):
                raise ValueError("与该组原始训练机位不符")
    link = dict(ids, exercise_id=event["exercise_id"], context_rev=event["meta"]["context_rev"],
                event_id=event["meta"]["event_id"], start_ms=event["start_ms"], end_ms=event["end_ms"],
                start_frame_id=event["start_frame_id"], end_frame_id=event["end_frame_id"])
    return data, link


def _in_window(frame, link):
    return (link["start_ms"] <= frame["t_ms"] <= link["end_ms"] and
            link["start_frame_id"] <= frame["frame_id"] <= link["end_frame_id"])


def _restore_recording(trace, index):
    # The recorder writes a VFR timebase starting at zero. Match both columns.
    by_id = {i["video_frame_index"]: i for i in index}
    if not by_id or len(by_id) != len(index) or len(trace["frames"]) != len(index):
        raise ValueError("录像索引不完整，不能匹配原帧")
    if 0 not in by_id:
        raise ValueError("录像缺少首帧索引")
    origin = by_id[0]["video_pts_ms"]
    source_origin = by_id[0]["source_t_ms"]
    restored = []
    for f in trace["frames"]:
        record = by_id.get(f["frame_id"])
        if not record or abs(record["video_pts_ms"] - origin - f["t_ms"]) > 1:
            raise ValueError("录像时间轴与原帧索引不匹配")
        if (abs(record["source_t_ms"] - source_origin - (record["video_pts_ms"] - origin)) > 1
                or (restored and (record["source_frame_id"] <= restored[-1]["frame_id"]
                                  or record["source_t_ms"] <= restored[-1]["t_ms"]))):
            raise ValueError("录像的源时间或原帧编号与索引不匹配")
        restored.append(dict(f, frame_id=record["source_frame_id"], t_ms=record["source_t_ms"],
                             video_frame_index=f["frame_id"], video_pts_ms=record["video_pts_ms"]))
    # Addresses now refer to the session. The standalone replay command must not
    # mistake them for encoded file offsets.
    return {**trace, "frames": restored, "source": {**trace["source"], "kind": "imported",
             "timestamp_quality": "recording_index_source_ms"}}


def _video_window(action, trace, data, link, *, automatic):
    """B starts at departure. Include nearby resting frames only for a unique in-rep peak."""
    frames = trace["frames"]
    strict = [f for f in frames if _in_window(f, link)]
    if not automatic or not strict or detect_trace(action, dict(trace, frames=strict))["phases"]:
        return strict
    start, end = link["start_ms"], link["end_ms"]
    lower, upper = start - 600, end + 600
    for other in data["attempts"]:
        if other["meta"]["event_id"] == link["event_id"]:
            continue
        if other.get("end_ms") is not None and other["end_ms"] < start:
            lower = max(lower, other["end_ms"] + 1)
        elif other["start_ms"] > end:
            upper = min(upper, other["start_ms"] - 1)
        else:
            return strict
    context = [f for f in frames if lower <= f["t_ms"] <= upper and
               (_in_window(f, link) or (f["t_ms"] < start and f["frame_id"] < link["start_frame_id"])
                or (f["t_ms"] > end and f["frame_id"] > link["end_frame_id"]))]
    if len(context) == len(strict):
        return strict
    candidates = detect_trace(action, dict(trace, frames=context))["stage_detection"]["cycles"]
    if len(candidates) != 1:
        return strict
    candidate = candidates[0]
    peak = candidate["evidence"].get("peak_t_ms")
    anchor = next((f for f in strict if f["t_ms"] == peak), None)
    overlap = min(candidate["end_t_ms"], end) - max(candidate["start_t_ms"], start)
    if not anchor or 2 * overlap < end - start:
        return strict
    link["rest_context"] = {"max_extra_ms_per_side": 600, "peak_frame_id": anchor["frame_id"],
                            "peak_ms": peak, "start_ms": candidate["start_t_ms"],
                            "end_ms": candidate["end_t_ms"], "original_samples": len(strict)}
    return context


def _rep_input(store, model, spec, action, camera, phases, auto):
    data, link = _rep(store, spec, action)
    sid = link["session_id"]
    recording = data.get("recording", {})
    upload = data.get("configuration", {}).get("training", {}).get("upload_id")
    media = None
    if data.get("input_kind") == "video" and upload:
        try:
            media = store.upload_path(upload)
        except ValueError:
            media = None  # The original upload may have been deleted.
    if media and media.is_file():
        source = "original_upload"
    elif recording.get("status") == "ready" and recording.get("video_relative_path"):
        media = store.safe_path(recording["video_relative_path"])
        if media.parent != store.root / "media":
            raise ValueError("录像位置不正确")
        source = "recording_index"
    else:
        media = None
    if media and media.is_file():
        trace, stats = extract_video(media, action, model=model, phases=[], **camera)
        if source == "recording_index":
            trace = _restore_recording(trace, store.recording_index(sid))
        trace["frames"] = _video_window(action, trace, data, link, automatic=auto and not phases)
        trace["phases"] = phases
    else:
        source, stats = "sampled_pose", None
        rows = [r for r in store.comparison_poses(sid, link["start_ms"], link["end_ms"])
                if _in_window(r["meta"], link)]
        if rows:
            trace = import_pose_rows(rows, action, source={"session_id": sid},
                                     phases=phases, **camera)
        else:
            raise ValueError("该次训练已无原片、录像或可用骨架，原有计次保留")
    link["evidence_source"] = source
    link["sample_count"] = len(trace["frames"])
    trace["source"]["session_window"] = link
    return trace, link, stats


def _input(spec, action, store, model, *, user, auto=True):
    if not isinstance(spec, dict):
        raise ValueError("Expected a user/reference object")
    modes = set(spec) & {"trace", "upload_id", "session_id"}
    if len(modes) != 1:
        raise ValueError("Choose one trace, upload_id or completed session rep")
    if "trace" in modes:
        if set(spec) != {"trace"}:
            raise ValueError("Put trace metadata inside trace")
        trace = validate_trace(spec["trace"])
        # Client-supplied provenance is not authority for a record or teacher approval.
        trace = {**trace, "source": {"kind": trace["source"]["kind"], "input": "inline_unverified"},
                 "reference_approval": "not_reviewed"}
        return trace, None, None
    allowed = {"view", "visible_side", "facing", "working_side", "phases"}
    allowed.update({"session_id", "set_id", "rep_id"} if "session_id" in modes else {"upload_id"})
    if set(spec) - allowed:
        raise ValueError("Use only server upload IDs or an exact completed rep, never a file path")
    camera = _camera(spec, action)
    phases = spec.get("phases", [])
    if not isinstance(phases, list):
        raise ValueError("phases must be an array")
    if "session_id" in modes:
        if not user:
            raise ValueError("Reference must be an uploaded video or a trace")
        trace, link, stats = _rep_input(store, model, spec, action, camera, phases, auto)
    else:
        uid = _string(spec["upload_id"], "upload_id")
        media = store.upload_path(uid)
        trace, stats = extract_video(media, action, model=model, phases=phases, **camera)
        trace["source"]["upload_id"] = uid
        link = None
    if "working_side" in spec:
        trace["working_side"] = spec["working_side"]
    return validate_trace(trace), link, stats


class ComparisonService:
    def __init__(self, store, controller):
        self.store = store
        self.controller = controller
        self._busy = Lock()

    def run(self, body):
        if not self._busy.acquire(blocking=False):
            raise Busy("正在分析另一份复盘")
        try:
            active = self.controller.current
            if active and active.thread.is_alive():
                raise Busy("请在训练结束后分析，原计次与动作评价保持不变")
            return self._run(body)
        finally:
            self._busy.release()

    def _run(self, body):
        fields = {"action_id", "user", "reference", "variant_id", "auto_phases", "allow_provisional",
                  "cycle", "reference_cycle", "all_cycles"}
        if not isinstance(body, dict) or set(body) - fields:
            raise ValueError("Unsupported comparison parameters")
        action = load_action(body["action_id"])
        if body.get("variant_id", action["variant_id"]) != action["variant_id"]:
            raise ValueError("请选择相同参考变式")
        options = {k: body[k] for k in ("cycle", "reference_cycle", "all_cycles", "allow_provisional") if k in body}
        options["auto_phases"] = body.get("auto_phases", True)
        for key, value in options.items():
            if key in ("cycle", "reference_cycle"):
                if type(value) is not int or value < 1:
                    raise ValueError("Cycle numbers start at 1")
            elif type(value) is not bool:
                raise ValueError(f"{key} must be a boolean")
        a = body["user"]
        if isinstance(a, dict) and "session_id" in a and (options.get("all_cycles") or options.get("cycle", 1) != 1):
            raise ValueError("已关联一次训练动作，请勿另选用户周期")
        args = action, self.store, self.controller.model
        u, link, us = _input(body["user"], *args, user=True, auto=options["auto_phases"])
        r, _, rs = _input(body["reference"], *args, user=False)
        report, u, r = compare_inputs(action, u, r, **options)
        if link and u.get("stage_detection", {}).get("cycle_count", 0) > 1:
            raise ValueError("原计次窗口包含多个候选动作，请复核后提交该次阶段边界")
        # No time interpolation across holes in a sparse historical record.
        if link and link["evidence_source"] == "sampled_pose" and report["status"] != "rejected":
            samples = u["frames"]
            times = [link["start_ms"], *(f["t_ms"] for f in samples), link["end_ms"]]
            if (len(samples) < 7 or max(b-a for a,b in zip(times, times[1:])) > 250
                    or any(not any(f["landmarks"]) for f in samples)):
                from movesight.handoff.pipeline import compare
                missing = {k:v for k,v in u.items() if k not in ("phase_source", "selected_cycle", "stage_detection")}
                report = compare(action, dict(missing, phases=[]), r)
                report["reason_codes"] = ["SAMPLED_POSE_INSUFFICIENT"]
                report["feedback"] = [{"code": "SAMPLED_POSE_INSUFFICIENT", "severity": "evidence_required",
                                       "text": "抽样骨架缺失或时间间隔过大，请使用原视频复核。原计次保留。"}]
        rid = uuid4().hex
        report["post_training"] = {"report_id": rid, "link": link, "affects_live_counts": False,
                                   "vision": {"user": us, "reference": rs}}
        info = dict(report_id=rid, created_at=utc_now(), action_id=action["action_id"],
                    variant_id=action["variant_id"], status=report["status"], score=report["score"],
                    score_status=report["score_status"], **(link or {}))
        self.store.save_comparison(info, report, report_markdown(report), evidence_svg(report, u, r))
        return {"report_id": rid, "report": report}
