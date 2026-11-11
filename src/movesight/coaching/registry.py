"""Build the team's canonical registry and profiles from actual C settings.

The public profile stores definition versions; parameter snapshots are archived
separately rather than adding private fields to QualityEvent or CheckResult.
"""
from dataclasses import asdict
from movesight.contracts.models import AssessmentProfile, CheckDefinition, SetContext
from movesight.contracts.validation import validate
from ._core.contracts.checks import CHECKS as _CHECKS, PROFILES, PROFILE_VERSIONS
from .config import CoachingConfig
from .version import VERSION


def definitions(config: CoachingConfig) -> dict[str, CheckDefinition]:
    result = {}
    common = ("min_visibility", "min_presence", "min_view_confidence", "min_valid_samples",
              "min_valid_coverage", "max_gap_ms", "stable_window_ms", "baseline_window_ms",
              "min_reference_length_px", "min_hip_width_ratio")
    for key, item in _CHECKS.items():
        # The flat public list is a union; the metric definition states that a
        # side-view check uses the corresponding side only, not both at once.
        joints = tuple(sorted({j for group in item.required_landmarks for j in group}))
        side_note = " For side views use the matching-side joint group only." if len(item.required_landmarks) > 1 else ""
        item = CheckDefinition(key, item.check_version, item.exercise_id, item.applicable_views,
            joints, item.metric_definition + side_note, item.unit, item.pass_semantics,
            item.fail_semantics, item.unknown_conditions,
            {name: float(getattr(config.rules, name)) for name in (*common, *item.threshold_keys)})
        validate(item)
        result[key] = item
    return result


def profile(context: SetContext, config: CoachingConfig, items=None) -> AssessmentProfile:
    items = definitions(config) if items is None else items
    result = AssessmentProfile(context.assessment_profile_id,
        PROFILE_VERSIONS[context.assessment_profile_id], context.exercise_id,
        {key: items[key].check_version for key in context.required_check_ids}, context.config_hash)
    validate(result)
    return result


def snapshot(config: CoachingConfig, context: SetContext | None = None) -> dict:
    return {"coaching_version": VERSION, "wire_schema": "2.0.0",
        "coaching_config_hash": config.digest(), "coaching_config": config.to_dict(),
        "checks": {key: asdict(item) for key, item in definitions(config).items()},
        "profile": asdict(profile(context, config)) if context is not None else None,
        "session_config_hash": context.config_hash if context is not None else None,
        "validation_status": "experimental; see per-check real-data evidence before production use"}
