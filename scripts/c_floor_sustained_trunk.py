"""Learn the presence of a sustained sag or pike from weak repetition labels."""

import itertools
from collections import Counter
from dataclasses import dataclass
from math import log

import numpy as np
from scipy.optimize import minimize
from scipy.special import expit, logsumexp, softmax

TEMPERATURE = 0.5
L2 = 0.05


def observed_windows(times, vectors):
    """Return only supported native triples; never bridge missing observations."""
    if len(times) != len(vectors) or any(b <= a for a, b in itertools.pairwise(times)):
        raise ValueError("Unpaired or non-monotonic pose samples")
    centers, values = [], []
    for i in range(1, len(times) - 1):
        if (
            times[i + 1] - times[i - 1] < 60
            or max(times[i] - times[i - 1], times[i + 1] - times[i]) > 100
        ):
            continue
        triple = vectors[i - 1 : i + 2]
        if all(v is not None for v in triple):
            centers.append(i)
            values.append(np.median(triple, axis=0))
    if len(centers) < 3 or len(centers) < 0.60 * (len(times) - 2):
        return None
    observed = [times[0], *(times[i] for i in centers), times[-1]]
    if max(b - a for a, b in itertools.pairwise(observed)) > 300:
        return None
    return np.array(centers), np.array(values)


def pool(scores):
    return TEMPERATURE * (logsumexp(scores / TEMPERATURE) - log(len(scores)))


@dataclass
class Head:
    center: np.ndarray
    scale: np.ndarray
    weights: np.ndarray
    intercept: float
    people: list
    repetitions: int

    def logits(self, values):
        return (values - self.center) / self.scale @ self.weights + self.intercept

    def probability(self, values):
        return float(expit(pool(self.logits(values))))


def fit_head(rows, subtype, anchored):
    bags = []
    for r in rows:
        positive = r["label"] == subtype
        if r["windows"] is None or (not positive and r["label"] != "straight"):
            continue
        centers, x = r["windows"]
        if positive and anchored:
            support = np.asarray(r["support_ms"])
            near = abs(r["times"][centers, None] - support).min(axis=1) <= 100
            x = x[near]
        if len(x):
            bags.append((r["person"], positive, x))
    counts = Counter((person, target) for person, target, _ in bags)
    person_counts = Counter(target for _, target in counts)
    if len(person_counts) != 2:
        raise ValueError("Both supervised classes are required for each head")
    weights = [
        0.5 / (person_counts[target] * counts[person, target])
        for person, target, _ in bags
    ]
    all_x = np.concatenate([x for _, _, x in bags])
    all_w = np.concatenate(
        [
            np.full(len(x), w / len(x))
            for (_, _, x), w in zip(bags, weights, strict=True)
        ]
    )
    center = np.average(all_x, axis=0, weights=all_w)
    scale = np.sqrt(np.average((all_x - center) ** 2, axis=0, weights=all_w))
    scale[scale < 1e-7] = 1
    train = [
        (target, (x - center) / scale, w)
        for (_, target, x), w in zip(bags, weights, strict=True)
    ]

    def objective(params):
        w, b = params[:-1], params[-1]
        loss = 0.5 * L2 * (w @ w)
        gradient = np.r_[L2 * w, 0.0]
        for target, x, importance in train:
            logits = x @ w + b
            if target:
                pooled = pool(logits)
                loss += importance * np.logaddexp(0, -pooled)
                residual = -expit(-pooled) * softmax(logits / TEMPERATURE)
            else:
                loss += importance * np.logaddexp(0, logits).mean()
                residual = expit(logits) / len(logits)
            gradient[:-1] += importance * (residual @ x)
            gradient[-1] += importance * residual.sum()
        return loss, gradient

    optimum = minimize(
        objective,
        np.zeros(all_x.shape[1] + 1),
        jac=True,
        method="L-BFGS-B",
        options={"maxiter": 250, "gtol": 1e-8, "ftol": 1e-12},
    )
    if not optimum.success or not np.isfinite(optimum.x).all():
        raise ValueError(f"Trunk fit did not converge: {optimum.message}")
    return Head(
        center,
        scale,
        optimum.x[:-1],
        float(optimum.x[-1]),
        sorted({g for g, _, _ in bags}),
        len(bags),
    )


def grade(probabilities):
    if max(probabilities.values()) >= 0.60:
        return "fail"
    if max(probabilities.values()) <= 0.40:
        return "pass"
    return "unknown"


def classify(row, heads):
    if row["windows"] is None:
        return {
            "verdict": "unknown",
            "probability": {},
            "peak_ms": None,
            "peak_type": None,
        }
    centers, vectors = row["windows"]
    probabilities = {name: head.probability(vectors) for name, head in heads.items()}
    top = max(probabilities, key=probabilities.get)
    i = centers[np.argmax(heads[top].logits(vectors))]
    return {
        "verdict": grade(probabilities),
        "probability": probabilities,
        "peak_type": top,
        "peak_ms": [int(row["times"][i - 1]), int(row["times"][i + 1])],
    }
