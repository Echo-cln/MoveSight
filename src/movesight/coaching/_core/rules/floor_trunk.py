"""Apply C's frozen three-class hip-motion model to unresolved floor repetitions."""

from itertools import groupby
from math import dist, exp, isfinite
from statistics import median

from ..contracts.reference import CheckResult, Metric
from ..geometry import pixel_point
from .floor_range import percentile, supported, supported_cycle

# Full-person development fit in docs/C/evidence/effectiveness/floor_supplement.json.
# Rows correspond to pike, sag and straight; columns follow trunk_vector below.
CENTER = (-0.03202242, -0.02186239, -0.01734007, -0.0409836, -0.00660214, -0.01162257)
SCALE = (
    0.0466354,
    0.040647135,
    0.055047605,
    0.044300070000000004,
    0.04965713,
    0.02998565,
)
WEIGHTS = (
    (
        -0.27873884507088587,
        -0.37341345018682626,
        -0.19513987096905325,
        -0.5946120327868143,
        -0.2834220747980482,
        0.041584781898867856,
    ),
    (
        0.3217473504885361,
        0.290962332610517,
        0.42222597905436193,
        0.4174369041764758,
        0.5391143837288929,
        0.2755616666845403,
    ),
    (
        -0.0430085054176502,
        0.08245111757630942,
        -0.22708610808530863,
        0.1771751286103386,
        -0.2556923089308446,
        -0.31714644858340824,
    ),
)
BIAS = (-0.10196428329178847, -0.712193547180401, 0.8141578304721894)


def trunk_vector(samples, rules, observe):
    blocks = [(k, list(g)) for k, g in groupby(samples, key=lambda s: s[1].phase)]
    if [k for k, _ in blocks] != ["lowering", "turning", "rising"]:
        return None
    phases = []
    for _, group in blocks:
        frames = []
        for i, (pose, motion) in enumerate(group):
            obs = observe(i, pose, motion, "pushup_trunk_control", rules)
            if obs.hip_drop is None:
                frames.append(None)
                continue
            sh, hip, ankle = (
                pixel_point(pose.landmarks[j], pose.meta.width, pose.meta.height)
                for j in obs.joints
            )
            frames.append((obs.hip_drop, (hip[1] - sh[1]) / dist(sh, ankle)))
        valid = supported(frames, [p.meta.t_ms for p, _ in group], rules)
        if valid is None:
            return None
        phases.append(valid)
    down, _, up = phases
    early = down[: (len(down) + 1) // 2]
    offsets = [v[0] for phase in phases for v in phase]
    values = [median(v[0] for v in phase) for phase in phases]
    values.extend(
        (
            percentile(offsets, 0.1),
            percentile(offsets, 0.9),
            median(v[1] for v in up) - median(v[1] for v in early),
        )
    )
    return [round(v, 8) for v in values]


MIN_CLASS_PROBABILITY = 0.5


def supplement(result, samples, rep, rules, observe):
    if result.verdict != "unknown" or not (
        selected := supported_cycle(samples, rep, rules)
    ):
        return result
    features = trunk_vector(selected, rules, observe)
    if features is None:
        return result
    scaled = [(v - c) / s for v, c, s in zip(features, CENTER, SCALE, strict=True)]
    logits = [
        b + sum(w * x for w, x in zip(weights, scaled, strict=True))
        for b, weights in zip(BIAS, WEIGHTS, strict=True)
    ]
    if not all(map(isfinite, logits)):
        return result
    highest = max(logits)
    probability = 1 / sum(exp(v - highest) for v in logits)
    if probability < MIN_CLASS_PROBABILITY:
        return result
    fail = logits.index(highest) != 2
    side = int(selected[0][0].view == "right_side")
    joints = tuple(j + side for j in (11, 23, 27))
    metrics = result.metrics + (
        Metric("floor_trunk_class_probability", probability, "ratio", joints),
        Metric("floor_trunk_turn_median_offset", features[1], "ratio", joints),
        Metric("floor_trunk_relative_hip_rise", features[5], "ratio", joints),
    )
    return CheckResult(
        "pushup_trunk_control",
        "fail" if fail else "pass",
        "EXPERIMENTAL_GROUPED_FLOOR_TRUNK" if fail else None,
        selected[0][0].meta.t_ms,
        rep.end_ms,
        None,
        "medium" if fail else None,
        metrics,
    )
