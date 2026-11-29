"""Public feedback-policy facade; actual rendering/playback belongs to D."""
from dataclasses import replace
from movesight.contracts import models as m
from movesight.contracts.validation import validate
from ._boundary import invoke, require_public, to_core, to_public
from ._core.feedback import FeedbackPolicy as CorePolicy
from ._core.validation import context_valid
from .config import CoachingConfig


class FeedbackPolicy:
    def __init__(self, settings, clock, ids):
        self._config = replace(CoachingConfig(), feedback=settings)
        self._policy = CorePolicy(settings, clock, ids)

    def reset(self, context):
        require_public(context, m.SetContext)
        validate(context)
        invoke(context_valid,to_core(context))
        invoke(self._policy.reset, to_core(context))

    def propose(self, quality, context, *, source_frame_id=None):
        require_public(quality, m.QualityEvent)
        require_public(context, m.SetContext)
        validate(quality)
        return to_public(invoke(self._policy.propose, to_core(quality, context, self._config),
            to_core(context), source_frame_id=source_frame_id))

    def on_ack(self, ack):
        require_public(ack, m.FeedbackAck)
        validate(ack)
        invoke(self._policy.on_ack, to_core(ack))

    def expire(self):
        self._policy.expire()

    def cancel_context(self, context, reason="CONTEXT_CHANGED"):
        require_public(context,m.SetContext)
        validate(context)
        invoke(self._policy.cancel_context, to_core(context), reason)
def voice_prompt(template_id):
    """Return a fixed coaching prompt suitable for local playback."""
    from ._core.feedback import _TEMPLATES
    return next((text for _, key, text in _TEMPLATES.values() if key == template_id), None)
