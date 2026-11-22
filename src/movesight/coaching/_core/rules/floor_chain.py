"""Opt-in final floor posture correction using same-side native landmark measurements."""

from itertools import pairwise
from math import atan2, exp, hypot, isfinite
from statistics import median

from ..contracts.reference import CheckResult, Metric
from .floor_chain_weights import MODELS
from .floor_range import percentile, supported_cycle

SIGNS = ("pike", "sag")
MIN_PROBABILITY = 0.8
SUPPORT_MS = 100


def point(pose, index, rules):
    p = pose.landmarks[index]
    if (
        pose.tracking_status != "tracked"
        or p is None
        or p.presence is None
        or not (
            0 <= p.x <= 1
            and 0 <= p.y <= 1
            and isfinite(p.z)
            and max(0.6, rules.min_visibility) <= p.visibility <= 1
            and max(0.5, rules.min_presence) <= p.presence <= 1
        )
    ):
        return None
    w, h = pose.meta.width, pose.meta.height
    xyz = (p.x * w, p.y * h, p.z * w)
    return xyz if all(map(isfinite, xyz)) else None


def posture(shoulder, hip, ankle, *, depth):
    sx, sy, sz = shoulder
    hx, hy, hz = hip
    ax, ay, az = ankle
    if not depth:
        az = hz = sz = 0.0
    dx, dz = ax - sx, az - sz
    span = hypot(dx, dz)
    if not isfinite(span) or span < 40:
        return None
    along = (hx - sx) / span * (dx / span) + (hz - sz) / span * (dz / span)
    features = (
        (hy - sy - along * (ay - sy)) / span,
        along,
        atan2(hy - sy, hypot(hx - sx, hz - sz)),
        atan2(ay - hy, hypot(ax - hx, az - hz)),
    )
    return features if all(map(isfinite, features)) else None


def chain_vector(points):
    ear, shoulder, hip, knee, ankle, heel = points
    sx, sy, sz = shoulder
    dx, dz = ankle[0] - sx, ankle[2] - sz
    span = hypot(dx, dz)
    if not isfinite(span) or span < 40:
        return None
    ear, shoulder, hip, knee, ankle, heel = [
        ((x - sx) * (dx / span) + (z - sz) * (dz / span), y - sy) for x, y, z in points
    ]
    features = []
    for a, b in (
        (ear, shoulder),
        (shoulder, hip),
        (hip, knee),
        (knee, heel),
        (heel, ankle),
    ):
        x, y = b[0] - a[0], b[1] - a[1]
        length = hypot(x, y)
        if not isfinite(length) or length < 3:
            return None
        features.extend((x / length, y / length))
    for a, mid, b in (
        (ear, shoulder, hip),
        (shoulder, hip, knee),
        (shoulder, hip, heel),
        (hip, knee, heel),
    ):
        if abs(b[0] - a[0]) < 10:
            return None
        fraction = (mid[0] - a[0]) / (b[0] - a[0])
        features.append((mid[1] - a[1] - fraction * (b[1] - a[1])) / span)
    return tuple(features) if all(map(isfinite, features)) else None


def frame_features(pose, side, rules):
    sh, hip, ankle = (point(pose, j + side, rules) for j in (11, 23, 27))
    if None in (sh, hip, ankle):
        return None, None, None
    screen = posture(sh, hip, ankle, depth=False)
    # Earlier or 2-D-only callers can send a literal zero placeholder at every joint.
    if sh[2] == hip[2] == ankle[2] == 0:
        return screen, None, None
    spatial = posture(sh, hip, ankle, depth=True)
    ear, knee, heel = (point(pose, j + side, rules) for j in (7, 25, 29))
    if spatial is None or None in (ear, knee, heel):
        return screen, spatial, None
    extra = chain_vector((ear, sh, hip, knee, ankle, heel))
    return screen, spatial, spatial + extra if extra is not None else None


def summarize_phase(times, values):
    observed = [
        (t, features)
        for t, features in zip(times, values, strict=True)
        if features is not None
    ]
    if len(observed) < 0.60 * len(times):
        return None
    duration = times[-1] - times[0]
    low, high = times[0] + 0.25 * duration, times[0] + 0.75 * duration
    if not (observed[0][0] < low and observed[-1][0] > high):
        return None
    center = [f for t, f in observed if low <= t <= high]
    if not center:
        return None
    edges = [f for t, f in observed if t < low or t > high]
    columns = list(zip(*(f for _, f in observed), strict=True))
    levels = tuple(
        percentile(col, quantile) for quantile in (0.2, 0.5, 0.8) for col in columns
    )
    movement = tuple(
        median(c) - median(e)
        for c, e in zip(
            zip(*center, strict=True), zip(*edges, strict=True), strict=True
        )
    )
    return levels + movement


def probabilities(model, features):
    logits = [
        bias + sum(w * x for w, x in zip(weights, features, strict=True))
        for bias, weights in model
    ]
    if not all(map(isfinite, logits)):
        return None
    largest = max(logits)
    exps = [exp(x - largest) for x in logits]
    total = sum(exps)
    return tuple(x / total for x in exps[:2])


def sustained(times, scores):
    best = None
    for i, first in enumerate(scores):
        if first is None:
            continue
        lowest = first
        for j in range(i + 1, len(times)):
            if scores[j] is None or times[j] - times[j - 1] > SUPPORT_MS:
                break
            lowest = min(lowest, scores[j])
            if times[j] - times[i] >= SUPPORT_MS:
                if best is None or lowest > best[0]:
                    best = lowest, times[i], times[j] + 1
                break
    return best


def correction(samples, side, rules, models):
    times = [pose.meta.t_ms for pose, _ in samples]
    screen, spatial, chain = zip(
        *(frame_features(p, side, rules) for p, _ in samples), strict=True
    )
    xy, xyz = summarize_phase(times, screen), summarize_phase(times, spatial)
    basic = tuple(j + side for j in (11, 23, 27))
    if xyz is not None:
        if xy is not None:
            probs = probabilities(models["whole"], xy + xyz)
            if probs is not None and max(probs) >= MIN_PROBABILITY:
                sign = SIGNS[probs.index(max(probs))]
                return (
                    f"whole_{sign}_probability",
                    max(probs),
                    times[0],
                    times[-1] + 1,
                    basic,
                )
        for sign, direction, limit in zip(
            SIGNS, (-1, 1), models["offset"], strict=True
        ):
            support = sustained(
                times, [None if v is None else direction * v[0] for v in spatial]
            )
            if support is not None and support[0] > limit + 1e-12:
                return (f"sustained_{sign}_offset", *support, basic)
    valid = [t for t, c in zip(times, chain, strict=True) if c is not None]
    if len(valid) < 0.75 * len(times) or any(
        b - a > 200 for a, b in pairwise((times[0], *valid, times[-1]))
    ):
        return None
    joint_scores = []
    for short, long in zip(spatial, chain, strict=True):
        if long is None:
            joint_scores.append(None)
            continue
        a, b = (
            probabilities(models["control"], short),
            probabilities(models["chain"], long),
        )
        joint_scores.append(
            tuple(map(min, a, b)) if a is not None and b is not None else None
        )
    for j, sign in enumerate(SIGNS):
        support = sustained(times, [None if p is None else p[j] for p in joint_scores])
        if support is not None and support[0] >= MIN_PROBABILITY:
            ids = tuple(k + side for k in (7, 11, 23, 25, 27, 29))
            return (f"agreement_{sign}_probability", *support, ids)
    return None


def supplement(result, samples, rep, rules):
    if result.verdict == "fail":
        return result
    selected = supported_cycle(samples, rep, rules)
    if not selected or any(
        b[0].meta.frame_id != a[0].meta.frame_id + 1 for a, b in pairwise(selected)
    ):
        return result
    side = int(selected[0][0].view == "right_side")
    cue = correction(selected, side, rules, MODELS)
    if cue is None:
        return result
    name, value, start_ms, end_ms, joints = cue
    return CheckResult(
        result.check_id,
        "fail",
        "EXPERIMENTAL_FLOOR_CHAIN_ALIGNMENT",
        start_ms,
        min(rep.end_ms, end_ms),
        None,
        "medium",
        (Metric("floor_trunk_" + name, value, "ratio", joints),),
    )
