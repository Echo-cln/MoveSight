"""Side-view squat/push-up baseline implementing the public MotionEngine.

Algorithm reference and experimental parameter origins: docs/12-B模块开发与验证.md.
No camera, model, Qt, database, quality scoring or upstream runtime is imported.
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass, field, replace
from uuid import uuid4

from movesight.contracts import (
    SCHEMA_VERSION, Boundary, ContractError, EventMeta, FrameMeta, MotionFrame,
    MotionResult, PoseFrame, RepEvent, SetContext, validate,
)
from .geometry import select_signal
from .candidate import ActionCandidateDetector


@dataclass(frozen=True, slots=True)
class CycleRule:
    start_deg: float
    turning_region_deg: float
    return_deg: float

    def __post_init__(self):
        if not (0 < self.turning_region_deg < self.start_deg < self.return_deg <= 180):
            raise ValueError("Expected 0 < turning_region < start < return <= 180 degrees")


@dataclass(frozen=True, slots=True)
class MotionConfig:
    """Experimental defaults, not validated fitness-quality criteria."""
    squat: CycleRule = field(default_factory=lambda: CycleRule(150, 100, 165))
    pushup: CycleRule = field(default_factory=lambda: CycleRule(140, 95, 155))
    visibility_min: float = 0.5
    presence_min: float = 0.5
    min_segment_ratio: float = 0.02
    suggest_actions: bool = False
    ready_hold_ms: int = 200
    start_hold_ms: int = 80
    min_cycle_ms: int = 800
    max_cycle_ms: int = 30_000
    max_gap_ms: int = 500
    reversal_deg: float = 10
    shallow_reversal_deg: float = 15
    supported_views: tuple[str, ...] = ("left_side", "right_side")

    def __post_init__(self):
        if type(self.suggest_actions) is not bool:
            raise ValueError("suggest_actions must be a boolean")
        for name in ("ready_hold_ms", "start_hold_ms", "min_cycle_ms", "max_cycle_ms", "max_gap_ms"):
            value = getattr(self, name)
            if type(value) is not int or value <= 0:
                raise ValueError(f"{name} must be a positive integer in ms")
        if self.min_cycle_ms >= self.max_cycle_ms:
            raise ValueError("min_cycle_ms must be less than max_cycle_ms")
        for name in ("visibility_min", "presence_min", "min_segment_ratio"):
            if not 0 <= getattr(self, name) <= 1:
                raise ValueError(f"{name} must be in [0, 1]")
        for name in ("reversal_deg", "shallow_reversal_deg"):
            if not math.isfinite(getattr(self, name)) or getattr(self, name) <= 0:
                raise ValueError(f"{name} must be finite and positive")
        if not self.supported_views or not set(self.supported_views) <= {
                "front", "left_side", "right_side", "oblique"}:
            raise ValueError("supported_views must explicitly name supported camera views")


def _require(condition, code, message):
    if not condition:
        raise ContractError(code, message)


class BaselineMotionEngine:
    """Use reset -> process*, flush(old context) -> reset(new context).

    Instances are confined to one analysis worker. Same-set reset preserves
    counters, new sets require a newer revision, stale input never mutates state.
    Both manual and already-confirmed automatic selections execute the fixed
    SetContext exercise; this baseline does not manufacture classifier scores.
    """
    def __init__(self, config: MotionConfig | None = None, *, clock_ns=None, id_factory=None):
        self.config = config or MotionConfig()
        self._clock_ns = clock_ns or time.monotonic_ns
        self._new_id = id_factory or (lambda: str(uuid4()))
        self._context: SetContext | None = None
        self.completed_reps = self.attempt_count = 0
        self._last_frame: FrameMeta | None = None
        self._barrier_ms = self._barrier_frame = -1
        self._suspended: str | None = None
        self._confirmed_view = None
        self._detector = ActionCandidateDetector(self.config.visibility_min,
                self.config.presence_min, self.config.min_segment_ratio)
        self._suggestion = None
        self._clear_cycle()

    def _clear_cycle(self):
        self._active: tuple[str, int, FrameMeta] | None = None
        self._side = None
        self._phase = "unknown"
        self._phase_at = None
        self._armed = False
        self._ready_at = None
        self._pending: FrameMeta | None = None
        self._minimum = 180.0
        self._last_good: FrameMeta | None = None

    def reset(self, context: SetContext) -> None:
        validate(context)
        _require(context.selection_mode in {"manual", "auto_confirmed"}, "INVALID_CONTEXT", "selection_mode")
        _require(context.mode in {"live", "offline"}, "INVALID_CONTEXT", "mode")
        previous = self._context
        if previous is not None:
            _require(self._active is None, "FLUSH_REQUIRED", "Close the current attempt before reset")
            same_session = context.session_id == previous.session_id
            same_set = same_session and context.set_id == previous.set_id
            if same_session:
                _require(self._suspended not in {"stop", "source_lost"},
                         "CONTEXT_MISMATCH", "An ended source/session requires a new session_id")
                _require(context.context_rev >= previous.context_rev, "CONTEXT_MISMATCH", "Stale reset")
                if same_set:
                    _require(replace(previous, context_rev=context.context_rev) == context,
                             "CONTEXT_MISMATCH", "Changing exercise/profile/config requires a new set_id")
                    if self._suspended not in {None, "tracking_gap"}:
                        _require(context.context_rev > previous.context_rev, "CONTEXT_MISMATCH", "Resume requires a new revision")
                else:
                    _require(context.context_rev > previous.context_rev, "CONTEXT_MISMATCH", "New set requires newer revision")
            if not same_set:
                self.completed_reps = self.attempt_count = 0
                self._confirmed_view = None
            if not same_session:
                self._last_frame = None
                self._barrier_ms = self._barrier_frame = -1
        self._context = context
        self._suspended = None
        self._detector.reset()
        self._suggestion = None
        self._clear_cycle()

    def _check_context(self, context):
        _require(self._context is not None and context == self._context,
                 "CONTEXT_MISMATCH", "Call reset with the active SetContext first")

    def _phase_to(self, phase, at_ms):
        if self._phase != phase:
            self._phase, self._phase_at = phase, at_ms

    def _event(self, frame, status, reason=None):
        rep_id, index, start = self._active
        completed = status == "completed"
        if completed:
            self.completed_reps += 1
        started = status == "started"
        return RepEvent(
            meta=EventMeta(SCHEMA_VERSION, self._new_id(), self._context.session_id,
                           self._context.set_id, self._context.context_rev,
                           frame.t_ms, self._clock_ns(), "motion"),
            event_type="rep.started" if started else "rep.closed",
            rep_id=rep_id, exercise_id=self._context.exercise_id, attempt_index=index,
            status=status, start_ms=start.t_ms, end_ms=None if started else frame.t_ms,
            start_frame_id=start.frame_id, end_frame_id=None if started else frame.frame_id,
            completed_index=self.completed_reps if completed else None, reason_code=reason,
        )

    def _close(self, frame, status, reason=None):
        event = self._event(frame, status, reason)
        self._clear_cycle()
        return event

    def process(self, pose: PoseFrame, context: SetContext) -> MotionResult:
        self._check_context(context)
        _require(self._suspended is None, "CONTEXT_MISMATCH", "Engine is flushed; reset before processing")
        validate(pose)
        frame = pose.meta
        _require(frame.session_id == context.session_id, "FRAME_MISMATCH", "Different session")
        _require(frame.t_ms > self._barrier_ms and frame.frame_id > self._barrier_frame,
                 "TIMESTAMP_INVALID", "Frame is before the control boundary")
        if self._last_frame is not None:
            _require(frame.t_ms > self._last_frame.t_ms and frame.frame_id > self._last_frame.frame_id,
                     "TIMESTAMP_INVALID", "Source frame id and media time must increase")
        if pose.view in self.config.supported_views:
            _require(self._confirmed_view in {None, pose.view}, "CONTEXT_MISMATCH",
                     "Changing the confirmed camera view requires a new set_id")
            self._confirmed_view = pose.view
        self._last_frame = frame
        self._suggestion = self._detector.observe(pose) if self.config.suggest_actions else None
        events = []
        if (self._last_good is not None
                and frame.t_ms - self._last_good.t_ms > self.config.max_gap_ms):
            # Source time bounds the evidence; do not invent motion in the gap.
            if self._active is not None:
                event = self._close(self._last_good, "aborted", "TRACKING_GAP")
                events.append(replace(event, meta=replace(event.meta, source_t_ms=frame.t_ms)))
            else:
                self._clear_cycle()
        reason = None
        if pose.tracking_status != "tracked":
            reason = "NO_PERSON" if pose.tracking_status == "no_person" else "LOW_VISIBILITY"
        elif pose.view not in self.config.supported_views:
            reason = "UNSUPPORTED_VIEW"
        signal = None if reason else select_signal(
            pose, context.exercise_id, self.config.visibility_min,
            self.config.presence_min, self._side if self._armed or self._active else None,
            self.config.min_segment_ratio)
        if signal is None:
            reason = reason or "LOW_VISIBILITY"
            self._ready_at = self._pending = None
            if self._active is None:
                self._armed, self._side = False, None
                self._phase_to("unknown", None)
            return self._result(pose, events, False, (reason,), unknown=True)
        self._side, angle = signal
        self._last_good = frame
        rule = getattr(self.config, context.exercise_id)
        if self._active is None:
            if not self._armed:
                if angle >= rule.return_deg:
                    if self._ready_at is None:
                        self._ready_at = frame.t_ms
                    if frame.t_ms - self._ready_at >= self.config.ready_hold_ms:
                        self._armed = True
                        self._phase_to("ready", frame.t_ms)
                else:
                    self._ready_at = None
                return self._result(pose, events, self._armed,
                                    () if self._armed else ("INITIAL_POSITION_REQUIRED",))
            if angle < rule.start_deg:
                if self._pending is None:
                    self._pending, self._minimum = frame, angle
                self._minimum = min(self._minimum, angle)
                if frame.t_ms - self._pending.t_ms >= self.config.start_hold_ms:
                    self.attempt_count += 1
                    self._active = (self._new_id(), self.attempt_count, self._pending)
                    self._phase_to("lowering", self._pending.t_ms)
                    events.append(self._event(frame, "started"))
            else:
                self._pending = None
        if self._active is not None:
            self._minimum = min(self._minimum, angle)
            if self._phase == "lowering":
                if angle < rule.turning_region_deg:
                    self._phase_to("turning", frame.t_ms)
                elif angle > self._minimum + self.config.shallow_reversal_deg:
                    self._phase_to("rising", frame.t_ms)
            elif self._phase == "turning" and angle > self._minimum + self.config.reversal_deg:
                self._phase_to("rising", frame.t_ms)
            elapsed = frame.t_ms - self._active[2].t_ms
            if elapsed >= self.config.max_cycle_ms:
                events.append(self._close(frame, "incomplete", "CYCLE_TIMEOUT"))
            elif self._phase == "rising" and angle > rule.return_deg:
                status = "completed" if elapsed >= self.config.min_cycle_ms else "incomplete"
                events.append(self._close(frame, status, "TOO_SHORT" if status == "incomplete" else None))
                self._armed, self._side = True, signal[0]
                self._last_good = frame
                self._phase_to("ready", frame.t_ms)
        return self._result(pose, events, self._armed or self._active is not None,
                            () if self._armed or self._active else ("INITIAL_POSITION_REQUIRED",))

    def _result(self, pose, events, can_count, reasons, unknown=False):
        return MotionResult(MotionFrame(
            meta=pose.meta, context_rev=self._context.context_rev,
            set_id=self._context.set_id, exercise_id=self._context.exercise_id,
            phase="unknown" if unknown else self._phase,
            phase_started_ms=None if unknown else self._phase_at,
            active_rep_id=self._active[0] if self._active else None,
            completed_reps=self.completed_reps, can_count=can_count, reason_codes=reasons,
            candidate_exercise_id=self._suggestion, candidate_confidence=None,
        ), tuple(events))

    def flush(self, boundary: Boundary, context: SetContext) -> tuple[RepEvent, ...]:
        self._check_context(context)
        _require(boundary.context_rev == context.context_rev and boundary.set_id == context.set_id,
                 "CONTEXT_MISMATCH", "Flush must use the old/current context")
        reasons = {"pause": "PAUSED", "stop": "STOPPED", "switch_set": "SET_CHANGED",
                   "tracking_gap": "TRACKING_GAP", "source_lost": "SOURCE_LOST"}
        _require(boundary.reason in reasons, "INVALID_BOUNDARY", "Unknown boundary reason")
        _require(type(boundary.at_t_ms) is int and boundary.at_t_ms >= 0,
                 "INVALID_BOUNDARY", "Invalid boundary time")
        _require(boundary.last_frame_id is None or (type(boundary.last_frame_id) is int and boundary.last_frame_id >= 0),
                 "INVALID_BOUNDARY", "Invalid boundary frame")
        if self._last_frame is not None:
            _require(boundary.at_t_ms >= max(self._last_frame.t_ms, self._barrier_ms)
                     and boundary.last_frame_id is not None
                     and boundary.last_frame_id >= max(self._last_frame.frame_id, self._barrier_frame),
                     "INVALID_BOUNDARY", "Boundary precedes accepted input")
        events = ()
        if self._active is not None:
            end = replace(self._last_frame, t_ms=boundary.at_t_ms, frame_id=boundary.last_frame_id)
            events = (self._close(end, "aborted", reasons[boundary.reason]),)
        else:
            self._clear_cycle()
        self._barrier_ms = max(self._barrier_ms, boundary.at_t_ms)
        if boundary.last_frame_id is not None:
            self._barrier_frame = max(self._barrier_frame, boundary.last_frame_id)
        self._suspended = boundary.reason
        return events
