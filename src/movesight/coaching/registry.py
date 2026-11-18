"""Build the team's canonical registry and profiles from actual C settings.

The public profile stores definition versions; parameter snapshots are archived
separately rather than adding private fields to QualityEvent or CheckResult.
"""
from dataclasses import asdict, replace
from movesight.contracts.models import AssessmentProfile, CheckDefinition, SetContext
from movesight.contracts.validation import validate
from ._core.contracts.checks import CHECKS as _CHECKS, PROFILES, PROFILE_VERSIONS
from .config import CoachingConfig
from .version import VERSION
from ._core.rules.side_view import SHORTENING_FAIL, SHORTENING_LOAD, SHORTENING_PASS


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
        thresholds = {name: float(getattr(config.rules,name)) for name in (*common,*item.threshold_keys)}
        if key == "squat_depth" and config.rules.squat_depth_mode == "personal_excursion":
            for name in item.threshold_keys:
                thresholds.pop(name, None)
            item = replace(item, check_version="1.2.0", unit="ratio",
                metric_definition="Relative deficit of sustained hip-to-ankle excursion against confirmed same-person/camera references; extension measured at the completed cycle edges.",
                pass_semantics="Sustained excursion reaches the configured fraction of the personal reference.",
                fail_semantics="Observed turning excursion stays below the personal reference fraction; requires complete evidence.",
                unknown_conditions=item.unknown_conditions+("missing personal calibration or extension reference",))
            thresholds.update({name:float(getattr(config.rules,name)) for name in
                ("squat_depth_deficit_pass_max","squat_depth_deficit_fail_min")})
            if config.rules.squat_depth_reference_ratio is not None:
                thresholds['squat_depth_reference_ratio'] = config.rules.squat_depth_reference_ratio
        if key == "squat_knee_alignment" and config.rules.squat_knee_conservative_pass:
            item = replace(item, check_version="1.2.0",
                pass_semantics="Small inward displacement without a sustained unresolved deviation.")
            thresholds['squat_knee_conservative_pass'] = 1.0
        if config.rules.projection_observability_enabled and key in (
                "squat_depth","pushup_range","pushup_trunk_control","squat_symmetry") and not (
                (key=="squat_depth" and config.rules.squat_depth_mode=="personal_excursion") or
                (key=="squat_symmetry" and config.rules.squat_symmetry_mode=="bilateral_shortening")):
            item=replace(item,check_version="1.3.0",
                unknown_conditions=item.unknown_conditions+("unresolved projected angle segments",))
            thresholds['min_angle_segment_ratio']=config.rules.min_angle_segment_ratio
            thresholds['projection_observability_enabled']=1.0
        if key == "squat_symmetry" and config.rules.squat_symmetry_mode == "bilateral_shortening":
            item = replace(item, check_version="1.5.0", unit="ratio",
                metric_definition="Absolute difference of bilateral projected hip-to-ankle length fractions relative to sustained cycle-edge extension.",
                pass_semantics="Similar loaded shortening with a corroborating bilateral knee-angle verdict.",
                fail_semantics="Sustained unequal shortening with a corroborating bilateral knee-angle verdict.",
                unknown_conditions=item.unknown_conditions+("missing extension, loaded motion or stable frontal projection",
                                                          "projected knee-angle verdict missing or discordant"))
            thresholds.update(shortening_pass_max=SHORTENING_PASS, shortening_fail_min=SHORTENING_FAIL,
                              shortening_load_min=SHORTENING_LOAD)
            if config.rules.projection_observability_enabled:
                thresholds["min_angle_segment_ratio"] = config.rules.min_angle_segment_ratio
        if key == "pushup_trunk_control" and config.rules.pushup_trunk_max_shoulder_span_ratio is not None:
            item = replace(item, check_version="1.4.0",
                           unknown_conditions=item.unknown_conditions+("unresolved trunk view or missing far shoulder",))
            side_note = " Compare the two shoulders in pixels against the matching-side shoulder-to-hip length."
            thresholds["pushup_trunk_max_shoulder_span_ratio"] = config.rules.pushup_trunk_max_shoulder_span_ratio
        item = CheckDefinition(key, item.check_version, item.exercise_id, item.applicable_views,
            joints, item.metric_definition + side_note, item.unit, item.pass_semantics,
            item.fail_semantics, item.unknown_conditions,
            thresholds)
        validate(item)
        result[key] = item
    return result


def profile(context: SetContext, config: CoachingConfig, items=None) -> AssessmentProfile:
    items = definitions(config) if items is None else items
    result = AssessmentProfile(context.assessment_profile_id,
        max((PROFILE_VERSIONS[context.assessment_profile_id],
             *(items[key].check_version for key in context.required_check_ids)),
            key=lambda v:tuple(map(int,v.split('.')))), context.exercise_id,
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
