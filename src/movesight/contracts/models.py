"""MoveSight public DTOs; protocol document V1.0.1 / wire schema v2.0.0.

No actual computer-vision, coaching, database or media implementation lives here.
Source frames have stable raw identity; analysis context is explicitly separate.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol, TypeAlias

SCHEMA_VERSION = "2.0.0"  # Breaking change from V1: FrameMeta no longer has context_rev.
ExerciseId: TypeAlias = Literal["squat", "pushup"]
Channel: TypeAlias = Literal["text", "voice"]
Verdict: TypeAlias = Literal["pass", "fail", "unknown"]
Severity: TypeAlias = Literal["low", "medium", "high"]
RGBFrame: TypeAlias = Any   # numpy.ndarray; reference is not JSON serializable.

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
    meta: FrameMeta
    rgb: RGBFrame

@dataclass(frozen=True, slots=True)
class Landmark:
    x: float
    y: float
    z: float  # image-space depth proxy, not physical meters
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

@dataclass(frozen=True, slots=True)
class SetContext:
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
    """Immutable context bound when a raw frame is submitted for analysis."""
    context_rev: int
    set_context: SetContext

@dataclass(frozen=True, slots=True)
class AnalysisTask:
    frame: FramePacket
    context: AnalysisContext

@dataclass(frozen=True, slots=True)
class MotionFrame:
    meta: FrameMeta
    context_rev: int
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

@dataclass(frozen=True, slots=True)
class QualityEvent:
    meta: EventMeta
    rep_id: str
    assessment_profile_id: str
    stage: Literal["provisional", "final"]
    revision: int
    overall: Literal["pass", "fail", "unknown", "not_scored"]
    checks: tuple[CheckResult, ...]
    event_type: Literal["quality.updated"] = field(default="quality.updated", init=False)

@dataclass(frozen=True, slots=True)
class FeedbackEvent:
    meta: EventMeta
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
    event_type: Literal["feedback.requested"] = field(default="feedback.requested", init=False)

@dataclass(frozen=True, slots=True)
class FeedbackAck:
    meta: EventMeta
    feedback_id: str
    channel: Channel
    status: Literal["displayed", "started", "completed", "cancelled", "failed"]
    reason_code: str | None
    delivered_mono_ns: int
    event_type: Literal["feedback.delivery"] = field(default="feedback.delivery", init=False)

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
    context_rev: int
    set_id: str
    at_t_ms: int
    last_frame_id: int | None
    reason: Literal["pause", "switch_set", "stop", "tracking_gap", "source_lost"]

@dataclass(frozen=True, slots=True)
class SourceSpec:
    kind: Literal["camera", "file"]
    device_index: int | None = None
    file_path: str | None = None

@dataclass(frozen=True, slots=True)
class SessionConfig:
    schema_version: str
    session_id: str
    mode: Literal["live", "offline"]
    source: SourceSpec
    initial_set: SetContext
    record_enabled: bool
    recording_fps_num: int
    recording_fps_den: int
    output_relative_dir: str
    module_versions: dict[str, str]
    config_snapshot: dict[str, Any]
    config_hash: str

@dataclass(frozen=True, slots=True)
class ControlCommand:
    """start has ONLY start_config; switch_set has ONLY next_set."""
    schema_version: str
    command_id: str
    session_id: str
    expected_context_rev: int | None
    kind: Literal["start", "pause", "resume", "switch_set", "stop"]
    start_config: SessionConfig | None = None
    next_set: SetContext | None = None

@dataclass(frozen=True, slots=True)
class ControlAck:
    schema_version: str
    command_id: str
    session_id: str
    result: Literal["applied", "rejected", "failed"]
    context_rev: int | None
    effective_after_frame_id: int | None
    effective_t_ms: int | None
    reason_code: str | None

@dataclass(frozen=True, slots=True)
class SystemEvent:
    schema_version: str
    event_id: str
    session_id: str | None
    set_id: str | None
    context_rev: int | None
    source_t_ms: int | None
    emitted_mono_ns: int
    code: str
    severity: Literal["info", "warning", "error", "fatal"]
    recoverable: bool
    related_frame_id: int | None
    related_rep_id: str | None
    message: str
    event_type: Literal["system.status"] = field(default="system.status", init=False)

@dataclass(frozen=True, slots=True)
class RecordingIndexRow:
    recording_id: str
    video_frame_index: int
    video_pts_ms: int
    source_frame_id: int
    source_t_ms: int
    is_duplicate: bool

@dataclass(frozen=True, slots=True)
class RecordingManifest:
    recording_id: str
    session_id: str
    video_relative_path: str | None
    index_relative_path: str | None
    status: Literal["ready", "partial", "failed", "disabled"]
    encoded_frame_count: int
    reason_code: str | None = None

@dataclass(frozen=True, slots=True)
class PlaybackGap:
    """Missing original-media-time interval [start_ms, end_ms)."""
    start_ms: int
    end_ms: int

@dataclass(frozen=True, slots=True)
class PlaybackRange:
    """All requested_* and gaps use source media ms; video_* use encoded PTS ms.

    max_mapping_error_ms = maximum absolute source-media boundary deviation
    of the chosen indexed source frames (not decoder keyframe-seek error).
    """
    recording_id: str | None
    video_relative_path: str | None
    video_start_ms: int | None
    video_end_ms: int | None
    requested_start_ms: int
    requested_end_ms: int
    coverage_status: Literal["full", "partial", "unavailable"]
    max_mapping_error_ms: int | None
    gaps: tuple[PlaybackGap, ...]
    reason_code: str | None

@dataclass(frozen=True, slots=True)
class SetSummary:
    set_id: str
    exercise_id: ExerciseId
    assessment_profile_id: str
    attempt_count: int
    completed_count: int
    incomplete_count: int
    aborted_count: int
    open_count: int
    pass_count: int
    fail_count: int
    unknown_count: int
    pending_quality_count: int
    profile_pass_rate: float | None
    quality_decision_rate: float | None

@dataclass(frozen=True, slots=True)
class SessionSummary:
    schema_version: str
    session_id: str
    state: Literal["completed", "interrupted", "failed", "running", "paused"]
    started_at_utc: str
    ended_at_utc: str | None
    sets: tuple[SetSummary, ...]
    active_duration_ms: int
    paused_duration_ms: int
    recording_state: str
    data_completeness: Literal["complete", "partial", "unavailable"]
    module_versions: dict[str, str]
    config_hash: str

@dataclass(frozen=True, slots=True)
class CheckDefinition:
    check_id: str
    check_version: str
    exercise_id: ExerciseId
    applicable_views: tuple[str, ...]
    required_landmarks: tuple[int, ...]
    metric_definition: str
    unit: str
    pass_semantics: str
    fail_semantics: str
    unknown_conditions: tuple[str, ...]
    threshold_config: dict[str, float]

@dataclass(frozen=True, slots=True)
class AssessmentProfile:
    profile_id: str
    profile_version: str
    exercise_id: ExerciseId
    check_versions: dict[str, str]
    config_hash: str

@dataclass(frozen=True, slots=True)
class ReadResult:
    status: Literal["frame", "waiting", "eof", "failed"]
    frame: FramePacket | None
    reason_code: str | None = None

@dataclass(frozen=True, slots=True)
class SessionStateSnapshot:
    session_id: str | None
    state: Literal["idle", "preparing", "running", "paused", "stopping", "completed", "interrupted", "failed"]
    context_rev: int | None
    set_id: str | None

# Implementations live in A/B/C/D modules. These contracts only define signatures.
class FrameSource(Protocol):
    def open(self, spec: SourceSpec, session_id: str, media_origin_mono_ns: int) -> None: ...
    def read(self) -> ReadResult: ...
    def close(self) -> None: ...

class PoseEngine(Protocol):
    def process(self, frame: FramePacket) -> PoseFrame: ...
    def close(self) -> None: ...

class MotionEngine(Protocol):
    def reset(self, context: SetContext) -> None: ...
    def process(self, pose: PoseFrame, context: SetContext) -> MotionResult: ...
    def flush(self, boundary: Boundary, context: SetContext) -> tuple[RepEvent, ...]: ...

class CoachingEngine(Protocol):
    def reset(self, context: SetContext) -> None: ...
    def process(self, pose: PoseFrame, motion: MotionResult, context: SetContext) -> CoachingResult: ...
    def flush(self, rep_events: tuple[RepEvent, ...], boundary: Boundary, context: SetContext) -> CoachingResult: ...
    def on_feedback_ack(self, ack: FeedbackAck) -> None: ...

class Recorder(Protocol):
    def start(self, config: SessionConfig) -> None: ...
    def submit(self, frame: FramePacket) -> bool: ...  # accepted; NOT guaranteed encoded
    def close(self) -> RecordingManifest: ...
    def index_rows(self) -> tuple[RecordingIndexRow, ...]: ...  # actual encoded frames only

class SessionController(Protocol):
    def execute(self, command: ControlCommand) -> ControlAck: ...
    def snapshot(self) -> SessionStateSnapshot: ...
    def close(self) -> None: ...

class PlaybackResolver(Protocol):
    def resolve_interval(self, session_id: str, start_ms: int, end_ms: int) -> PlaybackRange: ...
