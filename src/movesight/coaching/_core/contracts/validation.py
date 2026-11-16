"""Shared V1.0.1 validation: fields, cross-field semantics, transactional events.

Call validate(dto) at module/storage/delivery ingress. Pairing also supplies the
bound context. EventLedger validates ordered streams without implementing B or
D. Invalid batches never partially mutate its state. Identity guards are never
silently evicted: end the session if a configured ledger limit is reached.
"""
import copy
import hashlib
import json
import math
import types
from dataclasses import fields, is_dataclass
from functools import lru_cache
from typing import Any, Literal, Union, get_args, get_origin, get_type_hints
from . import reference as dto
from .checks import CHECKS, PROFILES, PROFILE_VERSIONS


class ContractError(ValueError):
    def __init__(self, code: str, message: str = "", *, level: str = "semantic"):
        self.code, self.message, self.level = code, message, level
        super().__init__(f"{code}: {message}" if message else code)


def require(condition, code, message="", *, level="semantic"):
    if not condition:
        raise ContractError(code, message, level=level)


def integer(value, name, minimum=0):
    require(type(value) is int and value >= minimum, "INVALID_NUMBER", name, level="field")


def _probability(value, name):
    require(type(value) in (int, float) and math.isfinite(value) and 0 <= value <= 1,
            "INVALID_PROBABILITY", name, level="field")


@lru_cache(maxsize=64)
def _hints(cls):
    return get_type_hints(cls)


def _typed(value, expected, path):
    if expected is Any:  # borrowed RGB buffer; its owner validates dtype/shape
        return
    origin, args = get_origin(expected), get_args(expected)
    if origin in (Union, types.UnionType):
        for option in args:
            try:
                _typed(value, option, path)
                return
            except ContractError:
                pass
        raise ContractError("INVALID_TYPE", path, level="field")
    if origin is Literal:
        require(any(type(value) is type(x) and value == x for x in args),
                "INVALID_ENUM", path, level="field")
    elif origin is tuple:
        require(type(value) is tuple, "MUTABLE_OR_INVALID_SEQUENCE", path, level="field")
        for i, item in enumerate(value):
            _typed(item, args[0], f"{path}[{i}]")
    elif is_dataclass(expected):
        require(type(value) is expected, "INVALID_TYPE", path, level="field")
        for item in fields(expected):
            _typed(getattr(value, item.name), _hints(expected)[item.name], path+"."+item.name)
        _semantic(value)
    elif expected is float:
        require(type(value) in (float, int) and math.isfinite(value),
                "INVALID_NUMBER", path, level="field")
    else:
        require(type(value) is expected, "INVALID_TYPE", path, level="field")


def _canonical_snapshot(text):
    def pairs(items):
        result = {}
        for key, value in items:
            require(key not in result, "DUPLICATE_JSON_KEY", key)
            result[key] = value
        return result
    def invalid(value):
        raise ContractError("NONFINITE_JSON_NUMBER", value, level="field")
    try:
        parsed = json.loads(text, object_pairs_hook=pairs, parse_constant=invalid)
        require(type(parsed) is dict, "INVALID_SETTINGS_SNAPSHOT")
        return json.dumps(parsed, sort_keys=True, ensure_ascii=False, allow_nan=False,
                          separators=(",", ":")).encode("utf-8")
    except (json.JSONDecodeError, TypeError) as exc:
        raise ContractError("INVALID_SETTINGS_SNAPSHOT", str(exc), level="field") from exc


def snapshot_hash(text):
    return hashlib.sha256(_canonical_snapshot(text)).hexdigest()


def _semantic(value):
    for item in fields(value):
        field, current = item.name, getattr(value, item.name)
        if current is None:
            continue
        if (field.endswith("_id") and isinstance(current, str)) or field in ("config_hash", "check_version", "template_id"):
            require(isinstance(current, str) and bool(current.strip()), "MISSING_ID", field)
        if field.endswith("_ms") or field.endswith("_ns") or field in (
            "context_rev", "frame_id", "video_frame_index", "source_frame_id",
            "start_frame_id", "end_frame_id", "first_video_frame_index", "last_video_frame_index",
        ):
            integer(current, field)
    if isinstance(value, dto.FrameMeta):
        require(value.schema_version == "1.0.1", "UNSUPPORTED_SCHEMA")
        integer(value.width, "width", 1); integer(value.height, "height", 1)
    elif isinstance(value, dto.SetContext):
        require(value.assessment_profile_id in PROFILES, "UNSUPPORTED_PROFILE")
        exercise, checks = PROFILES[value.assessment_profile_id]
        require(value.exercise_id == exercise, "PROFILE_EXERCISE_MISMATCH")
        require(value.required_check_ids == checks, "PROFILE_CHECKS_MISMATCH")
    elif isinstance(value, dto.AnalysisTask):
        require(value.frame.meta.session_id == value.analysis.session_id, "CONTEXT_MISMATCH")
    elif isinstance(value, dto.Landmark):
        _probability(value.visibility, "visibility")
        if value.presence is not None:
            _probability(value.presence, "presence")
        # Finite out-of-image coordinates are valid model outputs. Each rule
        # rejects the affected joints; do not erase other observable checks.
    elif isinstance(value, (dto.PoseFrame, dto.MotionFrame)):
        context = value.analysis.set_context
        require(value.meta.session_id == context.session_id, "CONTEXT_MISMATCH")
        if isinstance(value, dto.PoseFrame):
            require(len(value.landmarks) == 33, "INVALID_LANDMARKS")
            if value.tracking_status == "no_person":
                require(all(p is None for p in value.landmarks), "INVALID_NO_PERSON")
            else:
                require(any(p is not None for p in value.landmarks), "EMPTY_TRACKED_POSE")
            if value.view_confidence is not None:
                _probability(value.view_confidence, "view_confidence")
        else:
            require((value.set_id, value.exercise_id) == (context.set_id, context.exercise_id),
                    "CONTEXT_MISMATCH")
            integer(value.completed_reps, "completed_reps")
            if value.phase_started_ms is not None:
                require(value.phase_started_ms <= value.meta.t_ms, "FUTURE_PHASE")
            if value.candidate_confidence is not None:
                _probability(value.candidate_confidence, "candidate_confidence")
    elif isinstance(value, dto.EventMeta):
        require(value.schema_version == "1.0.1", "UNSUPPORTED_SCHEMA")
    elif isinstance(value, dto.RepEvent):
        require(value.meta.producer == "motion" and value.meta.set_id is not None, "INVALID_REP_SOURCE")
        integer(value.attempt_index, "attempt_index", 1)
        require(value.start_ms <= value.meta.source_t_ms, "INVALID_REP_TIME")
        if value.event_type == "rep.started":
            require(value.status == "started" and value.end_ms is None and value.end_frame_id is None
                    and value.completed_index is None and value.reason_code is None, "INVALID_REP_START")
        else:
            require(value.status != "started" and value.end_ms is not None and value.end_frame_id is not None,
                    "INVALID_REP_CLOSE")
            require(value.start_ms <= value.end_ms <= value.meta.source_t_ms and
                    value.start_frame_id <= value.end_frame_id, "INVALID_REP_INTERVAL")
            if value.status == "completed":
                integer(value.completed_index, "completed_index", 1)
                require(value.end_ms > value.start_ms, "ZERO_LENGTH_COMPLETION")
            else:
                require(value.completed_index is None and bool(value.reason_code), "MISSING_TERMINATION_REASON")
    elif isinstance(value, dto.Metric):
        require(bool(value.code) and bool(value.unit), "INVALID_METRIC")
        require(len(set(value.landmark_ids)) == len(value.landmark_ids), "DUPLICATE_LANDMARK")
        for index in value.landmark_ids:
            require(0 <= index < 33, "INVALID_LANDMARK_ID")
    elif isinstance(value, dto.CheckResult):
        require(value.check_id in CHECKS, "UNKNOWN_CHECK")
        require(value.check_version == CHECKS[value.check_id].check_version, "CHECK_VERSION_MISMATCH")
        require(value.start_ms <= value.end_ms, "INVALID_CHECK_INTERVAL")
        if value.confidence is not None:
            _probability(value.confidence, "confidence")
        require(value.verdict == "pass" or bool(value.reason_code), "MISSING_REASON")
        require((value.verdict == "fail") == (value.severity is not None), "INVALID_SEVERITY")
    elif isinstance(value, dto.QualityEvent):
        require(value.meta.producer == "coaching", "INVALID_QUALITY_SOURCE")
        integer(value.revision, "revision", 1)
        require(value.assessment_profile_id in PROFILES, "UNSUPPORTED_PROFILE")
        require(value.assessment_profile_version == PROFILE_VERSIONS[value.assessment_profile_id],
                "PROFILE_VERSION_MISMATCH")
        require(bool(value.config_hash) and bool(value.coaching_config_hash), "MISSING_CONFIG_PROVENANCE")
        actual = tuple(c.check_id for c in value.checks)
        expected = PROFILES[value.assessment_profile_id][1]
        require(len(set(actual)) == len(actual) and set(actual) <= set(expected), "INVALID_CHECK_SET")
        if value.stage == "final":
            require(set(actual) == set(expected), "MISSING_REQUIRED_CHECK")
            expected_overall = "fail" if any(c.verdict == "fail" for c in value.checks) else (
                "pass" if value.checks and all(c.verdict == "pass" for c in value.checks) else "unknown")
            require(value.overall in (expected_overall, "not_scored"), "INVALID_OVERALL")
        else:
            require(value.overall == "unknown", "INVALID_PROVISIONAL_OVERALL")
    elif isinstance(value, dto.FeedbackEvent):
        require(value.meta.producer == "coaching", "INVALID_FEEDBACK_SOURCE")
        integer(value.priority, "priority", 1); require(value.priority <= 100, "INVALID_PRIORITY")
        integer(value.ttl_ms, "ttl_ms", 1)
        require(bool(value.text.strip()) and bool(value.dedupe_key) and bool(value.source_event_ids), "INVALID_FEEDBACK")
        require(bool(value.channels) and len(set(value.channels)) == len(value.channels), "INVALID_CHANNELS")
    elif isinstance(value, dto.FeedbackAck):
        require(value.meta.producer == "application", "INVALID_ACK_SOURCE")
        require(value.delivered_mono_ns <= value.meta.emitted_mono_ns, "FUTURE_DELIVERY")
        require(value.status not in ("failed", "cancelled") or bool(value.reason_code), "MISSING_REASON")
        require(value.status != "displayed" or value.channel == "text", "INVALID_ACK_STATUS")
        require(value.status not in ("started", "completed") or value.channel == "voice", "INVALID_ACK_STATUS")
    elif isinstance(value, dto.SourceConfig):
        if value.kind == "camera":
            integer(value.device_id, "device_id"); require(value.path is None, "FORBIDDEN_PAYLOAD")
        else:
            require(bool(value.path) and value.device_id is None, "INVALID_SOURCE_CONFIG")
    elif isinstance(value, dto.SourceInfo):
        integer(value.width, "width", 1); integer(value.height, "height", 1)
        require(value.nominal_fps is None or value.nominal_fps > 0, "INVALID_FPS")
    elif isinstance(value, dto.FrameReadResult):
        require((value.status == "frame") == (value.frame is not None), "INVALID_READ_RESULT")
        require((value.status == "error") == (value.error is not None), "INVALID_READ_RESULT")
    elif isinstance(value, dto.RecordingConfig):
        require((value.recording_id is not None and bool(value.output_path)) if value.enabled else
                (value.recording_id is None and value.output_path is None), "INVALID_RECORDING_CONFIG")
    elif isinstance(value, dto.SessionConfig):
        require(value.session_id == value.initial_context.session_id, "CONTEXT_MISMATCH")
        require(value.config_hash == value.initial_context.config_hash == snapshot_hash(value.settings_snapshot_json),
                "CONFIG_HASH_MISMATCH")
    elif isinstance(value, dto.ControlCommand):
        require((value.kind == "start") == (value.config is not None), "INVALID_START_PAYLOAD")
        require((value.kind == "switch_set") == (value.next_context is not None), "INVALID_SWITCH_PAYLOAD")
        if value.config:
            require(value.session_id == value.config.session_id, "CONTEXT_MISMATCH")
        if value.next_context:
            require(value.session_id == value.next_context.session_id, "CONTEXT_MISMATCH")
    elif isinstance(value, dto.ControlAck):
        require((value.status in ("failed", "rejected")) == (value.error is not None), "INVALID_CONTROL_ACK")
        if value.active_context:
            require(value.active_context.session_id == value.session_id, "CONTEXT_MISMATCH")
    elif isinstance(value, dto.RecordingWriteResult):
        require((value.status == "written") == (value.row is not None), "INVALID_WRITE_RESULT")
        require((value.status == "error") == (value.error is not None), "INVALID_WRITE_RESULT")
    elif isinstance(value, dto.RecordingResult):
        require((value.status == "failed") == (value.error is not None), "INVALID_RECORDING_RESULT")
        require(all(row.recording_id == value.recording_id for row in value.index), "RECORDING_ID_MISMATCH")
    elif isinstance(value, dto.MediaGap):
        require(value.start_ms < value.end_ms, "INVALID_GAP")
    elif isinstance(value, dto.PlaybackSegment):
        require(value.source_start_ms < value.source_end_ms and value.video_start_ms < value.video_end_ms
                and value.first_video_frame_index <= value.last_video_frame_index, "INVALID_PLAYBACK_SEGMENT")
    elif isinstance(value, dto.PlaybackRange):
        require(value.requested_start_ms < value.requested_end_ms, "INVALID_PLAYBACK_RANGE")
        expected = "unavailable" if not value.segments else "partial" if value.gaps else "complete"
        require(value.status == expected, "INVALID_PLAYBACK_STATUS")
        require(value.max_mapping_error_ms == max((s.max_mapping_error_ms for s in value.segments), default=None),
                "INVALID_MAPPING_ERROR")
        intervals = sorted([(s.source_start_ms,s.source_end_ms) for s in value.segments] +
                           [(g.start_ms,g.end_ms) for g in value.gaps])
        cursor = value.requested_start_ms
        for start,end in intervals:
            require(start == cursor and end <= value.requested_end_ms, "PLAYBACK_COVERAGE_MISMATCH")
            cursor = end
        require(cursor == value.requested_end_ms, "PLAYBACK_COVERAGE_MISMATCH")
    elif isinstance(value, dto.SessionSummary):
        for name in ("attempted","completed","incomplete","aborted","open_attempts","passed",
                     "failed","unknown","pending_quality","active_duration_ms"):
            integer(getattr(value,name),name)
        require(value.attempted == value.completed+value.incomplete+value.aborted+value.open_attempts,
                "ATTEMPT_TOTAL_MISMATCH")
        require(value.completed == value.passed+value.failed+value.unknown+value.pending_quality,
                "QUALITY_TOTAL_MISMATCH")
        require(value.state != "stopped" or value.open_attempts == value.pending_quality == 0,
                "UNFINISHED_NORMAL_STOP")


def validate(value, *, context=None):
    require(is_dataclass(value) and value.__class__.__module__ == dto.__name__, "UNSUPPORTED_DTO", level="field")
    _typed(value, type(value), type(value).__name__)
    if context is not None:
        validate(context)
        if isinstance(value, (dto.PoseFrame, dto.MotionFrame)):
            require(value.analysis.set_context == context, "CONTEXT_MISMATCH")
        elif hasattr(value,"meta") and isinstance(value.meta,dto.EventMeta):
            require((value.meta.session_id,value.meta.set_id,value.meta.context_rev) ==
                    (context.session_id,context.set_id,context.context_rev), "EVENT_CONTEXT_MISMATCH")
            if isinstance(value,dto.QualityEvent):
                require(value.assessment_profile_id==context.assessment_profile_id and
                        value.config_hash==context.config_hash,"QUALITY_CONFIG_MISMATCH")
    return value


class EventLedger:
    """Observe accepted events in order; batch commits are atomic."""
    def __init__(self, max_events=100000):
        self.max_events = max_events
        self.seen, self.starts, self.closes, self.active = {}, {}, {}, {}
        self.attempts, self.completions, self.qualities, self.requests, self.acks = {}, {}, {}, {}, {}
        self.contexts, self.commands, self.control_acks, self.states = {}, {}, {}, {}
        self.used_sets=set()
        self.ack_starts={}

    def bind_context(self, context):
        validate(context)
        previous = self.contexts.get(context.session_id)
        if previous == context:
            return
        if previous is not None:
            self._need(context.context_rev > previous.context_rev, "CONTEXT_NOT_ADVANCED")
            self._need(not any(k[0] == context.session_id for k in self.active), "UNFLUSHED_REPS")
            if context.set_id==previous.set_id:
                from dataclasses import replace
                self._need(context==replace(previous,context_rev=context.context_rev),"SET_CONFIG_CHANGED")
            else:
                self._need((context.session_id,context.set_id) not in self.used_sets,"SET_ID_REUSED")
        self.contexts[context.session_id] = context
        self.used_sets.add((context.session_id,context.set_id))

    @staticmethod
    def _need(condition, code):
        require(condition, code, level="lifecycle")

    def accept_batch(self, values):
        trial = copy.deepcopy(self)
        accepted = tuple(trial._accept(value) for value in values)
        self.__dict__.update(trial.__dict__)
        return accepted

    def accept(self, value):
        return self.accept_batch((value,))[0]

    def _accept(self, value):
        validate(value)
        if isinstance(value, dto.ControlCommand):
            old = self.commands.get(value.command_id)
            if old:
                self._need(old == value, "COMMAND_ID_CONFLICT"); return False
            state = self.states.get(value.session_id,"idle")
            allowed = {"start":("idle",),"pause":("running",),"resume":("paused",),
                       "switch_set":("running","paused"),"stop":("running","paused")}
            self._need(state in allowed[value.kind], "INVALID_CONTROL_TRANSITION")
            if value.kind=="switch_set":
                current=self.contexts.get(value.session_id)
                self._need(current is not None and value.next_context.context_rev>current.context_rev
                           and value.next_context.set_id!=current.set_id,"INVALID_SWITCH_CONTEXT")
            self.commands[value.command_id] = value
            return True
        if isinstance(value,dto.ControlAck):
            command = self.commands.get(value.command_id)
            self._need(command is not None and command.session_id == value.session_id, "ORPHAN_CONTROL_ACK")
            previous = self.control_acks.get(value.command_id)
            if previous == value:
                return False
            self._need(previous is None or previous.status == "accepted", "CONTROL_ALREADY_TERMINAL")
            if value.status == "applied":
                current_state=self.states.get(value.session_id,"idle")
                allowed={"start":("idle",),"pause":("running",),"resume":("paused",),
                         "switch_set":("running","paused"),"stop":("running","paused")}
                self._need(current_state in allowed[command.kind],"INVALID_CONTROL_TRANSITION")
                expected={"start":"running","pause":"paused","resume":"running","stop":"stopped",
                          "switch_set":current_state}[command.kind]
                self._need(value.state==expected,"CONTROL_STATE_MISMATCH")
                if command.kind=="start":
                    self._need(value.active_context==command.config.initial_context and value.effective_boundary is None,
                               "START_CONFIG_MISMATCH")
                elif command.kind in ("pause","switch_set","stop"):
                    old=self.contexts.get(value.session_id); boundary=value.effective_boundary
                    self._need(old is not None and boundary is not None and boundary.reason==command.kind
                               and boundary.context_rev==old.context_rev and boundary.set_id==old.set_id,
                               "CONTROL_BOUNDARY_MISMATCH")
                if command.kind=="switch_set":
                    self._need(value.active_context==command.next_context,"SWITCH_CONFIG_MISMATCH")
                if command.kind=="resume":
                    old=self.contexts.get(value.session_id)
                    self._need(old is not None and value.active_context is not None and
                               value.active_context.context_rev>old.context_rev,"CONTEXT_NOT_ADVANCED")
                if command.kind=="stop":
                    self._need(not any(key[0]==value.session_id for key in self.active),"UNFLUSHED_REPS")
                    self._need(all(key in self.qualities and self.qualities[key].stage=="final"
                                   for key,event in self.closes.items() if key[0]==value.session_id),"PENDING_QUALITY")
                if value.active_context:
                    self.bind_context(value.active_context)
                self.states[value.session_id] = value.state
            elif value.status == "failed":
                self._need(value.state=="interrupted","CONTROL_STATE_MISMATCH")
                self.states[value.session_id] = "interrupted"
            else:
                self._need(value.state==self.states.get(value.session_id,"idle"),"CONTROL_STATE_MISMATCH")
            self.control_acks[value.command_id] = value
            return True
        self._need(isinstance(value,(dto.RepEvent,dto.QualityEvent,dto.FeedbackEvent,dto.FeedbackAck,dto.SystemEvent)),
                   "UNSUPPORTED_LIFECYCLE_OBJECT")
        meta = value.meta
        old = self.seen.get(meta.event_id)
        if old is not None:
            self._need(old == value, "EVENT_ID_CONFLICT"); return False
        self._need(len(self.seen) < self.max_events, "EVENT_LEDGER_LIMIT")
        if not isinstance(value,(dto.FeedbackAck,dto.SystemEvent)):
            self._need(self.states.get(meta.session_id) not in ("paused","stopped","interrupted"),
                       "ANALYSIS_WHILE_STOPPED")
        scope = (meta.session_id,meta.set_id)
        ctx = self.contexts.get(meta.session_id)
        if ctx is not None and not isinstance(value,(dto.FeedbackAck,dto.SystemEvent)):
            validate(value, context=ctx)
        if isinstance(value,dto.RepEvent):
            key=(meta.session_id,value.rep_id)
            if value.event_type == "rep.started":
                self._need(key not in self.starts, "REP_ID_REUSED")
                self._need(scope not in self.active, "OVERLAPPING_REPS")
                self._need(value.attempt_index == self.attempts.get(scope,0)+1, "ATTEMPT_INDEX_MISMATCH")
                self.starts[key]=value; self.active[scope]=key; self.attempts[scope]=value.attempt_index
            else:
                self._need(key in self.starts, "ORPHAN_REP_CLOSE")
                self._need(key not in self.closes and self.active.get(scope)==key, "REP_ALREADY_CLOSED")
                start=self.starts[key]
                self._need((start.meta.set_id,start.meta.context_rev,start.start_ms,start.start_frame_id,
                            start.attempt_index,start.exercise_id)==
                           (meta.set_id,meta.context_rev,value.start_ms,value.start_frame_id,
                            value.attempt_index,value.exercise_id), "REP_IDENTITY_CHANGED")
                if value.status == "completed":
                    self._need(value.completed_index==self.completions.get(scope,0)+1,"COMPLETED_INDEX_MISMATCH")
                    self.completions[scope]=value.completed_index
                self.closes[key]=value; del self.active[scope]
        elif isinstance(value,dto.QualityEvent):
            key=(meta.session_id,value.rep_id)
            self._need(key in self.starts, "ORPHAN_QUALITY")
            start=self.starts[key]
            self._need((meta.set_id,meta.context_rev)==(start.meta.set_id,start.meta.context_rev)
                       and PROFILES[value.assessment_profile_id][0]==start.exercise_id,"QUALITY_REP_MISMATCH")
            previous=self.qualities.get(key)
            self._need(previous is None or (previous.stage!="final" and value.revision>previous.revision),
                       "QUALITY_REVISION_CONFLICT")
            if value.stage=="final":
                self._need(key in self.closes,"QUALITY_BEFORE_CLOSE")
                self._need((value.overall=="not_scored")== (self.closes[key].status!="completed"),
                           "QUALITY_STATUS_MISMATCH")
                self._need(all(start.start_ms<=check.start_ms<=check.end_ms<=self.closes[key].end_ms
                               for check in value.checks),"QUALITY_INTERVAL_OUTSIDE_REP")
            self.qualities[key]=value
        elif isinstance(value,dto.FeedbackEvent):
            self._need(value.feedback_id not in self.requests,"FEEDBACK_ID_REUSED")
            for source_id in value.source_event_ids:
                source=self.seen.get(source_id)
                self._need(isinstance(source,dto.QualityEvent),"ORPHAN_FEEDBACK")
                self._need((source.meta.session_id,source.meta.set_id,source.meta.context_rev,source.rep_id)==
                           (meta.session_id,meta.set_id,meta.context_rev,value.rep_id),"FEEDBACK_SOURCE_MISMATCH")
                self._need(any(c.verdict=="fail" for c in source.checks),"FEEDBACK_WITHOUT_FAILURE")
            self._need(ctx is None or ctx.mode!="offline" or "voice" not in value.channels,"OFFLINE_VOICE")
            self.requests[value.feedback_id]=value
        elif isinstance(value,dto.FeedbackAck):
            request=self.requests.get(value.feedback_id)
            self._need(request is not None,"ORPHAN_FEEDBACK_ACK")
            self._need(value.channel in request.channels,"ACK_CHANNEL_MISMATCH")
            self._need((meta.session_id,meta.set_id,meta.context_rev)==
                       (request.meta.session_id,request.meta.set_id,request.meta.context_rev),"ACK_CONTEXT_MISMATCH")
            self._need(value.delivered_mono_ns>=request.meta.emitted_mono_ns,"ACK_BEFORE_REQUEST")
            key=(value.feedback_id,value.channel); previous=self.acks.get(key)
            repeated_start=value.status=="started" and self.ack_starts.get(key)==value.delivered_mono_ns
            if repeated_start:
                pass  # Historical retransmission cannot reopen a completed channel.
            elif previous and previous.status==value.status:
                self._need(previous.delivered_mono_ns==value.delivered_mono_ns,"ACK_PAYLOAD_CONFLICT")
            else:
                self._need(previous is None or previous.status=="started","ACK_ALREADY_TERMINAL")
                self._need(value.status!="completed" or previous is not None and previous.status=="started",
                           "COMPLETION_WITHOUT_START")
                if value.status in ("started","displayed"):
                    self._need(value.delivered_mono_ns<request.meta.emitted_mono_ns+request.ttl_ms*1000000,
                               "EXPIRED_DELIVERY")
                self.acks[key]=value
                if value.status=="started": self.ack_starts[key]=value.delivered_mono_ns
        self.seen[meta.event_id]=value
        return True
