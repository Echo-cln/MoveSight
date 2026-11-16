"""Explicit boundary between canonical public DTOs and tested private state.

Only this module translates the private core's historic shape. Private shapes
never cross the C API or appear in current JSONL exports. Do not use this as a
silent converter for old wire recordings: the public CLI rejects old schemas.
"""
from dataclasses import fields, is_dataclass
from movesight.contracts import models as public
from movesight.contracts.validation import ContractError as PublicError
from ._core.contracts import reference as private
from ._core.contracts.checks import CHECKS, PROFILE_VERSIONS
from ._core.errors import ContractError as CoreError
from .errors import ContractError


def require_public(value, cls):
    if type(value) is not cls:
        raise ContractError("INVALID_INPUT_TYPE", f"Expected canonical {cls.__name__}")


def to_core(value, context=None, config=None):
    if isinstance(value, tuple):
        return tuple(to_core(v, context, config) for v in value)
    if not is_dataclass(value):
        return value
    cls = getattr(private, type(value).__name__)
    kwargs = {f.name: to_core(getattr(value, f.name), context, config)
              for f in fields(cls) if f.init and hasattr(value, f.name)}
    if cls in (private.FrameMeta, private.EventMeta):
        if value.schema_version != public.SCHEMA_VERSION:
            raise ContractError("UNSUPPORTED_SCHEMA", "C accepts schema 2.0.0 only")
        kwargs["schema_version"] = "1.0.1"  # private representation only
    if cls in (private.PoseFrame, private.MotionFrame):
        kwargs["analysis"] = private.AnalysisContext(to_core(context))
    if cls is private.CheckResult:
        if value.check_id not in CHECKS:
            raise ContractError("UNSUPPORTED_CHECK",value.check_id)
        kwargs["check_version"] = CHECKS[value.check_id].check_version
    if cls is private.QualityEvent:
        if value.assessment_profile_id not in PROFILE_VERSIONS:
            raise ContractError("UNSUPPORTED_PROFILE",value.assessment_profile_id)
        kwargs.update(assessment_profile_version=PROFILE_VERSIONS[value.assessment_profile_id],
                      config_hash=context.config_hash, coaching_config_hash=config.digest())
    return cls(**kwargs)


def to_public(value):
    if isinstance(value, tuple):
        return tuple(to_public(v) for v in value)
    if not is_dataclass(value):
        return value
    cls = getattr(public, type(value).__name__)
    kwargs = {f.name: to_public(getattr(value, f.name)) for f in fields(cls)
              if f.init and hasattr(value, f.name)}
    if cls in (public.FrameMeta, public.EventMeta):
        kwargs["schema_version"] = public.SCHEMA_VERSION
    if cls is public.MotionFrame:
        kwargs["context_rev"] = value.analysis.context_rev
    return cls(**kwargs)


def invoke(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except CoreError as exc:
        raise ContractError(exc.code, str(exc)) from exc
