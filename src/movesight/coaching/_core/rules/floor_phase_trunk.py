"""Optional completed-repetition correction using three observed side-view postures."""

from itertools import groupby
from math import exp, hypot, isfinite, log
from statistics import median

from ..contracts.reference import CheckResult, Metric
from ..geometry import pixel_point
from .floor_range import supported_cycle

PHASES = ("lowering", "turning", "rising")
# Frozen original-cohort model, in pike, sag, straight order.
# scripts/replay_c_midpoint_trunk.py reconstructs these numbers from the source poses.
CENTER = (
    -0.028141491983161786,
    0.5918793957011724,
    -0.15865252936538993,
    -0.09270869450950484,
    -0.202475191337504,
    -0.9601488824536683,
    -0.36433540305983075,
)
SCALE = (
    0.06556083194409314,
    0.01864089091480687,
    0.1008242588020185,
    0.17818028463420096,
    0.14654605557539072,
    0.07407841348548797,
    0.07419108809304499,
)
WEIGHTS = (
    (
        -0.7424286522062505,
        -0.025366518246916204,
        -0.05695035569868014,
        0.67383132877117,
        -0.5811132096582592,
        0.02277183175953443,
        0.12420214690033587,
    ),
    (
        1.0436818431406243,
        0.36969020051658846,
        -0.09006714170083092,
        -0.8658671722869256,
        0.7502861948041967,
        1.2214334745920574,
        -0.1797073480545458,
    ),
    (
        -0.3012531909343716,
        -0.34432368226967547,
        0.14701749739950973,
        0.19203584351575484,
        -0.16917298514593668,
        -1.2442053063515937,
        0.055505201154208775,
    ),
)
BIAS = (
    0.07004655111650479,
    -0.1649859439156612,
    0.09493939279914569,
)
MIN_ERROR_PROBABILITY = 0.5


def spatial_vector(shoulder, hip, ankle, min_length):
    ax, ay = shoulder[0] - ankle[0], shoulder[1] - ankle[1]
    tx, ty = shoulder[0] - hip[0], shoulder[1] - hip[1]
    lx, ly = hip[0] - ankle[0], hip[1] - ankle[1]
    span, torso, leg = hypot(ax, ay), hypot(tx, ty), hypot(lx, ly)
    if min(span, torso, leg) < min_length or ax == 0:
        return None
    orientation = 1.0 if ax > 0 else -1.0
    values = (
        orientation * (ax * ly - ay * lx) / (span * span),
        (lx * ax + ly * ay) / (span * span),
        ay / span,
        ty / torso,
        ly / leg,
        -(lx * tx + ly * ty) / (torso * leg),
        log(torso / leg),
    )
    return values if all(map(isfinite, values)) else None


def midpoint_features(samples, rep, rules, observe):
    selected = supported_cycle(samples, rep, rules)
    if not selected:
        return None
    blocks = [
        (key, list(group)) for key, group in groupby(selected, key=lambda s: s[1].phase)
    ]
    if tuple(name for name, _ in blocks) != PHASES:
        return None
    frames = []
    for _, group in blocks:
        center = median(p.meta.t_ms for p, _ in group)
        pose, motion = min(group, key=lambda s: abs(s[0].meta.t_ms - center))
        obs = observe(0, pose, motion, "pushup_trunk_control", rules)
        if obs.hip_drop is None:
            return None
        landmarks = [pose.landmarks[j] for j in obs.joints]
        if any(
            p.visibility < 0.6 or (p.presence is not None and p.presence < 0.5)
            for p in landmarks
        ):
            return None
        points = [pixel_point(p, pose.meta.width, pose.meta.height) for p in landmarks]
        data = spatial_vector(
            *points, min_length=max(5.0, rules.min_reference_length_px)
        )
        if data is None:
            return None
        frames.append((pose.meta.t_ms, data))
    return frames, obs.joints


def error_probability(features):
    x = [(v - c) / s for v, c, s in zip(features, CENTER, SCALE, strict=True)]
    logits = [
        b + sum(w * v for w, v in zip(weights, x, strict=True))
        for weights, b in zip(WEIGHTS, BIAS, strict=True)
    ]
    top = max(logits)
    exps = [exp(z - top) for z in logits]
    return (exps[0] + exps[1]) / sum(exps)


def correct(result, samples, rep, rules, observe):
    if (
        result.verdict != "unknown"
        or result.reason_code != "UNRESOLVED_DOWNWARD_HIP_OFFSET"
    ):
        return result
    observed = midpoint_features(samples, rep, rules, observe)
    if observed is None:
        return result
    frames, joints = observed
    probabilities = [error_probability(v) for _, v in frames]
    if median(probabilities) < MIN_ERROR_PROBABILITY:
        return result
    metrics = tuple(
        Metric(f"floor_trunk_{phase}_error_probability", probability, "ratio", joints)
        for phase, probability in zip(PHASES, probabilities, strict=True)
    )
    return CheckResult(
        "pushup_trunk_control",
        "fail",
        "EXPERIMENTAL_FLOOR_PHASE_ALIGNMENT",
        frames[0][0],
        min(rep.end_ms, frames[-1][0] + 1),
        None,
        "medium",
        result.metrics + metrics,
    )
