"""Public invariants and example event-state validator.

validate(dto) checks local fields. EventLedger.accept(event) checks identity,
ordering, single-close / single-final, and provides a deterministic audit base.
NOT a SQLite implementation; persistence must enforce unique event_id as well.
"""
from __future__ import annotations
from dataclasses import fields, is_dataclass, asdict
import hashlib
import json
import math
from . import models as m

class ContractError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(f"{code}: {message}")
        self.code = code


def require(condition: bool, code: str, message: str) -> None:
    if not condition:
        raise ContractError(code, message)


def _number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _int(value: object, lower: int = 0) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= lower


def _nonempty(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _version(v: str) -> None:
    require(v == m.SCHEMA_VERSION, "UNSUPPORTED_SCHEMA", f"expected {m.SCHEMA_VERSION}, got {v}")


def _unit_interval(value: object) -> bool:
    return value is None or (_number(value) and 0 <= value <= 1)


def _event_meta(meta: m.EventMeta) -> None:
    _version(meta.schema_version)
    require(all(map(_nonempty, [meta.event_id, meta.session_id])), "INVALID_ID", "empty event/session id")
    require(_int(meta.context_rev) and _int(meta.source_t_ms) and _int(meta.emitted_mono_ns), "INVALID_TIME", "event times/version")
    require(meta.producer in {"vision", "motion", "coaching", "application"}, "INVALID_PRODUCER", "event producer")


def validate(obj: object) -> None:
    """Validate the local contract of a DTO; raises ContractError on invalid input.

    Stateful and cross-object checks live in EventLedger/validate_pair.
    """
    if isinstance(obj, m.FrameMeta):
        _version(obj.schema_version)
        require(_nonempty(obj.session_id), "INVALID_ID", "session_id")
        require(_int(obj.frame_id) and _int(obj.t_ms) and _int(obj.captured_mono_ns), "INVALID_TIME", "frame identity/time")
        require(_int(obj.width, 1) and _int(obj.height, 1), "INVALID_DIMENSIONS", "frame width/height")
    elif isinstance(obj, m.FramePacket):
        validate(obj.meta)
        # The video owner checks numpy dtype, shape, and read-only lifetime before publishing.
        require(obj.rgb is not None, "INVALID_FRAME", "frame buffer missing")
    elif isinstance(obj, m.PoseFrame):
        validate(obj.meta)
        require(len(obj.landmarks) == 33, "INVALID_POSE", "pose must have exactly 33 slots")
        require(obj.tracking_status in {"tracked", "low_quality", "no_person"}, "INVALID_POSE", "status")
        require(_unit_interval(obj.view_confidence), "INVALID_CONFIDENCE", "view_confidence")
        if obj.tracking_status == "no_person":
            require(all(p is None for p in obj.landmarks), "INVALID_POSE", "no_person requires 33 null slots")
        for landmark in obj.landmarks:
            if landmark is not None:
                require(all(_number(x) for x in (landmark.x, landmark.y, landmark.z)), "INVALID_POSE", "non-finite point")
                require(_number(landmark.visibility) and 0 <= landmark.visibility <= 1 and _unit_interval(landmark.presence), "INVALID_POSE", "visibility/presence")
        require(obj.view in {"front", "left_side", "right_side", "oblique", "unknown"}, "INVALID_VIEW", "view")
    elif isinstance(obj, m.SetContext):
        require(_nonempty(obj.session_id) and _nonempty(obj.set_id), "INVALID_ID", "set/session")
        require(_int(obj.context_rev), "INVALID_CONTEXT", "negative context revision")
        require(obj.exercise_id in ("squat", "pushup"), "INVALID_EXERCISE", "exercise")
        require(len(obj.required_check_ids) > 0 and len(set(obj.required_check_ids)) == len(obj.required_check_ids), "INVALID_CHECKS", "required checks empty or repeated")
        require(_nonempty(obj.assessment_profile_id), "INVALID_PROFILE", "profile")
    elif isinstance(obj, m.AnalysisContext):
        validate(obj.set_context)
        require(obj.context_rev == obj.set_context.context_rev, "CONTEXT_MISMATCH", "analysis and set versions differ")
    elif isinstance(obj, m.AnalysisTask):
        validate(obj.frame.meta)
        validate(obj.context)
        require(obj.frame.meta.session_id == obj.context.set_context.session_id, "FRAME_MISMATCH", "task session")
    elif isinstance(obj, m.MotionFrame):
        validate(obj.meta)
        require(_int(obj.context_rev) and _int(obj.completed_reps), "INVALID_MOTION", "negative count/revision")
        require(obj.phase in {"ready", "lowering", "turning", "rising", "unknown"}, "INVALID_MOTION", "phase")
        require(obj.phase_started_ms is None or _int(obj.phase_started_ms), "INVALID_TIME", "phase time")
        require(_unit_interval(obj.candidate_confidence), "INVALID_CONFIDENCE", "candidate_confidence")
    elif isinstance(obj, m.RepEvent):
        _event_meta(obj.meta)
        require(obj.event_type in {"rep.started", "rep.closed"}, "INVALID_EVENT", "rep type")
        require(_nonempty(obj.rep_id) and _int(obj.attempt_index, 1), "INVALID_REP", "rep id/index")
        require(_int(obj.start_ms) and _int(obj.start_frame_id), "INVALID_REP", "start")
        if obj.event_type == "rep.started":
            require(obj.status == "started" and obj.end_ms is None and obj.end_frame_id is None and obj.completed_index is None, "INVALID_REP", "started fields")
        else:
            require(obj.status in {"completed", "incomplete", "aborted"}, "INVALID_REP", "closed status")
            require(_int(obj.end_ms) and _int(obj.end_frame_id), "INVALID_REP", "closed end")
            require(obj.end_ms >= obj.start_ms, "INVALID_REP", "negative span")
            require(obj.status != "completed" or obj.end_ms > obj.start_ms, "INVALID_REP", "completed zero span")
            require((obj.status == "completed") == (obj.completed_index is not None), "INVALID_REP", "completed index mismatch")
            require(obj.completed_index is None or _int(obj.completed_index, 1), "INVALID_REP", "completed index")
            require(obj.status == "completed" or _nonempty(obj.reason_code), "INVALID_REP", "reason required on non-completed")
    elif isinstance(obj, m.CheckResult):
        require(_nonempty(obj.check_id) and obj.verdict in {"pass", "fail", "unknown"}, "INVALID_CHECK", "id/verdict")
        require(_int(obj.start_ms) and _int(obj.end_ms) and obj.end_ms >= obj.start_ms, "INVALID_CHECK", "interval")
        require(_unit_interval(obj.confidence), "INVALID_CHECK", "confidence")
        require(obj.verdict != "unknown" or _nonempty(obj.reason_code), "INVALID_CHECK", "unknown requires reason")
        require(obj.verdict != "fail" or obj.severity in {"low", "medium", "high"}, "INVALID_CHECK", "failure requires severity")
        require(obj.verdict == "fail" or obj.severity is None, "INVALID_CHECK", "severity only for failures")
        for v in obj.metrics:
            require(v.value is None or _number(v.value), "INVALID_METRIC", "non-finite metric")
    elif isinstance(obj, m.QualityEvent):
        _event_meta(obj.meta)
        require(_int(obj.revision, 1) and _nonempty(obj.rep_id), "INVALID_QUALITY", "revision/id")
        require(obj.stage in {"provisional", "final"}, "INVALID_QUALITY", "stage")
        require(obj.stage != "provisional" or obj.overall == "unknown", "INVALID_QUALITY", "provisional overall")
        require(len({x.check_id for x in obj.checks}) == len(obj.checks), "INVALID_QUALITY", "duplicate check ids")
        for c in obj.checks: validate(c)
        if obj.stage == "final" and obj.overall in {"pass", "fail", "unknown"}:
            verdicts = [x.verdict for x in obj.checks]
            expected = "fail" if "fail" in verdicts else "pass" if verdicts and all(x == "pass" for x in verdicts) else "unknown"
            require(obj.overall == expected, "INVALID_QUALITY", "overall aggregation mismatch")
    elif isinstance(obj, m.FeedbackEvent):
        _event_meta(obj.meta)
        require(all(map(_nonempty,(obj.feedback_id,obj.text,obj.template_id,obj.dedupe_key))), "INVALID_FEEDBACK", "feedback identity/text")
        require(_int(obj.ttl_ms, 1) and _int(obj.priority, 1) and obj.priority <= 100, "INVALID_FEEDBACK", "ttl/priority")
        require(len(obj.channels) > 0 and len(set(obj.channels)) == len(obj.channels) and set(obj.channels) <= {"text", "voice"}, "INVALID_FEEDBACK", "channels")
        require(bool(obj.source_event_ids) or obj.source_frame_id is not None, "INVALID_FEEDBACK", "no evidence reference")
    elif isinstance(obj, m.FeedbackAck):
        _event_meta(obj.meta)
        require(_nonempty(obj.feedback_id) and _int(obj.delivered_mono_ns), "INVALID_FEEDBACK_ACK", "id/time")
        require(obj.channel in {"text", "voice"}, "INVALID_FEEDBACK_ACK", "channel")
        require(obj.status in {"displayed", "started", "completed", "cancelled", "failed"}, "INVALID_FEEDBACK_ACK", "status")
    elif isinstance(obj, m.SourceSpec):
        require(obj.kind in {"camera", "file"}, "INVALID_SOURCE", "kind")
        if obj.kind == "camera":
            require(_int(obj.device_index) and obj.file_path is None, "INVALID_SOURCE", "camera fields")
        else:
            require(_nonempty(obj.file_path) and obj.device_index is None, "INVALID_SOURCE", "file fields")
    elif isinstance(obj, m.SessionConfig):
        _version(obj.schema_version)
        validate(obj.source); validate(obj.initial_set)
        require(obj.initial_set.session_id == obj.session_id, "CONTEXT_MISMATCH", "start set session")
        require((obj.mode == "live" and obj.source.kind == "camera") or (obj.mode == "offline" and obj.source.kind == "file"), "INVALID_SOURCE", "mode/source mismatch")
        require(_int(obj.recording_fps_num, 1) and _int(obj.recording_fps_den, 1), "INVALID_RECORDING", "fps")
        require(obj.initial_set.mode == obj.mode, "INVALID_CONTEXT", "mode")
        require(_nonempty(obj.output_relative_dir) and not obj.output_relative_dir.startswith(("/", "\\")) and ".." not in obj.output_relative_dir.replace("\\", "/").split("/"), "INVALID_PATH", "output dir")
        expected = hashlib.sha256(json.dumps(obj.config_snapshot, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")).hexdigest()
        require(obj.config_hash == expected, "CONFIG_HASH_MISMATCH", "session snapshot")
    elif isinstance(obj, m.ControlCommand):
        _version(obj.schema_version)
        require(_nonempty(obj.command_id) and _nonempty(obj.session_id), "INVALID_COMMAND", "id")
        require(obj.kind in {"start", "pause", "resume", "switch_set", "stop"}, "INVALID_COMMAND", "kind")
        require(obj.expected_context_rev is None or _int(obj.expected_context_rev), "INVALID_CONTEXT", "expected rev")
        if obj.kind == "start":
            require(obj.start_config is not None and obj.next_set is None, "CONFIG_CONFLICT", "start must carry only SessionConfig")
            validate(obj.start_config)
            require(obj.start_config.session_id == obj.session_id, "CONFIG_CONFLICT", "different start session")
        elif obj.kind == "switch_set":
            require(obj.next_set is not None and obj.start_config is None, "CONFIG_CONFLICT", "switch must carry only SetContext")
            validate(obj.next_set)
            require(obj.next_set.session_id == obj.session_id, "CONFIG_CONFLICT", "different switch session")
        else:
            require(obj.start_config is None and obj.next_set is None, "CONFIG_CONFLICT", "no payload allowed")
    elif isinstance(obj, m.PlaybackGap):
        require(_int(obj.start_ms) and _int(obj.end_ms) and obj.end_ms > obj.start_ms, "INVALID_GAP", "gap interval")
    elif isinstance(obj, m.PlaybackRange):
        require(_int(obj.requested_start_ms) and _int(obj.requested_end_ms) and obj.requested_end_ms > obj.requested_start_ms, "INVALID_RANGE", "requested interval")
        require(obj.coverage_status in {"full", "partial", "unavailable"}, "INVALID_RANGE", "coverage")
        for gap in obj.gaps:
            validate(gap)
            require(gap.start_ms >= obj.requested_start_ms and gap.end_ms <= obj.requested_end_ms, "INVALID_GAP", "outside request")
        require(all(a.end_ms <= b.start_ms for a,b in zip(obj.gaps, obj.gaps[1:])), "INVALID_GAP", "overlap/out of order")
        if obj.coverage_status == "unavailable":
            require(_nonempty(obj.reason_code) and obj.video_start_ms is None and obj.video_end_ms is None, "INVALID_RANGE", "unavailable must have reason and no PTS")
        else:
            require(_nonempty(obj.recording_id) and _nonempty(obj.video_relative_path), "INVALID_RANGE", "missing recording")
            require(_int(obj.video_start_ms) and _int(obj.video_end_ms) and obj.video_end_ms >= obj.video_start_ms, "INVALID_RANGE", "PTS interval")
            require(_int(obj.max_mapping_error_ms), "INVALID_RANGE", "mapping error")
            if obj.coverage_status == "full":
                require(not obj.gaps, "INVALID_RANGE", "full coverage cannot have gaps")
    elif isinstance(obj, m.SetSummary):
        counts=(obj.attempt_count,obj.completed_count,obj.incomplete_count,obj.aborted_count,obj.open_count,obj.pass_count,obj.fail_count,obj.unknown_count,obj.pending_quality_count)
        require(all(_int(x) for x in counts), "INVALID_SUMMARY", "negative counts")
        require(obj.attempt_count == obj.completed_count+obj.incomplete_count+obj.aborted_count+obj.open_count, "INVALID_SUMMARY", "attempt balance")
        require(obj.completed_count == obj.pass_count+obj.fail_count+obj.unknown_count+obj.pending_quality_count, "INVALID_SUMMARY", "quality balance")
        denominator=obj.pass_count+obj.fail_count
        expect_rate=obj.pass_count/denominator if denominator else None
        expect_decision=denominator/obj.completed_count if obj.completed_count else None
        require(obj.profile_pass_rate == expect_rate and obj.quality_decision_rate == expect_decision, "INVALID_SUMMARY", "rates")
    elif isinstance(obj, m.CheckDefinition):
        require(all(map(_nonempty,[obj.check_id,obj.check_version,obj.metric_definition,obj.unit,obj.pass_semantics,obj.fail_semantics])), "INVALID_CHECK_DEFINITION", "required fields")
        require(obj.exercise_id in {"squat", "pushup"} and bool(obj.required_landmarks) and bool(obj.applicable_views) and bool(obj.unknown_conditions), "INVALID_CHECK_DEFINITION", "applicability")
        require(all(_int(x) and x < 33 for x in obj.required_landmarks), "INVALID_CHECK_DEFINITION", "joint indices")
        require(all(_number(v) for v in obj.threshold_config.values()), "INVALID_CHECK_DEFINITION", "threshold numbers")
    elif isinstance(obj, m.AssessmentProfile):
        require(_nonempty(obj.profile_id) and _nonempty(obj.profile_version) and bool(obj.check_versions), "INVALID_PROFILE", "identity or checks")
    elif isinstance(obj, m.ReadResult):
        require(obj.status in {"frame", "waiting", "eof", "failed"}, "INVALID_READ", "status")
        require((obj.status == "frame") == (obj.frame is not None), "INVALID_READ", "frame iff status=frame")
        require(obj.status != "failed" or _nonempty(obj.reason_code), "INVALID_READ", "failure requires reason")
    elif isinstance(obj, m.ControlAck):
        _version(obj.schema_version)
        require(_nonempty(obj.command_id) and _nonempty(obj.session_id) and obj.result in {"applied", "rejected", "failed"}, "INVALID_ACK", "id/status")
        require(obj.result == "applied" or _nonempty(obj.reason_code), "INVALID_ACK", "failure requires reason")
    elif isinstance(obj, m.SystemEvent):
        _version(obj.schema_version)
        require(_nonempty(obj.code) and _nonempty(obj.event_id), "INVALID_SYSTEM_EVENT", "code/id")
    elif isinstance(obj, m.SessionSummary):
        _version(obj.schema_version)
        require(_int(obj.active_duration_ms) and _int(obj.paused_duration_ms), "INVALID_SUMMARY", "duration")
        for x in obj.sets: validate(x)
    elif isinstance(obj, (m.RecordingIndexRow, m.RecordingManifest, m.Boundary, m.SessionStateSnapshot, m.Metric)):
        # Structural checks can be extended without changing their field semantics.
        require(is_dataclass(obj), "INVALID_DTO", "not dataclass")
    else:
        raise ContractError("UNSUPPORTED_DTO", type(obj).__name__)


def validate_pair(pose: m.PoseFrame, result: m.MotionResult, context: m.AnalysisContext) -> None:
    validate(pose); validate(context); validate(result.state)
    require(pose.meta == result.state.meta, "FRAME_MISMATCH", "A/B raw frame identity differs")
    require(result.state.context_rev == context.context_rev, "CONTEXT_MISMATCH", "motion analysis revision differs")
    require(result.state.set_id == context.set_context.set_id and result.state.exercise_id == context.set_context.exercise_id, "CONTEXT_MISMATCH", "motion set/exercise differs")
    for event in result.rep_events:
        validate(event)
        require(event.meta.context_rev == context.context_rev and event.meta.set_id == context.set_context.set_id, "CONTEXT_MISMATCH", "rep event context")


def validate_quality_against_profile(event: m.QualityEvent, profile: m.AssessmentProfile, checks: dict[str, m.CheckDefinition], rep_status: str) -> None:
    validate(event); validate(profile)
    require(event.assessment_profile_id == profile.profile_id, "PROFILE_MISMATCH", "wrong profile")
    require(set(profile.check_versions) == set(checks), "PROFILE_MISMATCH", "check registry != profile")
    for check_id, version in profile.check_versions.items():
        item=checks[check_id]
        validate(item)
        require(item.check_version == version and item.exercise_id == profile.exercise_id, "PROFILE_MISMATCH", "check version/exercise")
    if event.stage == "final":
        require({c.check_id for c in event.checks} == set(profile.check_versions), "INVALID_QUALITY", "final checks missing or extra")
        require((rep_status == "completed") or event.overall == "not_scored", "INVALID_QUALITY", "noncompleted rep must not be scored")
        require(rep_status != "completed" or event.overall != "not_scored", "INVALID_QUALITY", "completed rep requires verdict")


def _canonical(event: object) -> str:
    return json.dumps(asdict(event), sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


class EventLedger:
    """Example in-memory logical event validator; NOT persistent transaction management.

    Real D storage must enforce UNIQUE(event_id) and transactional updates in SQLite.
    """
    def __init__(self) -> None:
        self._seen: dict[str,str] = {}
        self._started: dict[str,m.RepEvent] = {}
        self._closed: dict[str,m.RepEvent] = {}
        self._final: set[str] = set()
        self._last_rev: dict[str,int] = {}
        self._used_attempts: set[tuple[str,int]] = set()
        self._used_completions: set[tuple[str,int]] = set()

    def accept(self, event: m.RepEvent | m.QualityEvent) -> bool:
        validate(event)
        identity=event.meta.event_id
        payload=_canonical(event)
        if identity in self._seen:
            require(self._seen[identity] == payload, "EVENT_ID_CONFLICT", "same id, different payload")
            return False
        if isinstance(event, m.RepEvent):
            if event.event_type == "rep.started":
                require(event.rep_id not in self._started, "REP_CONFLICT", "started twice")
                key=(event.meta.set_id or "",event.attempt_index)
                require(key not in self._used_attempts, "REP_CONFLICT", "attempt index reused")
                self._used_attempts.add(key)
                self._started[event.rep_id]=event
            else:
                start=self._started.get(event.rep_id)
                require(start is not None, "REP_ORDER", "closed before started")
                require(event.rep_id not in self._closed, "REP_CONFLICT", "closed twice")
                require(event.meta.set_id == start.meta.set_id and event.meta.session_id == start.meta.session_id and event.meta.context_rev == start.meta.context_rev and event.exercise_id == start.exercise_id and event.attempt_index == start.attempt_index and event.start_ms == start.start_ms and event.start_frame_id == start.start_frame_id, "REP_CONFLICT", "closed does not match started")
                if event.status == "completed":
                    key=(event.meta.set_id or "",event.completed_index or 0)
                    require(key not in self._used_completions, "REP_CONFLICT", "completion index reused")
                    self._used_completions.add(key)
                self._closed[event.rep_id]=event
        else:
            if event.stage == "final":
                require(event.rep_id in self._closed, "QUALITY_ORDER", "final before rep.closed")
                closed = self._closed[event.rep_id]
                require(event.meta.session_id == closed.meta.session_id and event.meta.set_id == closed.meta.set_id and event.meta.context_rev == closed.meta.context_rev, "QUALITY_CONTEXT", "final quality does not match rep context")
                require(event.rep_id not in self._final, "QUALITY_CONFLICT", "second final")
                self._final.add(event.rep_id)
            else:
                require(event.rep_id in self._started and event.rep_id not in self._final, "QUALITY_ORDER", "provisional invalid lifecycle")
                started = self._started[event.rep_id]
                require(event.meta.session_id == started.meta.session_id and event.meta.set_id == started.meta.set_id and event.meta.context_rev == started.meta.context_rev, "QUALITY_CONTEXT", "provisional quality does not match rep context")
            last=self._last_rev.get(event.rep_id,0)
            require(event.revision > last, "QUALITY_CONFLICT", "revision not increasing")
            self._last_rev[event.rep_id]=event.revision
        self._seen[identity]=payload
        return True
