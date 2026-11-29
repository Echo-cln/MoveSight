"""Serialize B and C on the same, unchanged A observation and clock domain."""
from dataclasses import dataclass, replace
from collections import deque
from time import perf_counter_ns
from uuid import uuid4

from movesight.coaching import RuleBasedCoachingEngine
from movesight.coaching.config import CoachingConfig
from movesight.contracts import Boundary, SetContext
from movesight.motion.engine import BaselineMotionEngine


@dataclass(frozen=True)
class Options:
    exercise: str = "squat"
    view: str = "unknown"
    experimental: bool = False

    def __post_init__(self):
        if self.exercise not in ("squat", "pushup"):
            raise ValueError("Unsupported exercise")
        if self.view not in ("auto", "unknown", "front", "left_side", "right_side"):
            raise ValueError("Unsupported view")
        if type(self.experimental) is not bool:
            raise ValueError("experimental must be boolean")


class PreviewSession:
    """One fixed exercise/view/rule setting per source session.

    Pausing closes an open attempt in B then C. Resume advances the context
    revision and preserves counts. Changing options requires a new session.
    No GUI thread may call these methods.
    """
    def __init__(self, session_id: str, options: Options, *, mode="live",
                 clock_ns=None, coaching_clock=None, context_rev=1, set_id=None,
                 config_hash=None, event_sink=None, coaching_config=None):
        self.options = options
        config = CoachingConfig()
        config = replace(config,
                         rules=replace(config.rules, experimental_rules_enabled=options.experimental),
                         feedback=replace(config.feedback, enabled=False,
                                          text_enabled=False, voice_enabled=False))
        if coaching_config is not None:
            config = coaching_config
        checks = (("squat_depth", "squat_torso_control") if options.exercise == "squat"
                  else ("pushup_range", "pushup_trunk_control"))
        self.event_sink = event_sink
        digest = config_hash or config.digest()
        self.context = SetContext(session_id, set_id or str(uuid4()), context_rev, options.exercise,
                                  "manual", f"{options.exercise}_side_v1", checks,
                                  digest, mode)
        self.motion = BaselineMotionEngine(clock_ns=clock_ns, multi_view_squat=options.view == "auto")
        self.coaching = RuleBasedCoachingEngine(config, clock=coaching_clock,
                                                expected_config_hash=digest)
        self.motion.reset(self.context)
        self.coaching.reset(self.context)
        self.last_meta = None
        self.state = None
        self.last_quality = None
        self.last_closed = None
        self.last_closed_ns = None
        self.feedback_events = deque(maxlen=16)
        self.completed = self.attempts = 0
        self.quality_counts = {key: 0 for key in ("pass", "fail", "unknown", "not_scored")}
        self.paused = self.closed = False

    def _collect(self, reps, result):
        if self.event_sink:
            self.event_sink((*reps, *result.quality_events, *result.feedback_events))
        self.feedback_events.extend(result.feedback_events)
        for rep in reps:
            self.attempts = max(self.attempts, rep.attempt_index)
            if rep.status != "started":
                self.last_closed = rep
                self.last_closed_ns = perf_counter_ns()
        for quality in result.quality_events:
            # Provisional 'unknown' must never replace a final verdict or count.
            if quality.stage == "final":
                self.last_quality = quality
                self.quality_counts[quality.overall] += 1

    def process(self, pose, *, world_landmarks=()):
        if self.closed:
            raise RuntimeError("Session is closed")
        self.last_meta = pose.meta
        if self.paused:
            return
        result = self.motion.process(pose, self.context, world_landmarks=world_landmarks)
        quality = self.coaching.process(pose, result, self.context)
        self.state = result.state
        self.completed = result.state.completed_reps
        self._collect(result.rep_events, quality)

    def _flush(self, reason):
        meta = self.last_meta
        boundary = Boundary(self.context.context_rev, self.context.set_id,
                            meta.t_ms if meta else 0, meta.frame_id if meta else None, reason)
        reps = self.motion.flush(boundary, self.context)
        quality = self.coaching.flush(reps, boundary, self.context)
        self._collect(reps, quality)
        self.state = None

    def pause(self):
        if not self.closed and not self.paused:
            self._flush("pause")
            self.paused = True

    def resume(self):
        if not self.closed and self.paused:
            self.context = replace(self.context, context_rev=self.context.context_rev + 1)
            self.motion.reset(self.context)
            self.coaching.reset(self.context)
            self.feedback_events.clear()
            self.paused = False

    def close(self, reason="stop"):
        if not self.closed:
            if not self.paused:
                self._flush(reason)
            self.closed = True
