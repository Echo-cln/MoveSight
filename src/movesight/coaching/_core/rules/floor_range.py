"""Supplement an unresolved completed floor push-up using phase-specific same-side observations."""

from itertools import groupby, pairwise
from math import dist, floor, isfinite
from statistics import median

from ..contracts.reference import CheckResult, Metric
from ..geometry import pixel_point

# Coefficients are the frozen Mendeley range fit recorded in floor_supplement.json.
# Feature order: upper-arm vertical at the turn and its 10th percentile, shoulder
# descent and ascent in upper-arm lengths, optional turn elbow and elbow excursion.
MODELS = {
    "arm": (
        (0.34960009000000003, 0.2658056, 1.1680688049999999, 1.0638414150000002),
        (0.5364990875, 0.5031145125, 0.44823833749999986, 0.4468040675),
        (
            2.830252438881598,
            -0.8794892759257137,
            -2.2224376318507892,
            -1.80258901563963,
        ),
        -4.9943121609977235,
    ),
    "full_arm": (
        (0.36065658, 0.29870992, 1.15438885, 1.04749515, 92.19913273, 68.86245463),
        (
            0.5174803299999999,
            0.48635659000000003,
            0.38639552999999993,
            0.43485947,
            34.32588263000001,
            42.43067963,
        ),
        (
            2.3414797101947906,
            -1.1790558259042796,
            -2.180801381316,
            -0.8345392236175849,
            1.1093977843645788,
            0.0015935713842040941,
        ),
        -4.589288993749892,
    ),
}


def supported(observations, times, rules):
    good = [(t, v) for t, v in zip(times, observations, strict=True) if v is not None]
    if len(good) < max(rules.min_valid_samples, rules.min_valid_coverage * len(times)):
        return None
    if good[-1][0] - good[0][0] < rules.stable_window_ms:
        return None
    stamps = [times[0], *(t for t, _ in good), times[-1]]
    if max(b - a for a, b in pairwise(stamps)) > min(100, rules.max_gap_ms):
        return None
    return [v for _, v in good]


def percentile(values, fraction):
    ordered = sorted(values)
    position = (len(ordered) - 1) * fraction
    i = floor(position)
    return ordered[i] + (position - i) * (
        ordered[min(i + 1, len(ordered) - 1)] - ordered[i]
    )


def arm_observation(pose, ids, rules):
    if pose.tracking_status != "tracked":
        return None
    points = [pose.landmarks[i] for i in ids]
    if any(
        p is None
        or not (
            0 <= p.x <= 1
            and 0 <= p.y <= 1
            and rules.min_visibility <= p.visibility <= 1
        )
        or (p.presence is not None and not rules.min_presence <= p.presence <= 1)
        for p in points
    ):
        return None
    shoulder, elbow, ankle = (
        pixel_point(p, pose.meta.width, pose.meta.height) for p in points
    )
    length = dist(shoulder, elbow)
    if length < rules.min_reference_length_px or abs(shoulder[0] - ankle[0]) < 2 * abs(
        shoulder[1] - ankle[1]
    ):
        return None
    return (elbow[1] - shoulder[1]) / length, ankle[1] - shoulder[1], length


def range_vector(samples, rules, observe, ids):
    phases = [
        (name, list(part))
        for name, part in groupby(samples, key=lambda sample: sample[1].phase)
    ]
    if [name for name, _ in phases] != ["lowering", "turning", "rising"]:
        return None
    arms, elbows = [], []
    for _, part in phases:
        times = [p.meta.t_ms for p, _ in part]
        arms.append(
            supported([arm_observation(p, ids, rules) for p, _ in part], times, rules)
        )
        elbows.append(
            supported(
                [
                    observe(i, p, m, "pushup_range", rules).angle
                    for i, (p, m) in enumerate(part)
                ],
                times,
                rules,
            )
        )
    if any(section is None for section in arms):
        return None
    down, turn, up = arms
    all_arm = down + turn + up
    bottom = median(v[1] for v in turn)
    length = median(v[2] for v in all_arm)
    early = down[: (len(down) + 1) // 2]
    late = up[len(up) // 2 :]
    features = [
        median(v[0] for v in turn),
        percentile((v[0] for v in all_arm), 0.1),
        (median(v[1] for v in early) - bottom) / length,
        (median(v[1] for v in late) - bottom) / length,
    ]
    if all(e is not None for e in elbows):
        lower, turn, upper = elbows
        elbow = median(turn)
        features.extend((elbow, percentile(lower + turn + upper, 0.9) - elbow))
    return [round(value, 8) for value in features]


def supported_cycle(samples, rep, rules):
    start, end = rep.start_ms, rep.end_ms
    if end is None or rep.status != "completed":
        return None
    selected = [(p, m) for p, m in samples if start <= p.meta.t_ms < end]
    if (
        not selected
        or len({(p.view, p.meta.width, p.meta.height) for p, _ in selected}) != 1
    ):
        return None
    view = selected[0][0].view
    if view not in ("left_side", "right_side"):
        return None
    if any(
        m.active_rep_id != rep.rep_id
        or (not m.can_count and p.tracking_status != "no_person")
        or p.view_source == "unknown"
        or (
            p.view_source == "estimated"
            and (
                p.view_confidence is None
                or not rules.min_view_confidence <= p.view_confidence <= 1
            )
        )
        for p, m in selected
    ):
        return None
    times = [p.meta.t_ms for p, _ in selected]
    if any(b <= a for a, b in pairwise(times)) or max(
        b - a for a, b in pairwise([start, *times, end])
    ) > min(100, rules.max_gap_ms):
        return None
    return selected


def supplement(result, samples, rep, rules, observe):
    if result.verdict != "unknown" or not (
        selected := supported_cycle(samples, rep, rules)
    ):
        return result
    side = int(selected[0][0].view == "right_side")
    ids = (11 + side, 13 + side, 27 + side)
    x = range_vector(selected, rules, observe, ids)
    if x is None or min(x[2:4]) < 0.05:
        return result
    model = "full_arm" if len(x) == 6 else "arm"
    center, scale, coef, bias = MODELS[model]
    margin = bias + sum(
        w * (v - c) / s for v, c, s, w in zip(x, center, scale, coef, strict=True)
    )
    if not isfinite(margin):
        return result
    fail = margin > 0.0
    source_ids = tuple(sorted((*ids, 15 + side))) if model == "full_arm" else ids
    metrics = result.metrics + (
        Metric("range_shallow_log_odds", margin, "log_odds", source_ids),
        Metric("supplement_shoulder_descent_in_arm_lengths", x[2], "ratio", ids),
        Metric("supplement_shoulder_ascent_in_arm_lengths", x[3], "ratio", ids),
    )
    return CheckResult(
        "pushup_range",
        "fail" if fail else "pass",
        "EXPERIMENTAL_GROUPED_FLOOR_RANGE" if fail else None,
        selected[0][0].meta.t_ms,
        rep.end_ms,
        None,
        "medium" if fail else None,
        metrics,
    )
