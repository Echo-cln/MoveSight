"""MoveSight interface V1.0.1: shared DTOs and callable protocols.

This module implements no detection, counting, assessment, UI or persistence.
Python 3.11 and the standard library suffice at runtime. Type annotations do
not replace the protocol's semantic validation. Published DTOs are snapshots;
the owner must separately make ``FramePacket.rgb`` read-only or copy it.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal, Protocol, TypeAlias

if TYPE_CHECKING:
    import numpy as np
    RGBFrame: TypeAlias = np.ndarray
else:
    RGBFrame: TypeAlias = Any

ExerciseId: TypeAlias = Literal["squat", "pushup"]
Channel: TypeAlias = Literal["text", "voice"]
Verdict: TypeAlias = Literal["pass", "fail", "unknown"]
Severity: TypeAlias = Literal["low", "medium", "high"]


@dataclass(frozen=True, slots=True)
class FrameMeta:
    schema_version: str
    session_id: str
    frame_id: int
    t_ms: int
    width: int
    height: int
    captured_mono_ns: int


@dataclass(frozen=True, slots=True)
class FramePacket:
    """RGB uint8 [height, width, 3]; reference is not serialized in JSON."""
    meta: FrameMeta
    rgb: RGBFrame


@dataclass(frozen=True, slots=True)
class Landmark:
    """Image-normalized coordinates; z is not a metric world coordinate."""
    x: float
    y: float
    z: float
    visibility: float
    presence: float | None


@dataclass(frozen=True, slots=True)
class PoseFrame:
    meta: FrameMeta
    landmarks: tuple[Landmark | None, ...]
    tracking_status: Literal["tracked", "low_quality", "no_person"]
    view: Literal["front", "left_side", "right_side", "oblique", "unknown"]
    view_source: Literal["manual", "estimated", "unknown"]
    view_confidence: float | None
    reason_codes: tuple[str, ...]
    analysis: AnalysisContext

    def __post_init__(self) -> None:
        if len(self.landmarks) != 33:
            raise ValueError("landmarks must contain 33 slots, including None")


@dataclass(frozen=True, slots=True)
class SetContext:
    """An immutable configuration snapshot; changes require context_rev."""
    session_id: str
    set_id: str
    context_rev: int
    exercise_id: ExerciseId
    selection_mode: Literal["manual", "auto_confirmed"]
    assessment_profile_id: str
    required_check_ids: tuple[str, ...]
    config_hash: str
    mode: Literal["live", "offline"]


@dataclass(frozen=True, slots=True)
class AnalysisContext:
    """Bound when an analysis task is enqueued, never when results arrive.

    SetContext is the sole immutable owner of the revision and set settings;
    the properties below deliberately do not store a second revision value.
    """
    set_context: SetContext

    @property
    def context_rev(self) -> int:
        return self.set_context.context_rev

    @property
    def session_id(self) -> str:
        return self.set_context.session_id


@dataclass(frozen=True, slots=True)
class AnalysisTask:
    frame: FramePacket
    analysis: AnalysisContext


@dataclass(frozen=True, slots=True)
class MotionFrame:
    meta: FrameMeta
    set_id: str
    exercise_id: ExerciseId
    phase: Literal["ready", "lowering", "turning", "rising", "unknown"]
    phase_started_ms: int | None
    active_rep_id: str | None
    completed_reps: int
    can_count: bool
    reason_codes: tuple[str, ...]
    candidate_exercise_id: ExerciseId | None
    candidate_confidence: float | None
    analysis: AnalysisContext


@dataclass(frozen=True, slots=True)
class EventMeta:
    schema_version: str
    event_id: str
    session_id: str
    set_id: str | None
    context_rev: int
    source_t_ms: int
    emitted_mono_ns: int
    producer: Literal["vision", "motion", "coaching", "application"]


@dataclass(frozen=True, slots=True)
class RepEvent:
    """One rep.started and one rep.closed per attempt; B owns these events."""
    meta: EventMeta
    event_type: Literal["rep.started", "rep.closed"]
    rep_id: str
    exercise_id: ExerciseId
    attempt_index: int
    status: Literal["started", "completed", "incomplete", "aborted"]
    start_ms: int
    end_ms: int | None
    start_frame_id: int
    end_frame_id: int | None
    completed_index: int | None
    reason_code: str | None


@dataclass(frozen=True, slots=True)
class Metric:
    code: str
    value: float | None
    unit: str
    landmark_ids: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class CheckResult:
    check_id: str
    verdict: Verdict
    reason_code: str | None
    start_ms: int
    end_ms: int
    confidence: float | None
    severity: Severity | None
    metrics: tuple[Metric, ...]
    check_version: str = "1.0.0"


@dataclass(frozen=True, slots=True)
class QualityEvent:
    """Final checks contain every required_check_id, without duplicates.

    Checks outside the active profile are omitted. Completed attempts receive
    pass/fail/unknown; incomplete or aborted attempts receive not_scored.
    Provisional overall is unknown; any local failure remains in checks.
    Exactly one final follows rep.closed. Revisions increase within a rep;
    the same revision must not change payload.
    """
    meta: EventMeta
    event_type: Literal["quality.updated"] = field(
        default="quality.updated", init=False
    )
    rep_id: str
    assessment_profile_id: str
    stage: Literal["provisional", "final"]
    revision: int
    overall: Literal["pass", "fail", "unknown", "not_scored"]
    checks: tuple[CheckResult, ...]
    assessment_profile_version: str = "1.0.0"
    config_hash: str = ""
    coaching_config_hash: str = ""


@dataclass(frozen=True, slots=True)
class FeedbackEvent:
    """Expires at emitted_mono_ns + ttl_ms * 1_000_000 in live execution.

    C reserves a request; D's voice/started acknowledgement starts its voice
    cooldown; retransmitting started must not extend it. Reservations are
    released per channel on success, cancellation or failure. D must not
    speak expired or cancelled requests.
    """
    meta: EventMeta
    event_type: Literal["feedback.requested"] = field(
        default="feedback.requested", init=False
    )
    feedback_id: str
    rep_id: str | None
    source_event_ids: tuple[str, ...]
    source_frame_id: int | None
    template_id: str
    text: str
    channels: tuple[Channel, ...]
    priority: int
    dedupe_key: str
    ttl_ms: int


@dataclass(frozen=True, slots=True)
class FeedbackAck:
    meta: EventMeta
    event_type: Literal["feedback.delivery"] = field(
        default="feedback.delivery", init=False
    )
    feedback_id: str
    channel: Channel
    status: Literal["displayed", "started", "completed", "cancelled", "failed"]
    reason_code: str | None
    delivered_mono_ns: int


@dataclass(frozen=True, slots=True)
class MotionResult:
    state: MotionFrame
    rep_events: tuple[RepEvent, ...]


@dataclass(frozen=True, slots=True)
class CoachingResult:
    quality_events: tuple[QualityEvent, ...]
    feedback_events: tuple[FeedbackEvent, ...]


@dataclass(frozen=True, slots=True)
class Boundary:
    """Flush the old context before incrementing its revision or resetting."""
    context_rev: int
    set_id: str
    at_t_ms: int
    last_frame_id: int | None
    reason: Literal[
        "pause", "switch_set", "stop", "tracking_gap", "source_lost"
    ]


@dataclass(frozen=True, slots=True)
class RecordingIndexRow:
    """Explicit source-to-encoded-video mapping, including duplicated frames."""
    recording_id: str
    video_frame_index: int
    video_pts_ms: int
    source_frame_id: int
    source_t_ms: int
    is_duplicate: bool


class PoseEngine(Protocol):
    def process(self, task: AnalysisTask) -> PoseFrame: ...

    def close(self) -> None: ...


class MotionEngine(Protocol):
    """Same-set reset preserves counts and attempt/completion sequences.

    Only a new set clears those values; short-lived phase state is reset.
    """
    def reset(self, context: SetContext) -> None: ...

    def process(self, pose: PoseFrame, context: SetContext) -> MotionResult: ...

    def flush(
        self, boundary: Boundary, context: SetContext
    ) -> tuple[RepEvent, ...]: ...


class CoachingEngine(Protocol):
    def reset(self, context: SetContext) -> None: ...

    def process(
        self, pose: PoseFrame, motion: MotionResult, context: SetContext
    ) -> CoachingResult: ...

    def flush(
        self,
        rep_events: tuple[RepEvent, ...],
        boundary: Boundary,
        context: SetContext,
    ) -> CoachingResult: ...

    def on_feedback_ack(self, ack: FeedbackAck) -> None: ...


# System interfaces specify resources and errors; their product implementations
# remain owned by A/D. The standalone C harness supplies explicit test adapters.
@dataclass(frozen=True, slots=True)
class ErrorDetail:
    code: str
    message: str
    recoverable: bool


@dataclass(frozen=True, slots=True)
class SourceConfig:
    kind: Literal["camera", "video"]
    device_id: int | None = None
    path: str | None = None


@dataclass(frozen=True, slots=True)
class SourceInfo:
    session_id: str
    width: int
    height: int
    nominal_fps: float | None
    duration_ms: int | None
    timestamp_basis: Literal["capture_monotonic", "source_pts"]


@dataclass(frozen=True, slots=True)
class FrameReadResult:
    status: Literal["frame", "pending", "eof", "error"]
    frame: FramePacket | None = None
    error: ErrorDetail | None = None


@dataclass(frozen=True, slots=True)
class RecordingConfig:
    enabled: bool
    recording_id: str | None = None
    output_path: str | None = None
    continue_during_analysis_pause: bool = True


@dataclass(frozen=True, slots=True)
class SessionConfig:
    """The only start configuration. JSON snapshot contains all module settings.

    config_hash is SHA-256 of the canonical decoded settings_snapshot_json;
    initial_context must reference that hash. No start payload duplicates it.
    """
    session_id: str
    source: SourceConfig
    initial_context: SetContext
    recording: RecordingConfig
    settings_snapshot_json: str
    config_hash: str


@dataclass(frozen=True, slots=True)
class ControlCommand:
    command_id: str
    session_id: str
    kind: Literal["start", "pause", "resume", "switch_set", "stop"]
    config: SessionConfig | None = None
    next_context: SetContext | None = None


@dataclass(frozen=True, slots=True)
class ControlAck:
    command_id: str
    session_id: str
    status: Literal["accepted", "applied", "rejected", "failed"]
    state: Literal["idle", "running", "paused", "stopped", "interrupted"]
    effective_boundary: Boundary | None = None
    active_context: SetContext | None = None
    error: ErrorDetail | None = None


@dataclass(frozen=True, slots=True)
class SystemEvent:
    meta: EventMeta
    category: Literal["source", "analysis", "recording", "storage", "feedback", "control"]
    level: Literal["info", "warning", "error"]
    code: str
    message: str
    recovery_action: str | None
    event_type: Literal["system.event"] = field(default="system.event", init=False)


@dataclass(frozen=True, slots=True)
class MediaGap:
    """Missing source-media interval [start_ms, end_ms)."""
    start_ms: int
    end_ms: int
    reason: Literal["outside_recording", "missing_frames", "unmappable"]


@dataclass(frozen=True, slots=True)
class PlaybackSegment:
    """Source and PTS intervals are half-open and NEVER interchangeable."""
    source_start_ms: int
    source_end_ms: int
    video_start_ms: int
    video_end_ms: int
    first_video_frame_index: int
    last_video_frame_index: int
    max_mapping_error_ms: int


@dataclass(frozen=True, slots=True)
class PlaybackRange:
    recording_id: str
    requested_start_ms: int
    requested_end_ms: int
    status: Literal["complete", "partial", "unavailable"]
    segments: tuple[PlaybackSegment, ...]
    gaps: tuple[MediaGap, ...]
    max_mapping_error_ms: int | None


@dataclass(frozen=True, slots=True)
class RecordingWriteResult:
    status: Literal["written", "skipped", "error"]
    row: RecordingIndexRow | None = None
    error: ErrorDetail | None = None


@dataclass(frozen=True, slots=True)
class RecordingResult:
    recording_id: str
    status: Literal["closed", "failed"]
    index: tuple[RecordingIndexRow, ...]
    error: ErrorDetail | None = None


@dataclass(frozen=True, slots=True)
class SessionSummary:
    session_id: str
    state: Literal["stopped", "interrupted"]
    attempted: int
    completed: int
    incomplete: int
    aborted: int
    open_attempts: int
    passed: int
    failed: int
    unknown: int
    pending_quality: int
    active_duration_ms: int
    source_event_ids: tuple[str, ...]


class FrameSource(Protocol):
    """A owns acquisition. close is idempotent, including partial open failure.

    open raises OSError for device/file failure. read returns explicit pending,
    eof or error; an error must never masquerade as EOF. set_paused controls
    acquisition itself, not analysis. Frame IDs and original media time survive
    analysis pause/resume; source replacement requires a new session.
    """
    def open(self, config: SourceConfig, session_id: str) -> SourceInfo: ...
    def read(self) -> FrameReadResult: ...
    def set_paused(self, paused: bool) -> None: ...
    def close(self) -> None: ...


class Recorder(Protocol):
    """D owns encoder/files; write borrows immutable pixels only for the call.

    start raises OSError on resource failure. write reports partial write
    failures; stop flushes and closes, is idempotent, and reports persisted
    index coverage even after failure. It cannot create missing source frames.
    """
    def start(self, config: RecordingConfig, source: SourceInfo) -> None: ...
    def write(self, frame: FramePacket) -> RecordingWriteResult: ...
    def stop(self) -> RecordingResult: ...
    def resolve_interval(self, start_ms: int, end_ms: int) -> PlaybackRange: ...


class SessionController(Protocol):
    """D serializes commands. accepted is queued, applied is effective.

    Start: validate snapshot -> open source/recorder -> reset B/C -> running.
    Pause/switch/stop: freeze old boundary -> drain/reject old work -> B flush
    -> C flush -> cancel old delivery -> publish context/ack. Stop additionally
    closes recorder/source and commits storage. Failures produce failed plus
    interrupted; partial resources are closed. Same command ID/payload is
    idempotent, changed payload is rejected. New work binds its snapshot at
    enqueue time; stale work never adopts the latest context at completion.
    """
    def submit(self, command: ControlCommand) -> ControlAck: ...
    def get_ack(self, command_id: str) -> ControlAck | None: ...
    def get_state(self) -> Literal["idle", "running", "paused", "stopped", "interrupted"]: ...
    def get_summary(self) -> SessionSummary | None: ...
    def close(self) -> None: ...
