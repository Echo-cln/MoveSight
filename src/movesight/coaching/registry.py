"""Build the team's canonical registry and profiles from actual C settings.

The public profile stores definition versions; parameter snapshots are archived
separately rather than adding private fields to QualityEvent or CheckResult.
"""
from dataclasses import asdict, replace
from movesight.contracts.models import AssessmentProfile, CheckDefinition, SetContext
from movesight.contracts.validation import validate
from ._core.contracts.checks import CHECKS as _CHECKS, PROFILES, PROFILE_VERSIONS
from .config import CoachingConfig, DEFAULT_KNEE_FAIL_FRACTION
from .version import VERSION
from ._core.rules.side_view import (
    EXPERT_THIGH_HEIGHT, INVERTED_SQUAT_MIN_PX, THIGH_EVIDENCE_GAP_MS,
    SHORTENING_FAIL, SHORTENING_LOAD, SHORTENING_PASS,
)
from ._core.rules.side_view import (FLOOR_EVIDENCE_GAP_MS, SAG_CAUTION_FRACTION, SAG_CAUTION_WINDOW_MS,
    SAG_WINDOW_MS, SHORT_EXCURSION_MAX_DEG, SHORT_EXCURSION_MIN_TURN_DEG)
from ._core.geometry import HIP_DROP_MIN_HORIZONTAL, HIP_DROP_MIN_ALONG, HIP_DROP_MAX_ALONG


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
        if key == "squat_depth" and config.rules.squat_depth_mode == "expert_thigh_height":
            item = replace(
                item,
                check_version="1.4.0",
                unit="ratio",
                metric_definition="Signed downward hip-to-knee image height divided by projected thigh length, after local median filtering on the observed side. Visible shoulder and ankle observations can reject an inverted skeleton.",
                pass_semantics="The visible thigh reaches the expert-calibrated height for a sustained window.",
                fail_semantics="The entire completed repetition stays above the calibrated height.",
                unknown_conditions=item.unknown_conditions
                + ("incomplete thigh observations, inverted skeleton or insufficient dwell",),
            )
            joints = (23, 24, 25, 26)
            thresholds = {
                name: float(getattr(config.rules, name))
                for name in (
                    "min_visibility",
                    "min_presence",
                    "min_view_confidence",
                    "min_valid_samples",
                )
            }
            thresholds.update(
                max_gap_ms=min(THIGH_EVIDENCE_GAP_MS, config.rules.max_gap_ms),
                min_valid_coverage=max(0.75, config.rules.min_valid_coverage),
                stable_window_ms=max(100, config.rules.stable_window_ms),
                min_reference_length_px=max(5.0, config.rules.min_reference_length_px),
                expert_vertical_thigh_fraction=EXPERT_THIGH_HEIGHT,
                median_radius_frames=2.0,
                inversion_min_vertical_px=float(INVERTED_SQUAT_MIN_PX),
            )
        if key == "squat_knee_alignment" and config.rules.squat_knee_conservative_pass:
            item = replace(item, check_version="1.2.0",
                pass_semantics="Small inward displacement without a sustained unresolved deviation.")
            thresholds['squat_knee_conservative_pass'] = 1.0
        if config.rules.projection_observability_enabled and key in (
                "squat_depth","pushup_range","pushup_trunk_control","squat_symmetry") and not (
                (key=="squat_depth" and config.rules.squat_depth_mode in ("personal_excursion","expert_thigh_height")) or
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
        if key == "pushup_trunk_control" and config.rules.pushup_trunk_sag_min_ratio is not None:
            item = replace(item, check_version="1.5.0",
                metric_definition=item.metric_definition+" Also measures signed downward hip displacement divided by shoulder-ankle length.",
                fail_semantics=item.fail_semantics+" A sustained downward displacement can also flag a deviation.")
            thresholds.update(pushup_trunk_sag_min_ratio=config.rules.pushup_trunk_sag_min_ratio,
                sag_window_ms=SAG_WINDOW_MS, floor_evidence_gap_ms=FLOOR_EVIDENCE_GAP_MS,
                min_horizontal_fraction=HIP_DROP_MIN_HORIZONTAL, min_longitudinal_fraction=HIP_DROP_MIN_ALONG,
                max_longitudinal_fraction=HIP_DROP_MAX_ALONG)
            if config.rules.pushup_floor_caution_enabled:
                item = replace(item, check_version="1.6.0",
                    unknown_conditions=item.unknown_conditions+("sustained smaller downward displacement",))
                thresholds.update(caution_fraction=SAG_CAUTION_FRACTION,caution_window_ms=SAG_CAUTION_WINDOW_MS)
        if key == "pushup_range" and config.rules.pushup_floor_caution_enabled:
            item = replace(item, check_version="1.4.0",
                metric_definition=item.metric_definition+" Also measures whole-cycle elbow excursion in degrees.",
                fail_semantics=item.fail_semantics+" A complete short excursion with an open turning elbow can resolve a borderline repetition.")
            thresholds.update(short_excursion_max_deg=SHORT_EXCURSION_MAX_DEG,short_excursion_min_turn_deg=SHORT_EXCURSION_MIN_TURN_DEG,
                              floor_evidence_gap_ms=FLOOR_EVIDENCE_GAP_MS)
        if key == "pushup_range" and config.rules.pushup_range_conflict_travel_ratio is not None:
            item = replace(item, check_version="1.5.0",
                metric_definition=item.metric_definition+" Measures shoulder descent and ascent relative to the wrist in projected arm lengths.",
                unknown_conditions=item.unknown_conditions+("large shoulder travel conflicts with shallow elbow evidence",))
            thresholds.update(pushup_range_conflict_travel_ratio=config.rules.pushup_range_conflict_travel_ratio,
                              floor_evidence_gap_ms=FLOOR_EVIDENCE_GAP_MS)
        if key == "pushup_range" and config.rules.pushup_range_grouped_supplement:
            joints = tuple(sorted({*joints, 27, 28}))
            item = replace(item, check_version="1.6.0",
                metric_definition=item.metric_definition+" On an unresolved complete floor repetition, estimates range from an observed shoulder, elbow and ankle across three phases. Adds elbow excursion when the wrist is visible.",
                unknown_conditions=item.unknown_conditions+("incomplete phase or unsupported same-side arm travel",))
            thresholds.update(floor_supplement_log_odds_boundary=0., floor_evidence_gap_ms=100.,
                              minimum_shoulder_excursion_in_upper_arms=.05)
        if key == "pushup_trunk_control" and config.rules.pushup_trunk_grouped_supplement:
            item = replace(item, check_version="1.7.0",
                metric_definition=item.metric_definition+" When the completed cycle is unresolved, compare same-side hip offset and hip rise relative to the shoulder in three observed phases.",
                unknown_conditions=item.unknown_conditions+("insufficient phase observations or low trunk class probability",))
            thresholds.update(trunk_class_min_probability=.5, floor_evidence_gap_ms=100.)
            if config.rules.pushup_trunk_phase_correction:
                item = replace(item, check_version="1.8.0",
                    metric_definition=item.metric_definition+" For an unresolved downward hip offset, measure a same-side posture at the time midpoint of each phase. The median error probability can trigger a general alignment correction.",
                    unknown_conditions=item.unknown_conditions+("missing observable phase midpoint or insufficient correction probability",))
                thresholds.update(trunk_phase_min_error_probability=.5)
                if config.rules.pushup_trunk_chain_agreement:
                    from ._core.rules.floor_chain import MODELS, MIN_PROBABILITY, SUPPORT_MS
                    joints = tuple(sorted({*joints, 7, 8, 25, 26, 29, 30}))
                    item = replace(item, check_version="1.9.0",
                        metric_definition=item.metric_definition+" On a completed side-view floor push-up, compare image-plane and relative-depth posture, sustained signed hip offset, and same-frame agreement between shoulder-to-ankle and ear-to-heel estimates.",
                        fail_semantics=item.fail_semantics+" A supported final posture correction emits its contributing metric and interval.",
                        unknown_conditions=item.unknown_conditions+("native depth, coverage or continuity insufficient for an additional alignment cue",))
                    pike, sag = MODELS["offset"]
                    thresholds.update(trunk_chain_min_probability=MIN_PROBABILITY,
                        trunk_chain_support_ms=float(SUPPORT_MS), trunk_depth_pike_limit=pike,
                        trunk_depth_sag_limit=sag, trunk_chain_min_coverage=.75,
                        trunk_whole_min_coverage=.60, trunk_chain_max_observed_gap_ms=200.)
        if key == "squat_knee_alignment" and config.rules.squat_knee_reference is not None:
            ref = config.rules.squat_knee_reference
            version = "1.4.0" if ref.fail_fraction == DEFAULT_KNEE_FAIL_FRACTION else "1.5.0"
            item = replace(item, check_version=version, unit="ratio",
                metric_definition="Bottom knee spacing divided by ankle spacing on five consecutive frontal frames at 30 Hz, compared with two earlier confirmed repetitions.",
                pass_semantics="Within 90% to 125% of both references.", fail_semantics=f"At most {100 * ref.fail_fraction:g}% of each confirmed spacing.",
                unknown_conditions=("references disagree", "scope or timing differs", "insufficient observation", "between decision bands"))
            thresholds = {name: float(getattr(config.rules, name)) for name in
                          ("min_visibility", "min_presence", "min_view_confidence", "min_valid_coverage", "min_reference_length_px", "min_hip_width_ratio")}
            thresholds.update(first_spacing=ref.first_spacing, second_spacing=ref.second_spacing, reference_spread_max=.15,
                              pass_min=.90, pass_max=1.25, fail_max=ref.fail_fraction, minimum_coverage=.75,
                              minimum_frame_interval_ms=25.,maximum_frame_interval_ms=42., minimum_hip_excursion_ratio=.05)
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
