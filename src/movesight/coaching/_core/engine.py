"""C's bounded, sequential engine. B remains the sole owner of rep lifecycle.

Call from one analysis worker. This implementation intentionally uses no Qt,
threads, database, camera or audio APIs. Runtime exceptions belong to D's
interruption/cleanup path; normal insufficient evidence yields unknown.
"""
from dataclasses import dataclass, field
from movesight.coaching._core.contracts.reference import (
    Boundary, CheckResult, CoachingResult, EventMeta, FeedbackAck, MotionFrame,
    MotionResult, PoseFrame, QualityEvent, RepEvent, SetContext,
)
from .config import CoachingConfig
from .feedback import FeedbackPolicy
from .runtime import Clock, IdFactory, RealClock, UUIDIds
from .rules import evaluate_checks
from .validation import context_valid, integer, pair_valid, require
from movesight.coaching._core.contracts.validation import validate


@dataclass
class _Buffer:
    start: RepEvent
    samples: list[tuple[PoseFrame, MotionFrame]] = field(default_factory=list)
    overflow: bool = False
    revision: int = 0
    last_provisional_ms: int = -1
    last_signature: tuple | None = None


class RuleBasedCoachingEngine:
    """Implements the frozen CoachingEngine Protocol with safe defaults."""
    def __init__(self, config: CoachingConfig | None = None,
                 clock: Clock | None = None, ids: IdFactory | None = None,
                 *, expected_config_hash: str | None = None) -> None:
        self.config = config or CoachingConfig()
        self.clock, self.ids = clock or RealClock(), ids or UUIDIds()
        self.expected_config_hash = expected_config_hash
        self.feedback = FeedbackPolicy(self.config.feedback, self.clock, self.ids)
        self._context: SetContext | None = None
        self._accepting = False
        self._buffers: dict[str, _Buffer] = {}
        self._starts: dict[str, RepEvent] = {}
        self._closes: dict[str, RepEvent] = {}
        self._seen: dict[str, RepEvent] = {}
        self._sets: dict[str, SetContext] = {}
        self._active_id: str | None = None
        self._last_frame: tuple[PoseFrame, MotionResult, SetContext] | None = None
        self._last_result = CoachingResult((), ())
        self._last_flush: tuple | None = None
        self._last_flush_result = CoachingResult((), ())
        self._last_global_frame: tuple[int, int] | None = None
        self._resume_after_ms = -1
        self._resume_after_frame = -1
        self._last_attempt: dict[str, int] = {}
        self._completed: dict[str, int] = {}

    def reset(self, context: SetContext) -> None:
        context_valid(context)
        if self.expected_config_hash is not None:
            require(context.config_hash == self.expected_config_hash, "CONFIG_HASH_MISMATCH")
        if self._context == context and self._accepting:
            return  # idempotent initialization, never erase active evidence
        require(not self._buffers, "UNFLUSHED_REPS", "B must close active attempts before reset")
        old = self._context
        if old and old.session_id == context.session_id:
            require(context.context_rev > old.context_rev, "CONTEXT_NOT_ADVANCED")
            if context.set_id == old.set_id:
                require((context.exercise_id, context.assessment_profile_id,
                         context.required_check_ids, context.config_hash, context.mode,
                         context.selection_mode) ==
                        (old.exercise_id, old.assessment_profile_id, old.required_check_ids,
                         old.config_hash, old.mode, old.selection_mode), "SET_CONFIG_CHANGED")
            else:
                require(context.set_id not in self._sets, "SET_ID_REUSED")
        elif old:
            self._starts.clear(); self._closes.clear(); self._seen.clear(); self._sets.clear()
            self._last_attempt.clear(); self._completed.clear()
            self._last_global_frame = None
            self._resume_after_ms = self._resume_after_frame = -1
        self._context, self._accepting = context, True
        self._sets[context.set_id] = context
        self._last_frame, self._last_flush = None, None
        self.feedback.reset(context)

    def _check_context(self, context: SetContext) -> None:
        require(self._context is not None, "NOT_INITIALIZED", "Call reset(context) first")
        require(context == self._context, "CONTEXT_MISMATCH")

    def _preflight(self, events: tuple[RepEvent, ...], context: SetContext,
                   at_ms: int, frame_id: int | None, *, flushing: bool = False
                   ) -> tuple[RepEvent, ...]:
        """Validate the entire batch using temporary metadata before any mutation."""
        novel, local_seen, opened, closed = [], {}, {}, {}
        active = self._active_id
        next_attempt = self._last_attempt.get(context.set_id, 0)
        next_completed = self._completed.get(context.set_id, 0)
        for event in events:
            require(isinstance(event, RepEvent), "INVALID_REP_EVENT")
            meta = event.meta
            require(meta.schema_version == "1.0.1", "UNSUPPORTED_SCHEMA")
            require((meta.session_id, meta.set_id, meta.context_rev, meta.producer) ==
                    (context.session_id, context.set_id, context.context_rev, "motion"),
                    "EVENT_CONTEXT_MISMATCH")
            require(bool(meta.event_id) and bool(event.rep_id), "MISSING_ID")
            require(event.exercise_id == context.exercise_id, "EXERCISE_MISMATCH")
            integer(meta.source_t_ms, "source_t_ms")
            integer(meta.emitted_mono_ns, "emitted_mono_ns")
            require(meta.source_t_ms <= at_ms, "FUTURE_EVENT")
            require(meta.emitted_mono_ns <= self.clock.now_ns(), "FUTURE_EVENT",
                    "Motion emission is ahead of the shared monotonic clock")
            if meta.event_id in self._seen or meta.event_id in local_seen:
                previous = self._seen.get(meta.event_id, local_seen.get(meta.event_id))
                require(previous == event, "EVENT_ID_CONFLICT")
                continue
            require(event.event_type in ("rep.started", "rep.closed"), "INVALID_REP_EVENT_TYPE")
            integer(event.start_ms, "start_ms")
            integer(event.start_frame_id, "start_frame_id")
            integer(event.attempt_index, "attempt_index", 1)
            require(frame_id is not None and event.start_frame_id <= frame_id,
                    "INVALID_REP_FRAME")
            if event.event_type == "rep.started":
                require(not flushing, "START_DURING_FLUSH")
                require(event.status == "started" and event.end_ms is None
                        and event.end_frame_id is None and event.completed_index is None,
                        "INVALID_REP_START")
                require(event.start_ms <= meta.source_t_ms, "INVALID_REP_TIME")
                require(event.rep_id not in self._starts and event.rep_id not in opened,
                        "REP_ID_REUSED")
                require(active is None, "OVERLAPPING_REPS")
                require(event.attempt_index == next_attempt + 1, "ATTEMPT_INDEX_MISMATCH")
                opened[event.rep_id] = event
                active = event.rep_id
                next_attempt = event.attempt_index
            else:
                start = opened.get(event.rep_id, self._starts.get(event.rep_id))
                require(start is not None, "ORPHAN_REP_CLOSE")
                require(event.rep_id not in self._closes and event.rep_id not in closed,
                        "REP_ALREADY_CLOSED")
                require(active == event.rep_id, "ACTIVE_REP_MISMATCH")
                require(event.status in ("completed", "incomplete", "aborted"), "INVALID_REP_STATUS")
                for name in ("start_ms", "start_frame_id", "attempt_index", "exercise_id"):
                    require(getattr(start, name) == getattr(event, name), "REP_IDENTITY_CHANGED", name)
                integer(event.end_ms, "end_ms")
                integer(event.end_frame_id, "end_frame_id")
                require(event.start_ms <= event.end_ms <= meta.source_t_ms <= at_ms,
                        "INVALID_REP_TIME")
                require(event.start_frame_id <= event.end_frame_id <= frame_id,
                        "INVALID_REP_FRAME")
                if event.status == "completed":
                    require(event.end_ms > event.start_ms, "ZERO_LENGTH_COMPLETION")
                    integer(event.completed_index, "completed_index", 1)
                    require(event.completed_index == next_completed + 1,
                            "COMPLETED_INDEX_MISMATCH")
                    next_completed += 1
                else:
                    require(event.completed_index is None and bool(event.reason_code),
                            "MISSING_TERMINATION_REASON")
                closed[event.rep_id] = event
                active = None
            validate(event, context=context)
            novel.append(event)
            local_seen[meta.event_id] = event
        require(len(self._seen) + len(novel) <= self.config.engine.max_seen_events,
                "EVENT_LEDGER_LIMIT", "End this session; do not evict identity guards silently")
        return tuple(novel)

    def _commit_starts(self, events: tuple[RepEvent, ...]) -> None:
        for event in events:
            if event.event_type == "rep.started":
                self._starts[event.rep_id] = event
                self._buffers[event.rep_id] = _Buffer(event)
                self._last_attempt[event.meta.set_id] = event.attempt_index

    def _meta(self, context: SetContext, source_ms: int) -> EventMeta:
        return EventMeta("1.0.1", self.ids.new("event"), context.session_id,
                         context.set_id, context.context_rev, source_ms,
                         self.clock.now_ns(), "coaching")

    def _checks(self, buffer: _Buffer, rep: RepEvent, context: SetContext,
                *, final: bool, at_ms: int | None = None) -> tuple[CheckResult, ...]:
        if buffer.overflow:
            observed_ms = (at_ms if at_ms is not None else
                           buffer.samples[-1][0].meta.t_ms if buffer.samples else rep.start_ms)
            end = rep.end_ms if rep.end_ms is not None else observed_ms + 1
            return tuple(CheckResult(k, "unknown", "EVIDENCE_BUFFER_LIMIT", rep.start_ms,
                                     max(rep.start_ms, end), None, None, ())
                         for k in context.required_check_ids)
        return evaluate_checks(tuple(buffer.samples), rep, context, self.config.rules, final=final)

    @staticmethod
    def _overall(checks: tuple[CheckResult, ...]) -> str:
        if any(c.verdict == "fail" for c in checks):
            return "fail"
        return "pass" if checks and all(c.verdict == "pass" for c in checks) else "unknown"

    def _finalize(self, event: RepEvent, context: SetContext) -> QualityEvent:
        buffer = self._buffers[event.rep_id]
        checks = self._checks(buffer, event, context, final=True)
        overall = self._overall(checks) if event.status == "completed" else "not_scored"
        buffer.revision += 1
        quality = QualityEvent(self._meta(context, event.meta.source_t_ms), event.rep_id,
                               context.assessment_profile_id, "final", buffer.revision,
                               overall, checks, config_hash=context.config_hash,
                               coaching_config_hash=self.config.digest())
        validate(quality, context=context)
        self._closes[event.rep_id] = event
        if event.status == "completed":
            self._completed[context.set_id] = event.completed_index
        del self._buffers[event.rep_id]
        return quality

    def process(self, pose: PoseFrame, motion: MotionResult,
                context: SetContext) -> CoachingResult:
        self._check_context(context)
        require(self._accepting, "CONTEXT_STOPPED", "reset a new revision before resuming")
        pair_valid(pose, motion, context)
        require(pose.meta.captured_mono_ns <= self.clock.now_ns(), "FUTURE_CAPTURE",
                "Capture is ahead of the shared monotonic clock")
        incoming = (pose, motion, context)
        if self._last_frame and pose.meta.frame_id == self._last_frame[0].meta.frame_id:
            require(incoming == self._last_frame, "FRAME_PAYLOAD_CONFLICT")
            return self._last_result
        if self._last_global_frame:
            frame_id, t_ms = self._last_global_frame
            require(pose.meta.frame_id > frame_id and pose.meta.t_ms > t_ms,
                    "NON_MONOTONIC_FRAME")
        require(pose.meta.t_ms > self._resume_after_ms and
                pose.meta.frame_id > self._resume_after_frame, "FRAME_BEFORE_CONTROL_BOUNDARY")
        novel = self._preflight(motion.rep_events, context, pose.meta.t_ms, pose.meta.frame_id)
        # Derive expected end-of-frame active identity/count WITHOUT mutating B.
        active = self._active_id
        completed = self._completed.get(context.set_id, 0)
        for event in novel:
            active = event.rep_id if event.event_type == "rep.started" else None
            if event.status == "completed":
                require(motion.state.can_count, "COMPLETED_WHILE_COUNTING_BLOCKED")
                completed = event.completed_index
        require(motion.state.active_rep_id == active, "ACTIVE_REP_MISMATCH")
        require(motion.state.completed_reps == completed, "COUNT_SNAPSHOT_MISMATCH")
        self._commit_starts(novel)
        closing = {e.rep_id: e for e in novel if e.event_type == "rep.closed"}
        for rid, buffer in self._buffers.items():
            end = closing[rid].end_ms if rid in closing else None
            if pose.meta.t_ms >= buffer.start.start_ms and (end is None or pose.meta.t_ms < end):
                if (len(buffer.samples) >= self.config.engine.max_samples_per_rep or
                        pose.meta.t_ms - buffer.start.start_ms > self.config.engine.max_rep_duration_ms):
                    buffer.overflow = True
                elif not buffer.overflow:
                    buffer.samples.append((pose, motion.state))
        quality_events = []
        for event in novel:
            if event.event_type == "rep.closed":
                quality_events.append(self._finalize(event, context))
            self._seen[event.meta.event_id] = event
        self._active_id = active
        if active is not None:
            buffer = self._buffers[active]
            if (buffer.last_provisional_ms < 0 or pose.meta.t_ms - buffer.last_provisional_ms
                    >= self.config.engine.provisional_interval_ms):
                checks = self._checks(buffer, buffer.start, context, final=False, at_ms=pose.meta.t_ms)
                signature = tuple((c.check_id, c.verdict, c.reason_code, c.severity) for c in checks)
                if signature != buffer.last_signature and (any(c.verdict == "fail" for c in checks)
                                                           or buffer.last_signature is not None):
                    buffer.revision += 1
                    quality_events.append(QualityEvent(self._meta(context, pose.meta.t_ms), active,
                                                       context.assessment_profile_id, "provisional",
                                                       buffer.revision, "unknown", checks, config_hash=context.config_hash,
                                                        coaching_config_hash=self.config.digest()))
                    buffer.last_signature = signature
                buffer.last_provisional_ms = pose.meta.t_ms
        for quality in quality_events:
            validate(quality, context=context)
        feedback = tuple(f for quality in quality_events for f in
                         self.feedback.propose(quality, context, source_frame_id=(pose.meta.frame_id
                             if quality.meta.source_t_ms==pose.meta.t_ms else None)))
        self.feedback.expire()
        result = CoachingResult(tuple(quality_events), feedback)
        self._last_global_frame = (pose.meta.frame_id, pose.meta.t_ms)
        self._last_frame, self._last_result = incoming, result
        self._last_flush = None
        return result

    def flush(self, rep_events: tuple[RepEvent, ...], boundary: Boundary,
              context: SetContext) -> CoachingResult:
        self._check_context(context)
        require((boundary.set_id, boundary.context_rev) == (context.set_id, context.context_rev),
                "BOUNDARY_CONTEXT_MISMATCH")
        integer(boundary.at_t_ms, "boundary time")
        if boundary.last_frame_id is not None:
            integer(boundary.last_frame_id, "boundary frame")
        require(boundary.reason in ("pause", "switch_set", "stop", "tracking_gap", "source_lost"),
                "INVALID_BOUNDARY_REASON")
        key = (rep_events, boundary, context)
        if self._last_flush == key:
            return self._last_flush_result
        if self._last_global_frame:
            fid, t_ms = self._last_global_frame
            require(boundary.last_frame_id is not None and boundary.last_frame_id >= fid
                    and boundary.at_t_ms >= t_ms, "BOUNDARY_BEFORE_ACCEPTED_FRAME")
        novel = self._preflight(rep_events, context, boundary.at_t_ms,
                                boundary.last_frame_id, flushing=True)
        closed_ids = {e.rep_id for e in novel}
        require(set(self._buffers) <= closed_ids, "MISSING_REP_CLOSE",
                "C cannot invent B's aborted/closed event")
        qualities = tuple(self._finalize(e, context) for e in novel)
        for event in novel:
            self._seen[event.meta.event_id] = event
        self._active_id, self._accepting = None, False
        self._resume_after_ms = max(self._resume_after_ms, boundary.at_t_ms)
        if boundary.last_frame_id is not None:
            self._resume_after_frame = max(self._resume_after_frame, boundary.last_frame_id)
        self.feedback.cancel_context(context, boundary.reason.upper())
        result = CoachingResult(qualities, ())  # never enqueue stale instruction on stop
        self._last_flush, self._last_flush_result = key, result
        return result

    def on_feedback_ack(self, ack: FeedbackAck) -> None:
        self.feedback.on_ack(ack)

    @property
    def open_rep_ids(self) -> tuple[str, ...]:
        """Diagnostic snapshot for D's shutdown checks, not a way to alter counts."""
        return tuple(self._buffers)
