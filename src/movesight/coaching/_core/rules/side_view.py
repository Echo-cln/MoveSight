"""Six versioned experimental projection rules with shared observation gates.

The default configuration returns unknown. Opt-in modes use the evidence
and thresholds in their versioned definitions. Depth and range require
a completed repetition; trunk alignment can flag a sustained local error.
"""
from collections import Counter
from dataclasses import dataclass, replace
from itertools import groupby, pairwise
from math import isfinite, atan2, degrees, hypot
from statistics import median
from typing import Callable, Sequence

from movesight.coaching._core.contracts.reference import (
    CheckResult, Metric, MotionFrame, PoseFrame, RepEvent, SetContext,
)
from movesight.coaching._core.config import RuleSettings
from movesight.coaching._core.geometry import (
    frontal_leg_spans, landmark_angle_degrees, pixel_point, projected_angle_observable, projected_hip_drop,
    shoulder_span_to_torso,
)
from movesight.coaching._core.contracts.checks import CHECKS
from .floor_motion import shoulder_travel
from .floor_phase_trunk import correct as correct_floor_phase_trunk
from .floor_range import supplement as supplement_floor_range
from .floor_chain import supplement as supplement_floor_chain
from .floor_trunk import supplement as supplement_floor_trunk
from .personal_knee import evaluate as evaluate_personal_knee

Sample = tuple[PoseFrame, MotionFrame]
EXPERT_THIGH_HEIGHT = 0.15
THIGH_EVIDENCE_GAP_MS = 100
INVERTED_SQUAT_MIN_PX = 5
SAG_WINDOW_MS = 200
FLOOR_EVIDENCE_GAP_MS = 100
SAG_CAUTION_FRACTION = .5
SAG_CAUTION_WINDOW_MS = 100
SHORT_EXCURSION_MAX_DEG = 30
SHORT_EXCURSION_MIN_TURN_DEG = 110
_JOINTS = {
    "squat_depth": {"left_side": (23, 25, 27), "right_side": (24, 26, 28)},
    "pushup_range": {"left_side": (11, 13, 15), "right_side": (12, 14, 16)},
    "pushup_trunk_control": {"left_side": (11, 23, 27), "right_side": (12, 24, 28)},
    "squat_torso_control": {"left_side": (11, 23), "right_side": (12, 24)},
    "squat_knee_alignment": {"front": (23,24,25,26,27,28)},
    "squat_symmetry": {"front": (23,24,25,26,27,28)},
}
_EXERCISES = {key: value.exercise_id for key,value in CHECKS.items()}


@dataclass(frozen=True, slots=True)
class _Observation:
    index: int
    t_ms: int
    phase: str
    angle: float | None
    reason: str | None
    joints: tuple[int, ...]
    confidence: float | None
    trunk_span_ratio: float | None = None
    leg_spans: tuple[float, float] | None = None
    hip_drop: float | None = None


def _bounds(rep: RepEvent, samples: Sequence[Sample]) -> tuple[int, int]:
    if rep.end_ms is not None:
        return rep.start_ms, max(rep.start_ms, rep.end_ms)
    end = max((pose.meta.t_ms + 1 for pose, _ in samples), default=rep.start_ms)
    return rep.start_ms, max(rep.start_ms, end)


def _unknown(check_id: str, start: int, end: int, reason: str,
             metrics: tuple[Metric, ...] = ()) -> CheckResult:
    return CheckResult(check_id, "unknown", reason, start, end, None, None, metrics)


def _observe(index: int, pose: PoseFrame, motion: MotionFrame, check_id: str,
             settings: RuleSettings) -> _Observation:
    def invalid(reason: str, joints: tuple[int, ...] = ()) -> _Observation:
        return _Observation(index, pose.meta.t_ms, motion.phase, None, reason, joints, None)

    if pose.tracking_status == "no_person":
        return invalid("NO_PERSON")
    if pose.view not in _JOINTS[check_id] or pose.view_source == "unknown":
        return invalid("UNSUPPORTED_VIEW")
    if pose.view_source == "estimated":
        score = pose.view_confidence
        if score is None or not isfinite(score) or not settings.min_view_confidence <= score <= 1:
            return invalid("UNCERTAIN_VIEW")
    joints = _JOINTS[check_id][pose.view]
    thigh_height = check_id == "squat_depth" and settings.squat_depth_mode == "expert_thigh_height"
    if thigh_height:
        joints = joints[:2]
    points = tuple(pose.landmarks[i] for i in joints)
    limit = settings.pushup_trunk_max_shoulder_span_ratio if check_id == "pushup_trunk_control" else None
    required = points
    ratio = None
    if limit is not None:
        far_shoulder = pose.landmarks[12 if pose.view == "left_side" else 11]
        required = (*points, far_shoulder)
    if any(p is None for p in required):
        return invalid("LOW_VISIBILITY", joints)
    for point in required:
        if not all(isfinite(v) for v in (point.x, point.y, point.z, point.visibility)):
            return invalid("NONFINITE_LANDMARK", joints)
        if not (0 <= point.x <= 1 and 0 <= point.y <= 1):
            return invalid("JOINT_OUT_OF_FRAME", joints)
        if not settings.min_visibility <= point.visibility <= 1:
            return invalid("LOW_VISIBILITY", joints)
        if point.presence is not None and (
            not isfinite(point.presence) or not settings.min_presence <= point.presence <= 1
        ):
            return invalid("LOW_PRESENCE", joints)
    width,height=pose.meta.width,pose.meta.height
    if limit is not None:
        ratio = shoulder_span_to_torso(
            pixel_point(points[0], width, height), pixel_point(far_shoulder, width, height),
            pixel_point(points[1], width, height), settings.min_reference_length_px)
        if ratio is None or ratio >= limit:
            return replace(invalid("UNRESOLVED_TRUNK_PROJECTION", joints), trunk_span_ratio=ratio)
    shortening = check_id == "squat_symmetry" and settings.squat_symmetry_mode == "bilateral_shortening"
    if settings.projection_observability_enabled and not shortening and not thigh_height and not (
            check_id=="squat_depth" and settings.squat_depth_mode=="personal_excursion"):
        groups=(points[:],) if check_id in ("squat_depth","pushup_range","pushup_trunk_control") else (
            ((points[0],points[2],points[4]),(points[1],points[3],points[5]))
            if check_id=="squat_symmetry" else ())
        if any(not projected_angle_observable(*(pixel_point(p,width,height) for p in group),
                min_length=settings.min_reference_length_px,min_ratio=settings.min_angle_segment_ratio)
               for group in groups):
            return invalid("UNRESOLVED_PROJECTED_SEGMENT",joints)
    spans = None
    if thigh_height:
        hip, knee = points
        side = int(pose.view == "right_side")
        shoulder, ankle = (pose.landmarks[j + side] for j in (11, 27))
        corroborated = all(
            p is not None and 0 <= p.x <= 1 and 0 <= p.y <= 1
            and settings.min_visibility <= p.visibility <= 1
            and (p.presence is None or settings.min_presence <= p.presence <= 1)
            for p in (shoulder, ankle)
        )
        if (corroborated and (shoulder.y - hip.y) * height >= INVERTED_SQUAT_MIN_PX
                and (knee.y - ankle.y) * height >= INVERTED_SQUAT_MIN_PX):
            return invalid("INVERTED_SQUAT_PROJECTION", joints)
        dx, dy = (knee.x - hip.x) * width, (knee.y - hip.y) * height
        length = hypot(dx, dy)
        value = dy / length if length >= max(5.0, settings.min_reference_length_px) else None
    elif shortening:
        lengths = frontal_leg_spans(tuple(pixel_point(p, width, height) for p in points),
                                    settings.min_reference_length_px,
                                    max(settings.min_reference_length_px, settings.min_hip_width_ratio*width))
        if lengths is None:
            return invalid("DEGENERATE_FRONTAL_REFERENCE", joints)
        spans = tuple(value / height for value in lengths)
        value = None  # The completed cycle supplies the two standing references.
    elif check_id == "squat_torso_control":
        shoulder,hip=points
        dx,dy=(shoulder.x-hip.x)*width,(shoulder.y-hip.y)*height
        value=degrees(atan2(dx,-dy)) if hypot(dx,dy) >= settings.min_reference_length_px else None
    elif check_id in ("squat_knee_alignment","squat_symmetry"):
        lh,rh,lk,rk,la,ra=points
        hip_width=abs(rh.x-lh.x)*width
        # Frontal projection must have a usable lateral reference and legs
        # ordered consistently. A crossed/occluded reference is unobservable.
        if hip_width < max(settings.min_reference_length_px, settings.min_hip_width_ratio*width) or (rh.x-lh.x)*(ra.x-la.x) <= 0:
            return invalid("DEGENERATE_FRONTAL_REFERENCE", joints)
        if check_id == "squat_symmetry":
            left=landmark_angle_degrees(lh,lk,la,width,height)
            right=landmark_angle_degrees(rh,rk,ra,width,height)
            value=None if left is None or right is None else abs(left-right)
        else:
            inward=[]
            sign=1 if rh.x>lh.x else -1
            for hip,knee,ankle,direction in ((lh,lk,la,sign),(rh,rk,ra,-sign)):
                span=ankle.y-hip.y
                if span*height < settings.min_reference_length_px or not hip.y <= knee.y <= ankle.y:
                    return invalid("DEGENERATE_FRONTAL_REFERENCE",joints)
                alpha=(knee.y-hip.y)/span
                expected=hip.x+alpha*(ankle.x-hip.x)
                inward.append(direction*(knee.x-expected)*width/hip_width)
            value=max(0.0,*inward)
    else:
        value = landmark_angle_degrees(*points, width, height)
    if value is None and spans is None:
        return invalid("DEGENERATE_GEOMETRY", joints)
    # Unknown presence is not replaced with confidence=1. Visibility can still
    # provide a usable measurement, but there is no combined confidence claim.
    confidence = None if any(p.presence is None for p in required) else min(
        min(p.visibility, p.presence) for p in required
    )
    drop = None
    if check_id == "pushup_trunk_control" and settings.pushup_trunk_sag_min_ratio is not None:
        drop = projected_hip_drop(*(pixel_point(p, width, height) for p in points), settings.min_reference_length_px)
    return _Observation(index, pose.meta.t_ms, motion.phase, value, None, joints, confidence, ratio, spans, drop)


def _stable(rows: Sequence[_Observation], predicate: Callable[[float], bool],
            settings: RuleSettings, *, min_ms: int = 0, max_gap_ms: int | None = None) -> tuple[_Observation, ...]:
    run: list[_Observation] = []
    gap_limit = settings.max_gap_ms if max_gap_ms is None else min(settings.max_gap_ms, max_gap_ms)
    for row in rows:
        if row.angle is None or not predicate(row.angle):
            run = []
            continue
        if run and (row.index != run[-1].index + 1 or
                    row.t_ms - run[-1].t_ms > gap_limit):
            run = []
        run.append(row)
        if len(run) >= settings.min_valid_samples and (
            run[-1].t_ms - run[0].t_ms >= max(min_ms, settings.stable_window_ms)
        ):
            return tuple(run)
    return ()


def _reason(rows: Sequence[_Observation]) -> str:
    reasons = Counter(row.reason for row in rows if row.reason)
    return reasons.most_common(1)[0][0] if reasons else "INSUFFICIENT_WINDOW"


def _metrics(check_id: str, rows: Sequence[_Observation],
             window: Sequence[_Observation] = (), *, unit=None, feature=None) -> tuple[Metric, ...]:
    valid = [row for row in rows if row.angle is not None]
    joints = valid[0].joints if valid else ()
    unit = unit or CHECKS[check_id].unit
    feature = feature or ("angle_2d" if check_id in ("squat_depth","pushup_range","pushup_trunk_control") else "feature_2d")
    metrics = (
        Metric(f"{check_id}_minimum_{feature}", min((r.angle for r in valid), default=None), unit, joints),
        Metric(f"{check_id}_maximum_{feature}", max((r.angle for r in valid), default=None), unit, joints),
        Metric("valid_sample_coverage", len(valid) / len(rows) if rows else 0.0, "ratio", ()),
        Metric("valid_sample_count", float(len(valid)), "count", ()),
        Metric("stable_evidence_duration", float(window[-1].t_ms - window[0].t_ms)
               if window else None, "ms", joints),
    )
    if check_id == "pushup_trunk_control":
        measured = [r for r in rows if r.trunk_span_ratio is not None]
        if measured:
            hip = measured[0].joints[1]
            metrics += (Metric("maximum_projected_shoulder_span_to_near_torso",
                               max(r.trunk_span_ratio for r in measured), "ratio", (11, 12, hip)),)
    return metrics


def _sustained_extreme(rows, settings, *, mode):
    """Best threshold supported by a complete contiguous stability window."""
    values = []
    for first in range(len(rows)):
        window = []
        for row in rows[first:]:
            if row.angle is None or (window and (row.index != window[-1].index+1
                    or row.t_ms-window[-1].t_ms > settings.max_gap_ms)):
                break
            window.append(row)
            if len(window) >= settings.min_valid_samples and row.t_ms-window[0].t_ms >= settings.stable_window_ms:
                values.append(min(r.angle for r in window) if mode == "max" else max(r.angle for r in window))
                break
    return (max(values) if mode == "max" else min(values)) if values else None


SHORTENING_PASS, SHORTENING_FAIL, SHORTENING_LOAD = .04, .09, .10


def _confirm_shortening(result, angle_verdict):
    if result.verdict == "unknown" or result.verdict == angle_verdict:
        return result
    reason = "INSUFFICIENT_ANGLE_CONFIRMATION" if angle_verdict == "unknown" else "FRONTAL_FEATURES_DISAGREE"
    return replace(result, verdict="unknown", reason_code=reason, confidence=None, severity=None)


def _shortening_check(rows, start, end, settings):
    """Compare projected leg shortening during loading using same-cycle standing evidence."""
    check = "squat_symmetry"
    seen = [r for r in rows if r.leg_spans is not None]
    metrics = (Metric("bilateral_leg_observation_coverage", len(seen)/len(rows) if rows else 0., "ratio", ()),)
    if len(seen) < settings.min_valid_samples or len(seen)/len(rows) < settings.min_valid_coverage:
        return _unknown(check, start, end, _reason(rows), metrics)
    times = [start, *[r.t_ms for r in seen], end]
    if max(b-a for a,b in zip(times,times[1:])) > settings.max_gap_ms:
        return _unknown(check, start, end, "TRACKING_GAP", metrics)
    edge_width = (end-start)*.2
    edges = ([r for r in rows if r.t_ms < start+edge_width], [r for r in rows if r.t_ms >= end-edge_width])
    references = []
    for side in (0, 1):
        maxima = []
        for edge in edges:
            lengths = [replace(r, angle=r.leg_spans[side] if r.leg_spans is not None else None) for r in edge]
            maximum = _sustained_extreme(lengths, settings, mode="max")
            if maximum is None or maximum <= 0:
                return _unknown(check, start, end, "INSUFFICIENT_EXTENSION_REFERENCE", metrics)
            maxima.append(maximum)
        references.append(max(maxima))
    loaded = []
    for r in rows:
        gap = None
        if r.leg_spans is not None:
            left, right = (v/ref for v,ref in zip(r.leg_spans, references))
            if min(left,right) <= 1-SHORTENING_LOAD:
                gap = abs(left-right)
        loaded.append(replace(r, angle=gap))
    positions = [i for i,r in enumerate(loaded) if r.angle is not None]
    if not positions:
        return _unknown(check, start, end, "INSUFFICIENT_LOADED_EVIDENCE", metrics)
    region = loaded[positions[0]:positions[-1]+1]
    valid = [r for r in region if r.angle is not None]
    metrics += (Metric("loaded_sample_coverage", len(valid)/len(region), "ratio", ()),
                Metric("maximum_bilateral_shortening_difference", max(r.angle for r in valid), "ratio", valid[0].joints))
    if len(valid)/len(region) < settings.min_valid_coverage or not _stable(region, lambda _: True, settings):
        return _unknown(check, start, end, "INSUFFICIENT_LOADED_EVIDENCE", metrics)
    bad = _stable(region, lambda v: v >= SHORTENING_FAIL, settings)
    if bad:
        verdict, window, reason, severity = "fail", bad, "EXPERIMENTAL_PROJECTION_DEVIATION", "medium"
    else:
        good = _stable(region, lambda v: v <= SHORTENING_PASS, settings)
        if not good or sum(r.angle <= SHORTENING_PASS for r in valid)/len(valid) < settings.min_valid_coverage or (
                _stable(region, lambda v: v > SHORTENING_PASS, settings)):
            return _unknown(check, start, end, "BORDERLINE_OR_UNSTABLE_EVIDENCE", metrics)
        if max(b-a for a,b in zip(times,times[1:])) > settings.stable_window_ms:
            return _unknown(check, start, end, "OBSERVATION_WINDOW_UNOBSERVED", metrics)
        verdict, window, reason, severity = "pass", good, None, None
    confidence = None if any(r.confidence is None for r in window) else min(r.confidence for r in window)
    return CheckResult(check, verdict, reason, window[0].t_ms, min(end,window[-1].t_ms+1), confidence,
                       severity, metrics + (Metric("stable_evidence_duration", window[-1].t_ms-window[0].t_ms, "ms", window[0].joints),))


def _relative_depth_rows(rows, selected, settings):
    if any(value is None for value in (settings.squat_depth_reference_ratio,
            settings.squat_depth_reference_id, settings.squat_depth_reference_view,
            settings.squat_depth_reference_aspect_ratio)):
        return (), (), "PERSONAL_DEPTH_REFERENCE_REQUIRED"
    if any(pose.view != settings.squat_depth_reference_view or
           abs(pose.meta.width/pose.meta.height-settings.squat_depth_reference_aspect_ratio) > 1e-6
           for pose, _ in selected):
        return (), (), "PERSONAL_DEPTH_REFERENCE_MISMATCH"
    spans = []
    for row, (pose, _) in zip(rows, selected):
        value = None
        if row.angle is not None:
            hip, _, ankle = (pose.landmarks[j] for j in row.joints)
            # Image-height units keep a mid-stream resolution change from
            # masquerading as body excursion. Aspect ratio is checked above.
            value = hypot((hip.x-ankle.x)*pose.meta.width/pose.meta.height, hip.y-ankle.y)
        spans.append(replace(row, angle=value))
    # Only the beginning/end of a completed cycle may establish extension.
    # It need not be the first frame; neither a missing interval nor a single
    # tracking spike supplies a reference.
    edge = max(settings.min_valid_samples+1, int(len(spans)*.2))
    edge_spans = [replace(row,angle=None) if row.phase in ("turning","unknown") else row for row in spans]
    candidates = [_sustained_extreme(edge_spans[:edge],settings,mode="max"),
                  _sustained_extreme(edge_spans[-edge:],settings,mode="max")]
    extension = max((v for v in candidates if v is not None),default=None)
    if extension is None or extension*min(p.meta.height for p,_ in selected) < settings.min_reference_length_px:
        return (), (), "INSUFFICIENT_EXTENSION_REFERENCE"
    reference = settings.squat_depth_reference_ratio
    transformed = [replace(row, angle=1-max(0,1-row.angle/extension)/reference)
                   if row.angle is not None else row for row in spans]
    extra = (Metric("personal_depth_reference_excursion",reference,"ratio",()),
             Metric("observed_extension_reference_image_height",extension,"ratio",spans[0].joints))
    return transformed, extra, None


def _expert_thigh_result(rows, selected, rep, start, end, settings):
    check = "squat_depth"
    valid = [row for row in rows if row.angle is not None]
    if len(valid) < settings.min_valid_samples or len(valid) / len(rows) < max(
        0.75, settings.min_valid_coverage
    ):
        return _unknown(check, start, end, _reason(rows))
    times = [start, *(row.t_ms for row in valid), end]
    if max(b - a for a, b in pairwise(times)) > min(
        THIGH_EVIDENCE_GAP_MS, settings.max_gap_ms
    ):
        return _unknown(check, start, end, "TRACKING_GAP")
    if len({p.meta.width / p.meta.height for p, _ in selected}) != 1:
        return _unknown(check, start, end, "VIEW_GEOMETRY_CHANGED")
    # Index by original camera frame so an omitted observation breaks both
    # filtering and dwell time just as an explicit missing landmark does.
    raw = [
        replace(row, index=pose.meta.frame_id)
        for row, (pose, _) in zip(rows, selected, strict=True)
    ]
    if any(b.index <= a.index for a, b in pairwise(raw)):
        return _unknown(check, start, end, "TRACKING_GAP")
    smoothed = []
    for _, group in groupby(
        enumerate(raw),
        key=lambda indexed: (
            indexed[1].angle is not None,
            indexed[1].index - indexed[0],
        ),
    ):
        run = [row for _, row in group]
        if run[0].angle is None:
            smoothed.extend(run)
            continue
        for i, row in enumerate(run):
            local = run[max(0, i - 2) : i + 3]
            smoothed.append(replace(row, angle=median(q.angle for q in local)))
    passing = _stable(
        smoothed,
        lambda h: h <= EXPERT_THIGH_HEIGHT,
        settings,
        min_ms=100,
        max_gap_ms=THIGH_EVIDENCE_GAP_MS,
    )
    measured = _metrics(
        check, smoothed, passing, unit="ratio", feature="vertical_thigh_fraction"
    )

    def confidence(observations):
        return (
            min(r.confidence for r in observations)
            if all(r.confidence is not None for r in observations)
            else None
        )

    if passing:
        return CheckResult(
            check,
            "pass",
            None,
            passing[0].t_ms,
            min(end, passing[-1].t_ms + 1),
            confidence(passing),
            None,
            measured,
        )
    complete = (
        len(valid) == len(smoothed)
        and raw[0].index == rep.start_frame_id
        and rep.end_frame_id == raw[-1].index + 1
        and raw[-1].index - raw[0].index + 1 == len(raw)
    )
    if (
        complete
        and valid[-1].t_ms - valid[0].t_ms >= max(100, settings.stable_window_ms)
        and all(row.angle > EXPERT_THIGH_HEIGHT for row in smoothed)
    ):
        return CheckResult(
            check,
            "fail",
            "EXPERIMENTAL_SHALLOW_THIGH_HEIGHT",
            start,
            end,
            confidence(valid),
            "medium",
            measured,
        )
    return _unknown(check, start, end, "BORDERLINE_OR_UNSTABLE_EVIDENCE", measured)


def _evaluate(check_id: str, samples: Sequence[Sample], rep: RepEvent,
              context: SetContext, settings: RuleSettings, final: bool) -> CheckResult:
    start, end = _bounds(rep, samples)
    if check_id not in _JOINTS:
        return _unknown(check_id, start, end, "RULE_NOT_IMPLEMENTED")
    if context.exercise_id != _EXERCISES[check_id]:
        return _unknown(check_id, start, end, "CHECK_EXERCISE_MISMATCH")
    if not settings.experimental_rules_enabled:
        return _unknown(check_id, start, end, "RULE_NOT_VALIDATED")
    depth_rule = check_id in ("squat_depth", "pushup_range")
    shortening = check_id == "squat_symmetry" and settings.squat_symmetry_mode == "bilateral_shortening"
    if (depth_rule or shortening) and not final:
        return _unknown(check_id, start, end, "WAITING_FOR_REP_END")
    if (depth_rule or shortening) and rep.status != "completed":
        return _unknown(check_id, start, end, "EVALUATION_INCOMPLETE")
    selected = [(p, m) for p, m in samples if start <= p.meta.t_ms < end]
    if not selected:
        return _unknown(check_id, start, end, "INSUFFICIENT_WINDOW")
    times = [p.meta.t_ms for p, _ in selected]
    if any(b <= a for a, b in zip(times, times[1:])):
        raise ValueError("Rule samples must have strictly increasing media times")
    gaps = [times[0] - start, end - times[-1]] + [b - a for a, b in zip(times, times[1:])]
    if max(gaps) > settings.max_gap_ms:
        return _unknown(check_id, start, end, "TRACKING_GAP")
    known_views = {p.view for p, _ in selected if p.view != "unknown"}
    if len(known_views) > 1:
        return _unknown(check_id, start, end, "VIEW_CHANGED")
    rows = [_observe(i, p, m, check_id, settings) for i, (p, m) in enumerate(selected)]
    if check_id == "squat_depth" and settings.squat_depth_mode == "expert_thigh_height":
        return _expert_thigh_result(rows, selected, rep, start, end, settings)
    if shortening:
        if len({p.meta.width / p.meta.height for p, _ in selected}) != 1:
            return _unknown(check_id, start, end, "VIEW_GEOMETRY_CHANGED")
        ordering = {p.landmarks[23].x < p.landmarks[24].x for (p,_), r in zip(selected, rows) if r.leg_spans is not None}
        if len(ordering) > 1:
            return _unknown(check_id, start, end, "FRONTAL_ORIENTATION_CHANGED")
        return _shortening_check(rows, start, end, settings)
    valid = [row for row in rows if row.angle is not None]
    if len({row.joints for row in valid}) > 1:
        return _unknown(check_id, start, end, "VIEW_CHANGED")
    if len(valid) < settings.min_valid_samples or len(valid) / len(rows) < settings.min_valid_coverage:
        return _unknown(check_id, start, end, _reason(rows), _metrics(check_id, rows))
    # A regular frame stream can hide a long missing-joint interval. Measure
    # gaps between usable observations too; frame-count coverage alone is not
    # enough to claim that a whole repetition was observable.
    valid_times = [row.t_ms for row in valid]
    valid_gaps = [valid_times[0] - start, end - valid_times[-1]] + [
        b-a for a, b in zip(valid_times, valid_times[1:])
    ]
    if max(valid_gaps) > settings.max_gap_ms:
        return _unknown(check_id, start, end, "TRACKING_GAP", _metrics(check_id, rows))
    metric_options = {}
    extra_metrics = ()
    short_excursion = None
    possible_drop = ()
    if check_id == "squat_depth" and settings.squat_depth_mode == "personal_excursion":
        transformed, extra_metrics, reason = _relative_depth_rows(rows, selected, settings)
        if reason:
            return _unknown(check_id, start, end, reason, _metrics(check_id, rows))
        rows = transformed
        metric_options = {"unit":"ratio", "feature":"relative_excursion_deficit"}
        valid = [r for r in rows if r.angle is not None]

    def report_metrics(selected_rows, window=()):
        return _metrics(check_id, selected_rows, window, **metric_options) + extra_metrics

    if check_id == "squat_torso_control":
        # A minimum sample count is not a time window: three 30 FPS samples
        # span only 67 ms. Grow the initial contiguous run until both gates
        # hold, without searching later for a more convenient baseline.
        if rows[0].t_ms-start>settings.stable_window_ms:
            return _unknown(check_id,start,end,"INSUFFICIENT_BASELINE",_metrics(check_id,rows))
        baseline=[]
        for row in rows:
            if row.t_ms > start+settings.baseline_window_ms:
                break
            if row.angle is None or (baseline and (
                row.index != baseline[-1].index+1 or
                row.t_ms-baseline[-1].t_ms > settings.max_gap_ms
            )):
                break
            baseline.append(row)
            if len(baseline)>=settings.min_valid_samples and row.t_ms-baseline[0].t_ms>=settings.stable_window_ms:
                break
        if len(baseline)<settings.min_valid_samples or baseline[-1].t_ms-baseline[0].t_ms<settings.stable_window_ms:
            return _unknown(check_id,start,end,"INSUFFICIENT_BASELINE",_metrics(check_id,rows))
        # Circular differences avoid falsely treating -179 and +179 as a 358 degree change.
        anchor=baseline[0].angle
        deltas=[(r.angle-anchor+180)%360-180 for r in baseline]
        if max(deltas)-min(deltas)>settings.baseline_max_spread_deg:
            return _unknown(check_id,start,end,"UNSTABLE_BASELINE",_metrics(check_id,rows))
        center=anchor+median(deltas)
        rows=[replace(r,angle=abs((r.angle-center+180)%360-180)) if r.angle is not None else r for r in rows]
        valid=[r for r in rows if r.angle is not None]
    if depth_rule:
        whole_cycle = valid
        observed_phases = tuple(phase for phase, _ in groupby(valid, key=lambda r:r.phase))
        # Retain the bounds of every turning run, including missing joints and
        # dropped frames. A blind interval long enough to hide a stable good
        # window cannot establish that the target was never reached.
        turning_blind_gap=0
        run=[]
        for i,row in enumerate(rows):
            if row.phase=="turning": run.append(row)
            if run and (i+1==len(rows) or rows[i+1].phase!="turning"):
                run_end=rows[i+1].t_ms if i+1<len(rows) else end
                observed=[r.t_ms for r in run if r.angle is not None]
                first_index=run[0].index
                declared_start=selected[first_index][1].phase_started_ms
                # B may report an onset earlier than the first observed frame
                # after a drop. Do not erase this unobserved phase prefix.
                run_start=max(start,declared_start if declared_start is not None else
                              rows[first_index-1].t_ms if first_index else start)
                boundaries=[run_start,*observed,run_end]
                turning_blind_gap=max(turning_blind_gap,max(b-a for a,b in zip(boundaries,boundaries[1:])))
                run=[]
        rows = [row for row in rows if row.phase == "turning"]
        if not rows:
            return _unknown(check_id, start, end, "INSUFFICIENT_PHASE_EVIDENCE")
        valid = [row for row in rows if row.angle is not None]
        if len(valid) < settings.min_valid_samples or len(valid) / len(rows) < settings.min_valid_coverage:
            return _unknown(check_id, start, end, _reason(rows), report_metrics(rows))
        prefix = "squat_depth" if check_id == "squat_depth" else "pushup_range"
        if (check_id == "pushup_range" and settings.pushup_floor_caution_enabled
                and observed_phases == ("lowering","turning","rising") and max(valid_gaps) <= FLOOR_EVIDENCE_GAP_MS
                and turning_blind_gap <= FLOOR_EVIDENCE_GAP_MS and _stable(rows,lambda _:True,settings)):
            excursion = max(r.angle for r in whole_cycle) - min(r.angle for r in whole_cycle)
            turning_median = median(r.angle for r in valid)
            if excursion <= SHORT_EXCURSION_MAX_DEG and turning_median >= SHORT_EXCURSION_MIN_TURN_DEG:
                short_excursion = (whole_cycle,excursion,turning_median)
        pass_bound = getattr(settings, prefix + "_pass_max_deg")
        fail_bound = getattr(settings, prefix + "_fail_min_deg")
        if check_id == "squat_depth" and settings.squat_depth_mode == "personal_excursion":
            pass_bound = settings.squat_depth_deficit_pass_max
            fail_bound = settings.squat_depth_deficit_fail_min
        good = lambda value: value <= pass_bound
        bad = lambda value: value >= fail_bound
    elif check_id == "pushup_trunk_control":
        threshold = settings.pushup_trunk_sag_min_ratio
        if threshold is not None:
            offsets = [replace(r, angle=r.hip_drop) for r in rows]
            downward = _stable(offsets, lambda value: value >= threshold, settings, min_ms=SAG_WINDOW_MS,
                               max_gap_ms=FLOOR_EVIDENCE_GAP_MS)
            if downward:
                confidence = (None if any(r.confidence is None for r in downward)
                              else min(r.confidence for r in downward))
                return CheckResult(check_id, "fail", "EXPERIMENTAL_PROJECTED_PELVIS_DROP",
                                   downward[0].t_ms, min(end, downward[-1].t_ms + 1), confidence, "medium",
                                   report_metrics(rows, downward) + (
                                       Metric("minimum_sustained_downward_hip_offset", min(r.angle for r in downward),
                                              "ratio", downward[0].joints),))
            if settings.pushup_floor_caution_enabled:
                possible_drop = _stable(offsets, lambda value:value >= threshold*SAG_CAUTION_FRACTION, settings,
                                        min_ms=SAG_CAUTION_WINDOW_MS, max_gap_ms=FLOOR_EVIDENCE_GAP_MS)
        good = lambda value: value >= settings.pushup_trunk_pass_min_deg
        bad = lambda value: value <= settings.pushup_trunk_fail_max_deg
    else:
        names = {
            "squat_torso_control": ("squat_torso_pass_max_deg","squat_torso_fail_min_deg"),
            "squat_knee_alignment": ("squat_knee_pass_max_ratio","squat_knee_fail_min_ratio"),
            "squat_symmetry": ("squat_symmetry_pass_max_deg","squat_symmetry_fail_min_deg"),
        }
        low,high=(getattr(settings,name) for name in names[check_id])
        good=lambda value: value<=low
        bad=lambda value: value>=high
    good_window = _stable(rows, good, settings)
    bad_window = _stable(rows, bad, settings)
    good_fraction = sum(good(row.angle) for row in valid) / len(valid)
    bad_fraction = sum(bad(row.angle) for row in valid) / len(valid)
    verdict = "unknown"
    window: tuple[_Observation, ...] = ()
    # Range needs sustained evidence of reaching the development target. Trunk
    # alignment flags a sustained deviation even if another part was straight.
    if depth_rule and good_window:
        verdict, window = "pass", good_window
    elif bad_window and (not depth_rule or bad_fraction >= settings.min_valid_coverage):
        if depth_rule and turning_blind_gap>settings.stable_window_ms:
            return _unknown(check_id,start,end,"TURNING_WINDOW_UNOBSERVED",report_metrics(rows)+(
                Metric("maximum_turning_blind_gap",float(turning_blind_gap),"ms",()),))
        verdict, window = "fail", bad_window
    elif not depth_rule and final and good_window and good_fraction >= settings.min_valid_coverage:
        if possible_drop:
            return _unknown(check_id,start,end,"UNRESOLVED_DOWNWARD_HIP_OFFSET",report_metrics(rows,possible_drop)+(
                Metric("minimum_sustained_downward_hip_offset",min(r.angle for r in possible_drop),"ratio",possible_drop[0].joints),))
        if (check_id == "squat_knee_alignment" and settings.squat_knee_conservative_pass
                and _stable(rows,lambda v:not good(v),settings)):
            return _unknown(check_id,start,end,"UNRESOLVED_ALIGNMENT_DEVIATION",report_metrics(rows))
        if max(valid_gaps)>settings.stable_window_ms:
            return _unknown(check_id,start,end,"OBSERVATION_WINDOW_UNOBSERVED",_metrics(check_id,rows)+(
                Metric("maximum_observation_blind_gap",float(max(valid_gaps)),"ms",()),))
        verdict, window = "pass", good_window
    threshold = settings.pushup_range_conflict_travel_ratio
    if (check_id == "pushup_range" and threshold is not None
            and (verdict == "fail" or (verdict == "unknown" and short_excursion is not None))
            and max(valid_gaps) <= FLOOR_EVIDENCE_GAP_MS and turning_blind_gap <= FLOOR_EVIDENCE_GAP_MS):
        travel = shoulder_travel(selected, whole_cycle, settings, gap_ms=FLOOR_EVIDENCE_GAP_MS)
        if travel is not None and min(travel) >= threshold:
            joints = whole_cycle[0].joints
            return _unknown(check_id, start, end, "CONFLICTING_SHOULDER_AND_ELBOW_RANGE",
                            report_metrics(rows, window) + (
                                Metric("shoulder_descent_in_arm_lengths", travel[0], "ratio", joints),
                                Metric("shoulder_ascent_in_arm_lengths", travel[1], "ratio", joints)))
    if verdict == "unknown":
        if short_excursion is not None:
            cycle,excursion,turning_median = short_excursion
            confidence = None if any(r.confidence is None for r in cycle) else min(r.confidence for r in cycle)
            return CheckResult(check_id,"fail","EXPERIMENTAL_SHORT_ELBOW_EXCURSION",start,end,confidence,"medium",
                               report_metrics(rows) + (
                                   Metric("whole_cycle_elbow_excursion",excursion,"degree",cycle[0].joints),
                                   Metric("median_turning_elbow_angle",turning_median,"degree",cycle[0].joints)))
        return _unknown(check_id, start, end, "BORDERLINE_OR_UNSTABLE_EVIDENCE", report_metrics(rows))
    confidence = None if any(row.confidence is None for row in window) else min(
        row.confidence for row in window
    )
    return CheckResult(
        check_id, verdict, "EXPERIMENTAL_PROJECTION_DEVIATION" if verdict == "fail" else None,
        max(start, window[0].t_ms), min(end, window[-1].t_ms + 1), confidence,
        "medium" if verdict == "fail" else None, report_metrics(rows, window),
    )


def evaluate_checks(
    samples: Sequence[Sample], rep: RepEvent, context: SetContext, settings: RuleSettings,
    *, final: bool = True,
) -> tuple[CheckResult, ...]:
    """Evaluate exactly the profile's required checks without inventing a count.

    Frame pairing is a hard contract error. Missing observations, unsupported
    views, unimplemented rules and uncertain measurements are explicit unknown.
    The caller owns final/provisional event creation and overall aggregation.
    """
    for pose, motion in samples:
        if pose.meta != motion.meta:
            raise ValueError("FRAME_MISMATCH")
        if pose.analysis != motion.analysis:
            raise ValueError("CONTEXT_MISMATCH")
        if (pose.meta.session_id, pose.analysis.context_rev, motion.set_id, motion.exercise_id) != (
            context.session_id, context.context_rev, context.set_id, context.exercise_id
        ):
            raise ValueError("CONTEXT_MISMATCH")
    results = []
    for check_id in context.required_check_ids:
        if check_id == "squat_knee_alignment" and settings.squat_knee_reference is not None:
            results.append(evaluate_personal_knee(samples, rep, context, settings, final))
            continue
        result = _evaluate(check_id, samples, rep, context, settings, final)
        if (check_id == "pushup_range" and final and context.exercise_id == "pushup"
                and settings.experimental_rules_enabled and settings.pushup_range_grouped_supplement
                and result.verdict == "unknown"):
            result = supplement_floor_range(result, samples, rep, settings, _observe)
        if (check_id == "pushup_trunk_control" and final and context.exercise_id == "pushup"
                and settings.experimental_rules_enabled and settings.pushup_trunk_grouped_supplement
                and result.verdict == "unknown"):
            result = supplement_floor_trunk(result, samples, rep, settings, _observe)
            if settings.pushup_trunk_phase_correction:
                result = correct_floor_phase_trunk(result, samples, rep, settings, _observe)
        if (check_id == "pushup_trunk_control" and final and context.exercise_id == "pushup"
                and context.assessment_profile_id == "pushup_side_v1" and settings.experimental_rules_enabled
                and settings.pushup_trunk_chain_agreement):
            result = supplement_floor_chain(result, samples, rep, settings)
        if (check_id == "squat_symmetry" and settings.squat_symmetry_mode == "bilateral_shortening"
                and result.verdict != "unknown"):
            angle_settings = replace(settings, squat_symmetry_mode="projected_knee_angles")
            angles = _evaluate(check_id, samples, rep, context, angle_settings, final)
            result = _confirm_shortening(result, angles.verdict)
        results.append(result)
    return tuple(results)
