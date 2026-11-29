"""Side-view squat/push-up baseline implementing the public MotionEngine.

Algorithm reference and experimental parameter origins: docs/12-B模块开发与验证.md.
No camera, model, Qt, database, quality scoring or upstream runtime is imported.
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass, field, replace
from collections import deque
from statistics import median
from uuid import uuid4

from movesight.contracts import (
    SCHEMA_VERSION, Boundary, ContractError, EventMeta, FrameMeta, MotionFrame,
    MotionResult, PoseFrame, RepEvent, SetContext, validate,
)
from .geometry import select_signal, signal_for_side, signal_issues, world_squat_signal
from .candidate import ActionCandidateDetector


_SQUAT_MIN_HIP_DROP = .25
_SQUAT_HIP_START = .15
_SQUAT_HIP_RETURN = .20
_SQUAT_RETURN_HOLD_MS = 100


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
    suggest_actions: bool = True
    adaptive_range: bool = True
    squat_ready_floor_deg: float = 145
    pushup_ready_floor_deg: float = 140
    ready_spread_deg: float = 10
    start_excursion_deg: float = 18
    return_tolerance_deg: float = 7
    min_excursion_deg: float = 20
    adaptive_min_cycle_ms: int = 500
    ready_hold_ms: int = 200
    start_hold_ms: int = 80
    min_cycle_ms: int = 800
    max_cycle_ms: int = 30_000
    max_gap_ms: int = 500
    reversal_deg: float = 10
    shallow_reversal_deg: float = 15
    supported_views: tuple[str, ...] = ("left_side", "right_side")

    def __post_init__(self):
        if type(self.suggest_actions) is not bool or type(self.adaptive_range) is not bool:
            raise ValueError("suggest_actions and adaptive_range must be boolean")
        for name in ("ready_hold_ms", "start_hold_ms", "min_cycle_ms", "max_cycle_ms", "max_gap_ms", "adaptive_min_cycle_ms"):
            value = getattr(self, name)
            if type(value) is not int or value <= 0:
                raise ValueError(f"{name} must be a positive integer in ms")
        if self.min_cycle_ms >= self.max_cycle_ms:
            raise ValueError("min_cycle_ms must be less than max_cycle_ms")
        for name in ("visibility_min", "presence_min", "min_segment_ratio"):
            if not 0 <= getattr(self, name) <= 1:
                raise ValueError(f"{name} must be in [0, 1]")
        for name in ("reversal_deg", "shallow_reversal_deg", "ready_spread_deg", "start_excursion_deg",
                     "return_tolerance_deg", "min_excursion_deg"):
            if not math.isfinite(getattr(self, name)) or getattr(self, name) <= 0:
                raise ValueError(f"{name} must be finite and positive")
        for name in ("squat_ready_floor_deg", "pushup_ready_floor_deg"):
            if not math.isfinite(getattr(self, name)) or not 90 < getattr(self, name) < 180:
                raise ValueError(f"{name} must be a finite top-acquisition floor")
        if not self.return_tolerance_deg < self.start_excursion_deg <= self.min_excursion_deg:
            raise ValueError("Need return tolerance < departure < minimum observed excursion")
        if self.adaptive_min_cycle_ms >= self.max_cycle_ms:
            raise ValueError("adaptive minimum cycle must precede timeout")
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
    def __init__(self, config: MotionConfig | None = None, *, clock_ns=None, id_factory=None,
                 multi_view_squat=False):
        self.config = config or MotionConfig()
        self._multi_view_squat = multi_view_squat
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
        self._diagnostic = {}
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
        self._ready_samples = deque()
        self._top_angle = None
        self._cycle_top = None
        self._standing_hip = None
        self._hip_drop = 0.0
        self._squat_return_since = None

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
        self._diagnostic = {}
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

    def _observe_stable_top(self, t_ms, angle):
        self._ready_samples.append((t_ms, angle))
        # Keep the sample just before the hold boundary so sparse streams can qualify.
        while len(self._ready_samples) >= 3 and t_ms - self._ready_samples[1][0] >= self.config.ready_hold_ms:
            self._ready_samples.popleft()
        return (len(self._ready_samples) >= 2
                and t_ms - self._ready_samples[0][0] >= self.config.ready_hold_ms
                and max(x[1] for x in self._ready_samples) - min(x[1] for x in self._ready_samples)
                <= self.config.ready_spread_deg)

    def process(self, pose: PoseFrame, context: SetContext, *, world_landmarks=()) -> MotionResult:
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
        multi_view = self._multi_view_squat and context.exercise_id == "squat"
        if not multi_view and pose.view in self.config.supported_views:
            _require(self._confirmed_view in {None, pose.view}, "CONTEXT_MISMATCH",
                     "Changing the confirmed camera view requires a new set_id")
            self._confirmed_view = pose.view
        previous_frame=self._last_frame
        self._last_frame = frame
        self._suggestion = self._detector.observe(pose) if self.config.suggest_actions else None
        self._diagnostic = dict(schema_version="b-motion-diagnostics-1.0",frame_id=frame.frame_id,
            session_id=context.session_id,set_id=context.set_id,context_rev=context.context_rev,
            source_t_ms=frame.t_ms,exercise_id=context.exercise_id,view=pose.view,
            frame_gap_ms=None if previous_frame is None else frame.t_ms-previous_frame.t_ms,
            usable_signal_gap_ms=None if self._last_good is None else frame.t_ms-self._last_good.t_ms,
            observation_warnings=list(pose.reason_codes),adaptive_range=self.config.adaptive_range)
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
        if pose.tracking_status == "no_person":
            reason = "NO_PERSON"
        elif pose.tracking_status != "tracked" and not self.config.adaptive_range:
            reason = "LOW_VISIBILITY"
        elif pose.tracking_status == "low_quality" and (not pose.reason_codes or
                not set(pose.reason_codes)<= {"LOW_VISIBILITY","OUT_OF_FRAME","SMALL_SUBJECT","LOW_LIGHT"}):
            reason = "LOW_VISIBILITY"
        elif not multi_view and pose.view not in self.config.supported_views:
            reason = "UNSUPPORTED_VIEW"
        signal = None
        squat_observation = None
        locked_side = self._side if self._armed or self._active else None
        if not reason:
            if multi_view:
                squat_observation = world_squat_signal(pose, world_landmarks, self.config.visibility_min,
                                                       self.config.presence_min)
                signal = squat_observation[:2] if squat_observation else None
            else:
                signal = select_signal(pose, context.exercise_id, self.config.visibility_min,
                                       self.config.presence_min, locked_side, self.config.min_segment_ratio)
        if signal is None:
            reason = reason or "LOW_VISIBILITY"
            self._ready_at = self._pending = None
            self._ready_samples.clear()
            self._squat_return_since = None
            if not multi_view and pose.view in self.config.supported_views:
                opposite = "right" if pose.view == "left_side" else "left"
                selected = "left" if pose.view == "left_side" else "right"
                self._diagnostic["required_joint_issues"] = signal_issues(pose,context.exercise_id,selected,
                    self.config.visibility_min,self.config.presence_min,self.config.min_segment_ratio)
                self._diagnostic["other_side_observable"] = signal_for_side(pose,context.exercise_id,opposite,
                    self.config.visibility_min,self.config.presence_min,self.config.min_segment_ratio) is not None
            if self._active is None:
                self._armed, self._side = False, None
                self._phase_to("unknown", None)
            return self._result(pose, events, False, (reason,), unknown=True)
        self._side, angle = signal
        self._diagnostic.update(signal_side=self._side,angle_deg=angle)
        self._last_good = frame
        rule = getattr(self.config, context.exercise_id)
        start_threshold, return_threshold = rule.start_deg, rule.return_deg
        if self.config.adaptive_range and self._top_angle is not None:
            start_threshold = min(rule.start_deg, self._top_angle-self.config.start_excursion_deg)
            return_threshold = min(rule.return_deg,self._top_angle-self.config.return_tolerance_deg)
        self._diagnostic.update(start_threshold_deg=start_threshold,return_threshold_deg=return_threshold)
        hip_drop = 0.0
        if squat_observation and self._standing_hip:
            top_y, torso_scale = self._standing_hip
            hip_drop = (squat_observation[2]-top_y)/torso_scale
        if self._active is None:
            if not self._armed:
                floor = (getattr(self.config,context.exercise_id+"_ready_floor_deg")
                         if self.config.adaptive_range else rule.return_deg)
                self._diagnostic["initial_angle_floor_deg"] = floor
                if angle >= floor:
                    if self._ready_at is None:
                        self._ready_at = frame.t_ms
                    stable = self._observe_stable_top(frame.t_ms, angle) or not self.config.adaptive_range
                    if frame.t_ms - self._ready_at >= self.config.ready_hold_ms and stable:
                        self._armed = True
                        self._top_angle = median(x[1] for x in self._ready_samples)
                        if squat_observation:
                            self._standing_hip = squat_observation[2:]
                        self._phase_to("ready", frame.t_ms)
                else:
                    self._ready_at = None
                    self._ready_samples.clear()
                return self._result(pose, events, self._armed,
                                    () if self._armed else ("INITIAL_POSITION_REQUIRED",))
            hip_started = (multi_view and hip_drop >= _SQUAT_HIP_START and self._top_angle is not None
                           and angle < self._top_angle-self.config.reversal_deg)
            if angle < start_threshold or hip_started:
                if self._pending is None:
                    self._pending, self._minimum = frame, angle
                    self._hip_drop = 0.0
                self._minimum = min(self._minimum, angle)
                if frame.t_ms - self._pending.t_ms >= self.config.start_hold_ms:
                    self.attempt_count += 1
                    self._active = (self._new_id(), self.attempt_count, self._pending)
                    self._cycle_top = self._top_angle
                    self._ready_samples.clear()
                    self._phase_to("lowering", self._pending.t_ms)
                    events.append(self._event(frame, "started"))
            else:
                self._pending = None
                # Learn only near the observed top; never adapt downward into a
                # partial return or use a mid-rep low angle as a new standing pose.
                if self.config.adaptive_range and angle >= return_threshold:
                    if self._observe_stable_top(frame.t_ms, angle):
                        self._top_angle=max(self._top_angle,median(x[1] for x in self._ready_samples))
                        if squat_observation and squat_observation[2] < self._standing_hip[0]:
                            # A frontal estimate may look straight just after the hips descend.
                            # Only refine the standing reference upward between attempts.
                            self._standing_hip = squat_observation[2:]
                else:
                    self._ready_samples.clear()
        if multi_view and (self._pending or self._active):
            self._hip_drop = max(self._hip_drop, hip_drop)
            self._diagnostic["hip_drop_torso_ratio"] = self._hip_drop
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
            hips_returned = not multi_view or hip_drop <= _SQUAT_HIP_RETURN
            returned = angle > return_threshold and hips_returned
            if self.config.adaptive_range and self._phase == "rising" and not returned:
                near_top = max(start_threshold, getattr(self.config, context.exercise_id + "_ready_floor_deg"),
                               return_threshold - self.config.return_tolerance_deg)
                if angle >= near_top and hips_returned:
                    returned = self._observe_stable_top(frame.t_ms, angle)
                else:
                    self._ready_samples.clear()
            if multi_view and self._phase == "rising":
                if returned:
                    if self._squat_return_since is None:
                        self._squat_return_since = frame.t_ms
                    returned = frame.t_ms - self._squat_return_since >= _SQUAT_RETURN_HOLD_MS
                else:
                    self._squat_return_since = None
            if elapsed >= self.config.max_cycle_ms:
                events.append(self._close(frame, "incomplete", "CYCLE_TIMEOUT"))
            elif self._phase == "rising" and returned:
                minimum_ms = self.config.adaptive_min_cycle_ms if self.config.adaptive_range else self.config.min_cycle_ms
                excursion = (self._cycle_top-self._minimum) if self._cycle_top is not None else 180-self._minimum
                small = self.config.adaptive_range and excursion < self.config.min_excursion_deg
                small = small or (multi_view and self._hip_drop < _SQUAT_MIN_HIP_DROP)
                status = "completed" if elapsed >= minimum_ms and not small else "incomplete"
                reason = "MOTION_RANGE_TOO_SMALL" if small else "TOO_SHORT" if status == "incomplete" else None
                top=self._top_angle
                events.append(self._close(frame, status, reason))
                self._armed, self._side = True, signal[0]
                self._top_angle=top
                if squat_observation:
                    self._standing_hip = squat_observation[2:]
                self._last_good = frame
                self._phase_to("ready", frame.t_ms)
        return self._result(pose, events, self._armed or self._active is not None,
                            () if self._armed or self._active else ("INITIAL_POSITION_REQUIRED",))

    def _result(self, pose, events, can_count, reasons, unknown=False):
        self._diagnostic.update(phase="unknown" if unknown else self._phase,can_count=can_count,
            reason_codes=list(reasons),top_reference_deg=self._top_angle,
            recognition_status="unobservable" if unknown else "acquiring_top" if not self._armed and not self._active
                else "confirming_descent" if self._pending and not self._active else self._phase,
            stable_top_observed_ms=0 if not self._ready_samples else pose.meta.t_ms-self._ready_samples[0][0],
            minimum_cycle_ms=self.config.adaptive_min_cycle_ms if self.config.adaptive_range else self.config.min_cycle_ms,
            completed_reps=self.completed_reps,attempt_count=self.attempt_count,
            candidate=self._detector.snapshot() if self.config.suggest_actions else
                {"status":"disabled","candidate_exercise_id":None,"reason_codes":["CANDIDATE_DISABLED"]})
        return MotionResult(MotionFrame(
            meta=pose.meta, context_rev=self._context.context_rev,
            set_id=self._context.set_id, exercise_id=self._context.exercise_id,
            phase="unknown" if unknown else self._phase,
            phase_started_ms=None if unknown else self._phase_at,
            active_rep_id=self._active[0] if self._active else None,
            completed_reps=self.completed_reps, can_count=can_count, reason_codes=reasons,
            candidate_exercise_id=self._suggestion, candidate_confidence=None,
        ), tuple(events))

    def diagnostics(self) -> dict:
        """Detached, frame-bound explainability for D; not a new public DTO.

        Call on the analysis worker after process(). No mutable observations,
        calibrated confidence, quality verdict or automatic strategy switch.
        """
        from copy import deepcopy
        return deepcopy(self._diagnostic)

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
        self._suggestion=None
        self._detector.reset()
        self._diagnostic.update(can_count=False,recognition_status="suspended",reason_codes=[reasons[boundary.reason]],
            boundary=dict(reason=boundary.reason,at_t_ms=boundary.at_t_ms,last_frame_id=boundary.last_frame_id),
            candidate={"status":"suspended","candidate_exercise_id":None,"confidence":None,"reason_codes":[reasons[boundary.reason]]})
        return events
