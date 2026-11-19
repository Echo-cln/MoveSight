"""A completed frontal squat can be compared with two confirmed repetitions in the same setup."""

from itertools import pairwise
from math import isfinite
from statistics import median

from ..config import DEFAULT_KNEE_FAIL_FRACTION
from ..contracts.reference import CheckResult, Metric

JOINTS = (23, 24, 25, 26, 27, 28)


def reference_band(value, references, fail_fraction=DEFAULT_KNEE_FAIL_FRACTION):
    if len(references) != 2 or any(
        v is None or not isfinite(v) or v <= 0 for v in references
    ):
        return "unknown", "REFERENCE_SPACING_UNOBSERVED"
    lo, hi = sorted(references)
    if hi - lo > 0.15 * ((lo + hi) / 2):
        return "unknown", "KNEE_REFERENCES_DISAGREE"
    if value is None or not isfinite(value) or value < 0:
        return "unknown", "UNRESOLVED_FRONTAL_SPACING"
    if value <= fail_fraction * lo:
        return "fail", "EXPERIMENTAL_PERSONAL_KNEE_NARROWING"
    if 0.9 * hi <= value <= 1.25 * lo:
        return "pass", None
    return "unknown", "OUTSIDE_PERSONAL_KNEE_BANDS"


def usable(p, rules):
    return (
        p is not None
        and 0 <= p.x <= 1
        and 0 <= p.y <= 1
        and rules.min_visibility <= p.visibility <= 1
        and (p.presence is None or rules.min_presence <= p.presence <= 1)
    )


def bottom_ratio(poses, rules):
    """Find the five consecutive frames of lowest mean hip-to-ankle height at the assessed 30 Hz."""
    if len(poses) < 5 or any(
        p.tracking_status != "tracked"
        or p.view != "front"
        or p.view_source == "unknown"
        or (
            p.view_source == "estimated"
            and (
                p.view_confidence is None
                or not rules.min_view_confidence <= p.view_confidence <= 1
            )
        )
        for p in poses
    ):
        return None, None, "UNOBSERVED_FRONTAL_CYCLE"
    if any(
        q.meta.frame_id != p.meta.frame_id + 1
        or not 25 <= q.meta.t_ms - p.meta.t_ms <= 42
        for p, q in pairwise(poses)
    ):
        return None, None, "UNSUPPORTED_KNEE_REFERENCE_TIMELINE"
    rows = [tuple(p.landmarks[j] for j in JOINTS) for p in poses]
    height = []
    ratios = []
    signs = set()
    for pose, (lh, rh, lk, rk, la, ra) in zip(poses, rows, strict=True):
        if not all(usable(p, rules) for p in (lh, rh, la, ra)):
            return None, None, "BOTTOM_LOCATION_UNOBSERVED"
        height.append((la.y + ra.y - lh.y - rh.y) / 2)
        hips, ankles = lh.x - rh.x, la.x - ra.x
        limit = max(
            rules.min_reference_length_px / pose.meta.width, rules.min_hip_width_ratio
        )
        if (
            hips * ankles <= 0
            or min(abs(hips), abs(ankles)) < limit
            or not all(usable(p, rules) for p in (lk, rk))
        ):
            ratios.append(None)
        else:
            signs.add(hips > 0)
            ratios.append(abs(lk.x - rk.x) / abs(ankles))
    start = min(range(len(rows) - 4), key=lambda k: sum(height[k : k + 5]))
    edge = max(2, len(rows) // 5)
    standing = (median(height[:edge]), median(height[-edge:]))
    nadir = sum(height[start : start + 5]) / 5
    if (
        not 0 < start < len(rows) - 5
        or min(standing) <= 0
        or any(h - nadir < 0.05 * h for h in standing)
    ):
        return None, None, "INCOMPLETE_KNEE_EXCURSION"
    if (
        rules.min_valid_samples > 5
        or poses[start + 4].meta.t_ms - poses[start].meta.t_ms < rules.stable_window_ms
    ):
        return None, None, "UNSUPPORTED_KNEE_REFERENCE_TIMELINE"
    window = ratios[start : start + 5]
    if (
        len(signs) != 1
        or sum(v is not None for v in ratios)
        < max(0.75, rules.min_valid_coverage) * len(poses)
        or any(v is None for v in window)
    ):
        return None, None, "UNRESOLVED_FRONTAL_SPACING"
    return median(window), (start, start + 4), None


def evaluate(samples, rep, ctx, rules, final):
    reference = rules.squat_knee_reference
    start = rep.start_ms
    end = (
        rep.end_ms
        if rep.end_ms is not None
        else max((p.meta.t_ms + 1 for p, _ in samples), default=start)
    )
    check = "squat_knee_alignment"

    def abstain(reason):
        return CheckResult(check, "unknown", reason, start, end, None, None, ())

    if not rules.experimental_rules_enabled:
        return abstain("RULE_NOT_VALIDATED")
    if ctx.exercise_id != "squat":
        return abstain("CHECK_EXERCISE_MISMATCH")
    if not final or rep.status != "completed":
        return abstain("WAITING_FOR_REP_END" if not final else "EVALUATION_INCOMPLETE")
    selected = [(p, m) for p, m in samples if start <= p.meta.t_ms < end]
    if not selected or (ctx.session_id, ctx.set_id, ctx.context_rev) != (
        reference.session_id,
        reference.set_id,
        reference.context_rev,
    ):
        return abstain("KNEE_REFERENCE_CONTEXT_MISMATCH")
    if (
        any(
            p.meta.width != reference.width
            or p.meta.height != reference.height
            or m.active_rep_id != rep.rep_id
            or not m.can_count
            for p, m in selected
        )
        or selected[0][0].meta.frame_id <= reference.second_end_frame
    ):
        return abstain("KNEE_REFERENCE_SETUP_MISMATCH")
    poses = [p for p, _ in selected]
    if poses[0].meta.t_ms - start > 42 or end - poses[-1].meta.t_ms > 42:
        return abstain("UNSUPPORTED_KNEE_REFERENCE_TIMELINE")
    value, window, reason = bottom_ratio(poses, rules)
    if reason:
        return abstain(reason)
    refs = (reference.first_spacing, reference.second_spacing)
    verdict, reason = reference_band(value, refs, reference.fail_fraction)
    metrics = (
        Metric("bottom_knee_to_ankle_spacing", value, "ratio", JOINTS),
        Metric("first_confirmed_knee_spacing", refs[0], "ratio", JOINTS),
        Metric("second_confirmed_knee_spacing", refs[1], "ratio", JOINTS),
    )
    lo, hi = window
    return CheckResult(
        check,
        verdict,
        reason,
        poses[lo].meta.t_ms,
        min(end, poses[hi].meta.t_ms + 1),
        None,
        "medium" if verdict == "fail" else None,
        metrics,
    )
