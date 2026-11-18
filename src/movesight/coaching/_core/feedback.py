"""C's feedback policy; D alone owns rendering, TTS and delivery receipts.

All methods run on the same analysis executor. This class neither sleeps nor
plays audio. Its bounded in-memory history is not a durable delivery ledger.
"""
from collections import OrderedDict
from dataclasses import dataclass, field

from movesight.coaching._core.contracts.reference import (
    EventMeta, FeedbackAck, FeedbackEvent, QualityEvent, SetContext,
)
from .config import FeedbackSettings
from .errors import ContractError
from .runtime import Clock, IdFactory
from movesight.coaching._core.contracts.validation import validate

_MS = 1_000_000
_TERMINAL = {"displayed", "completed", "cancelled", "failed"}
# Review these templates with the rule and product owner before real use.
_TEMPLATES = {
    "squat_depth": (60, "squat_depth_next_v1", "下一次留意下蹲幅度。"),
    "pushup_range": (60, "pushup_range_next_v1", "下一次留意俯卧撑的动作幅度。"),
    "pushup_trunk_control": (80, "pushup_alignment_v1", "留意肩、髋和踝的对齐。"),
    "squat_torso_control": (70, "squat_torso_v1", "下一次留意躯干姿态的变化，保持动作稳定。"),
    "squat_knee_alignment": (80, "squat_knees_v1", "下一次留意膝盖向内偏移，保持下肢对齐。"),
    "squat_symmetry": (65, "squat_symmetry_v1", "下一次留意左右两侧的动作是否一致。"),
}


def _scope(value):
    return (value.session_id, value.set_id, value.context_rev)


def _require(condition, code, message=""):
    if not condition:
        raise ContractError(code, message)


@dataclass
class _Request:
    event: FeedbackEvent
    states: dict[str, str]
    live_channels: set[str]
    last_ns: dict[str, int] = field(default_factory=dict)
    started_ns: dict[str, int] = field(default_factory=dict)


class FeedbackPolicy:
    """Select one highest-priority supported error per new quality event.

    Reservation starts on request; voice cooldown starts on actual `started`.
    Offline contexts can receive text requests but never voice requests.
    """

    def __init__(self, settings: FeedbackSettings, clock: Clock, ids: IdFactory):
        self.settings, self.clock, self.ids = settings, clock, ids
        self._context = None
        self._requests: OrderedDict[str, _Request] = OrderedDict()
        self._acks: OrderedDict[str, FeedbackAck] = OrderedDict()
        self._qualities: OrderedDict[str, QualityEvent] = OrderedDict()
        self._reserved = {}
        self._not_before = {}
        self._voice_not_before = {}
        self._displayed_templates: OrderedDict[str, set[str]] = OrderedDict()

    def reset(self, context: SetContext) -> None:
        if context == self._context:
            return
        if self._context is not None:
            self.cancel_context(self._context)
        self._context = context
        self._displayed_templates.clear()
        # A same-set resume retains existing cooldowns, not old reservations.
        self._not_before = {k: v for k, v in self._not_before.items()
                            if k[:2] == (context.session_id, context.set_id)}
        self._voice_not_before={k:v for k,v in self._voice_not_before.items()
                                if k==(context.session_id,context.set_id)}

    def _key(self, event: FeedbackEvent, channel: str):
        return (event.meta.session_id, event.meta.set_id, event.dedupe_key, channel)

    def _release(self, record: _Request, channel: str) -> None:
        key = self._key(record.event, channel)
        if self._reserved.get(key) == record.event.feedback_id:
            self._reserved.pop(key)
        record.live_channels.discard(channel)

    def _remember(self, target, key, value, limit):
        target[key] = value
        while len(target) > limit:
            target.popitem(last=False)

    def cancel_context(self, context: SetContext, reason="CONTEXT_CHANGED") -> None:
        """Invalidate C reservations; never fabricate D's cancellation ACK."""
        for record in self._requests.values():
            if _scope(record.event.meta) == _scope(context):
                for channel in tuple(record.live_channels):
                    self._release(record, channel)
        if self._context is not None and _scope(self._context) == _scope(context):
            self._context = None

    def expire(self) -> None:
        now = self.clock.now_ns()
        for record in self._requests.values():
            for channel in tuple(record.live_channels):
                started = record.started_ns.get(channel)
                deadline = (started + self.settings.delivery_timeout_ms * _MS
                            if started is not None else
                            record.event.meta.emitted_mono_ns + record.event.ttl_ms * _MS)
                if now >= deadline:
                    key = self._key(record.event, channel)
                    self._release(record, channel)
                    self._not_before[key] = max(self._not_before.get(key, 0),
                                               now + self.settings.retry_backoff_ms * _MS)
                    if channel=="voice":
                        scope=(record.event.meta.session_id,record.event.meta.set_id)
                        self._voice_not_before[scope]=max(self._voice_not_before.get(scope,0),
                                                          now+self.settings.retry_backoff_ms*_MS)
        self._not_before = {k: v for k, v in self._not_before.items() if v > now}

    def propose(self, quality: QualityEvent, context: SetContext, *,
                source_frame_id: int | None = None) -> tuple[FeedbackEvent, ...]:
        _require(context == self._context, "CONTEXT_MISMATCH")
        _require(_scope(quality.meta) == _scope(context), "CONTEXT_MISMATCH")
        _require(quality.meta.schema_version == "1.0.1" and
                 quality.meta.producer == "coaching", "INVALID_QUALITY_SOURCE")
        _require(quality.assessment_profile_id == context.assessment_profile_id,
                 "PROFILE_MISMATCH")
        check_ids = [c.check_id for c in quality.checks]
        _require(len(check_ids) == len(set(check_ids)) and
                 set(check_ids) <= set(context.required_check_ids), "CHECK_OUTSIDE_PROFILE")
        _require(quality.stage in ("provisional", "final"), "INVALID_QUALITY_STAGE")
        _require(quality.stage != "provisional" or quality.overall == "unknown",
                 "INVALID_PROVISIONAL_OVERALL")
        _require(quality.stage != "final" or set(check_ids) == set(context.required_check_ids),
                 "MISSING_REQUIRED_CHECK")
        validate(quality, context=context)
        seen = self._qualities.get(quality.meta.event_id)
        if seen is not None:
            _require(seen == quality, "EVENT_ID_CONFLICT")
            return ()
        _require(quality.meta.emitted_mono_ns <= self.clock.now_ns(), "FUTURE_EVENT")
        self.expire()
        self._remember(self._qualities, quality.meta.event_id, quality,
                       self.settings.max_history)
        if not self.settings.enabled or quality.overall in ("pass", "not_scored"):
            return ()
        if quality.stage == "final" and quality.overall != "fail":
            return ()
        candidates = [c for c in quality.checks if c.verdict == "fail"
                      and c.severity in ("low", "medium", "high")
                      and c.check_id in _TEMPLATES
                      and (quality.stage == "final" or c.check_id == "pushup_trunk_control")]
        candidates.sort(key=lambda c: (-_TEMPLATES[c.check_id][0], c.check_id))
        now = self.clock.now_ns()
        voice_scope=(context.session_id,context.set_id)
        voice_ready=(now>=self._voice_not_before.get(voice_scope,0) and not any(
            "voice" in r.live_channels and _scope(r.event.meta)==_scope(context)
            for r in self._requests.values()))
        for check in candidates:
            dedupe = f"{context.set_id}:{check.check_id}"
            priority, template, text = _TEMPLATES[check.check_id]
            if check.check_id == "pushup_trunk_control" and check.reason_code == "EXPERIMENTAL_PROJECTED_PELVIS_DROP":
                template, text = "pushup_pelvis_drop_v1", "下一次抬稳髋部，让肩、髋和踝保持一线。"
            text_ready = self.settings.text_enabled and template not in self._displayed_templates.get(quality.rep_id, ())
            channels = []
            for channel, enabled in (("text", text_ready),
                                     ("voice", self.settings.voice_enabled and context.mode == "live" and voice_ready)):
                key = (context.session_id, context.set_id, dedupe, channel)
                if enabled and key not in self._reserved and now >= self._not_before.get(key, 0):
                    channels.append(channel)
            if not channels:
                continue
            while len(self._requests) >= self.settings.max_history:
                removable = next((key for key, r in self._requests.items()
                                  if not r.live_channels), None)
                if removable is None:
                    return ()  # Never evict a still-reserved request to make room.
                self._requests.pop(removable)
            event = FeedbackEvent(
                meta=EventMeta("1.0.1", self.ids.new("event"), context.session_id,
                               context.set_id, context.context_rev, quality.meta.source_t_ms,
                               now, "coaching"),
                feedback_id=self.ids.new("feedback"), rep_id=quality.rep_id,
                source_event_ids=(quality.meta.event_id,), source_frame_id=source_frame_id,
                template_id=template, text=text, channels=tuple(channels), priority=priority,
                dedupe_key=dedupe, ttl_ms=self.settings.ttl_ms,
            )
            validate(event, context=context)
            self._requests[event.feedback_id] = _Request(
                event, {c: "pending" for c in channels}, set(channels))
            for channel in channels:
                self._reserved[self._key(event, channel)] = event.feedback_id
            return (event,)
        return ()

    def on_ack(self, ack: FeedbackAck) -> None:
        """Validate completely before changing state; late ACKs are historical."""
        seen = self._acks.get(ack.meta.event_id)
        if seen is not None:
            _require(seen == ack, "EVENT_ID_CONFLICT")
            return
        _require(ack.meta.schema_version == "1.0.1" and
                 ack.meta.producer == "application", "INVALID_ACK_SOURCE")
        record = self._requests.get(ack.feedback_id)
        if record is None:
            # Bounded history may no longer contain a retired context's request.
            if self._context is None or _scope(ack.meta) != _scope(self._context):
                return
            raise ContractError("UNKNOWN_FEEDBACK", ack.feedback_id)
        event, channel = record.event, ack.channel
        _require(_scope(ack.meta) == _scope(event.meta), "ACK_CONTEXT_MISMATCH")
        _require(channel in event.channels, "UNREQUESTED_CHANNEL")
        allowed = ({"displayed", "cancelled", "failed"} if channel == "text" else
                   {"started", "completed", "cancelled", "failed"})
        _require(ack.status in allowed, "INVALID_ACK_STATUS")
        _require(event.meta.emitted_mono_ns <= ack.delivered_mono_ns <=
                 ack.meta.emitted_mono_ns <= self.clock.now_ns(), "INVALID_ACK_TIME")
        _require(ack.status not in ("cancelled", "failed") or bool(ack.reason_code),
                 "ACK_REASON_REQUIRED")
        state = record.states[channel]
        repeated = ((state == ack.status and record.last_ns.get(channel) == ack.delivered_mono_ns)
                    or (ack.status == "started" and
                        record.started_ns.get(channel) == ack.delivered_mono_ns))
        if not repeated:
            _require(state not in _TERMINAL, "ACK_AFTER_TERMINAL")
            _require(ack.delivered_mono_ns >= record.last_ns.get(channel, 0), "ACK_TIME_REVERSED")
            if ack.status in ("started", "displayed"):
                _require(state == "pending", "DUPLICATE_START")
                _require(ack.delivered_mono_ns < event.meta.emitted_mono_ns + event.ttl_ms * _MS,
                         "EXPIRED_FEEDBACK_EXECUTED")
            if ack.status == "completed":
                _require(state == "started", "COMPLETED_BEFORE_STARTED")
        # No mutable state above this line: invalid ACKs cannot release a reservation.
        validate(ack)
        self._remember(self._acks, ack.meta.event_id, ack, self.settings.max_history * 4)
        if repeated:
            return
        live = (self._context is not None and _scope(ack.meta) == _scope(self._context)
                and channel in record.live_channels)
        record.states[channel] = ack.status
        record.last_ns[channel] = ack.delivered_mono_ns
        if ack.status == "started":
            record.started_ns[channel] = ack.delivered_mono_ns
        if live:
            key = self._key(event, channel)
            if (self.settings.text_once_per_rep and channel == "text" and ack.status == "displayed"
                    and event.rep_id is not None):
                templates = self._displayed_templates.setdefault(event.rep_id, set())
                templates.add(event.template_id)
                if len(self._displayed_templates) > self.settings.max_history:
                    self._displayed_templates.popitem(last=False)
            if ack.status in ("started", "displayed"):
                cooldown = (self.settings.voice_cooldown_ms if channel == "voice"
                            else self.settings.text_cooldown_ms)
                self._not_before[key] = max(self._not_before.get(key, 0),
                                           ack.delivered_mono_ns + cooldown * _MS)
                if channel=="voice":
                    scope=(event.meta.session_id,event.meta.set_id)
                    self._voice_not_before[scope]=max(self._voice_not_before.get(scope,0),
                                                      ack.delivered_mono_ns+cooldown*_MS)
            elif ack.status in ("cancelled", "failed"):
                self._not_before[key] = max(self._not_before.get(key, 0),
                                           ack.delivered_mono_ns + self.settings.retry_backoff_ms * _MS)
                if channel=="voice":
                    scope=(event.meta.session_id,event.meta.set_id)
                    self._voice_not_before[scope]=max(self._voice_not_before.get(scope,0),
                                                      ack.delivered_mono_ns+self.settings.retry_backoff_ms*_MS)
        if ack.status in _TERMINAL:
            self._release(record, channel)
