"""Reject malformed cross-module data before changing C's state."""
import math
from movesight.coaching._core.contracts.reference import PoseFrame, MotionResult, SetContext
from .config import PROFILES
from .errors import ContractError
from movesight.coaching._core.contracts.validation import validate


def require(ok: bool, code: str, message: str = "") -> None:
    if not ok:
        raise ContractError(code, message)


def integer(value, name: str, minimum: int = 0) -> None:
    require(type(value) is int and value >= minimum, "INVALID_NUMBER", name)


def finite(value, name: str, probability: bool = False) -> None:
    require(type(value) in (int, float) and math.isfinite(value), "INVALID_NUMBER", name)
    if probability:
        require(0 <= value <= 1, "INVALID_PROBABILITY", name)


def context_valid(ctx: SetContext) -> None:
    require(isinstance(ctx, SetContext), "INVALID_CONTEXT")
    require(bool(ctx.session_id) and bool(ctx.set_id) and bool(ctx.config_hash), "INVALID_CONTEXT")
    integer(ctx.context_rev, "context_rev")
    require(ctx.mode in ("live", "offline"), "INVALID_MODE")
    require(ctx.selection_mode in ("manual", "auto_confirmed"), "INVALID_SELECTION_MODE")
    require(ctx.assessment_profile_id in PROFILES, "UNSUPPORTED_PROFILE", ctx.assessment_profile_id)
    exercise, checks = PROFILES[ctx.assessment_profile_id]
    require(ctx.exercise_id == exercise, "PROFILE_EXERCISE_MISMATCH")
    require(type(ctx.required_check_ids) is tuple and ctx.required_check_ids == checks,
            "PROFILE_CHECKS_MISMATCH", "Use the registered, ordered required checks")


def pair_valid(pose: PoseFrame, motion: MotionResult, ctx: SetContext) -> None:
    require(isinstance(pose, PoseFrame) and isinstance(motion, MotionResult), "INVALID_INPUT_TYPE")
    state, meta = motion.state, pose.meta
    require(meta == state.meta, "FRAME_MISMATCH")
    require(meta.schema_version == "1.0.1", "UNSUPPORTED_SCHEMA")
    require((meta.session_id, pose.analysis.context_rev, state.set_id, state.exercise_id) ==
            (ctx.session_id, ctx.context_rev, ctx.set_id, ctx.exercise_id), "CONTEXT_MISMATCH")
    require(pose.analysis == state.analysis and pose.analysis.set_context == ctx, "CONTEXT_MISMATCH")
    for key in ("frame_id", "t_ms", "captured_mono_ns"):
        integer(getattr(meta, key), key)
    integer(meta.width, "width", 1)
    integer(meta.height, "height", 1)
    require(type(pose.landmarks) is tuple and len(pose.landmarks) == 33, "INVALID_LANDMARKS")
    require(pose.tracking_status in ("tracked", "low_quality", "no_person"), "INVALID_TRACKING_STATUS")
    require(pose.view in ("front", "left_side", "right_side", "oblique", "unknown"), "INVALID_VIEW")
    require(pose.view_source in ("manual", "estimated", "unknown"), "INVALID_VIEW_SOURCE")
    if pose.view_confidence is not None:
        finite(pose.view_confidence, "view_confidence", True)
    for point in pose.landmarks:
        if point is not None:
            for key in ("x", "y", "z"):
                finite(getattr(point, key), key)
            finite(point.visibility, "visibility", True)
            if point.presence is not None:
                finite(point.presence, "presence", True)
    if pose.tracking_status == "no_person":
        require(all(p is None for p in pose.landmarks), "INVALID_NO_PERSON")
        require(not state.can_count, "NO_PERSON_CANNOT_COUNT")
    require(state.phase in ("ready", "lowering", "turning", "rising", "unknown"), "INVALID_PHASE")
    require(type(state.can_count) is bool, "INVALID_COUNT_GATE")
    integer(state.completed_reps, "completed_reps")
    if state.phase_started_ms is not None:
        integer(state.phase_started_ms, "phase_started_ms")
        require(state.phase_started_ms <= meta.t_ms, "FUTURE_PHASE")
    require(state.candidate_exercise_id in (None, "squat", "pushup"), "INVALID_CANDIDATE")
    if state.candidate_confidence is not None:
        finite(state.candidate_confidence, "candidate_confidence", True)
    require(type(motion.rep_events) is tuple, "MUTABLE_EVENTS")
    validate(pose, context=ctx)
    validate(motion.state, context=ctx)
