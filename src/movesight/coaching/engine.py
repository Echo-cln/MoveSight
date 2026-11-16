"""C's canonical schema 2.0.0 CoachingEngine; calls are serialized by D."""
from movesight.contracts import models as m
from movesight.contracts.validation import validate, validate_pair, validate_quality_against_profile
from ._core.engine import RuleBasedCoachingEngine as CoreEngine
from ._boundary import invoke, require_public, to_core, to_public
from .config import CoachingConfig
from . import registry


class RuleBasedCoachingEngine:
    def __init__(self, config=None, clock=None, ids=None, *, expected_config_hash=None):
        self.config = config or CoachingConfig()
        self._engine = CoreEngine(self.config, clock, ids, expected_config_hash=expected_config_hash)
        self._context = None
        self._definitions = registry.definitions(self.config)

    def reset(self, context: m.SetContext) -> None:
        require_public(context, m.SetContext)
        validate(context)
        invoke(self._engine.reset, to_core(context))
        self._context = context

    def _result(self, output, context, rep_events):
        result = to_public(output)
        if not result.quality_events and not result.feedback_events:
            return result
        selected = {key: self._definitions[key] for key in context.required_check_ids}
        profile = registry.profile(context, self.config, self._definitions)
        statuses = {event.rep_id: event.status for event in rep_events}
        for quality in result.quality_events:
            validate_quality_against_profile(quality, profile, selected,
                statuses.get(quality.rep_id, "started"))
        for feedback in result.feedback_events:
            validate(feedback)
        return result

    def process(self, pose: m.PoseFrame, motion: m.MotionResult, context: m.SetContext) -> m.CoachingResult:
        require_public(pose, m.PoseFrame)
        require_public(motion, m.MotionResult)
        require_public(motion.state, m.MotionFrame)
        require_public(context, m.SetContext)
        validate_pair(pose, motion, m.AnalysisContext(context.context_rev, context))
        output = invoke(self._engine.process, to_core(pose, context), to_core(motion, context), to_core(context))
        return self._result(output, context, motion.rep_events)

    def flush(self, rep_events: tuple[m.RepEvent, ...], boundary: m.Boundary,
              context: m.SetContext) -> m.CoachingResult:
        require_public(boundary, m.Boundary)
        require_public(context, m.SetContext)
        if type(rep_events) is not tuple:
            from .errors import ContractError
            raise ContractError("MUTABLE_EVENTS")
        for event in rep_events:
            require_public(event, m.RepEvent)
            validate(event)
        output = invoke(self._engine.flush, to_core(rep_events), to_core(boundary), to_core(context))
        return self._result(output, context, rep_events)

    def on_feedback_ack(self, ack: m.FeedbackAck) -> None:
        require_public(ack, m.FeedbackAck)
        validate(ack)
        invoke(self._engine.on_feedback_ack, to_core(ack))

    @property
    def open_rep_ids(self):
        return self._engine.open_rep_ids

    def configuration_snapshot(self) -> dict:
        """D stores this with the session; QualityEvent fields remain canonical."""
        return registry.snapshot(self.config, self._context)
