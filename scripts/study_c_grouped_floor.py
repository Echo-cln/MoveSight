"""Fit and evaluate abstaining floor classifiers while keeping each person entirely within one fold."""

import argparse
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from c_floor_group_features import NAMES, examples
from study_c_side_pushups import write_json

CLASSES = {"range": ("pass", "shallow"), "trunk": ("straight", "sag", "pike")}
STRENGTHS = (0.1, 1.0, 10.0)
CUTOFFS = (0.50, 0.65, 0.80)


def score(truth, pred, labels):
    if len(truth) != len(pred):
        raise ValueError("Unpaired predictions")
    grid = {
        label: dict(Counter(p for t, p in zip(truth, pred, strict=True) if t == label))
        for label in (*labels, "unknown")
    }
    by_class = {}
    for label in labels:
        support = sum(grid[label].values())
        tp = grid[label].get(label, 0)
        fp = sum(grid[k].get(label, 0) for k in labels if k != label)
        fn = support - tp
        by_class[label] = {
            "n": support,
            "tp": tp,
            "fp": fp,
            "fn_including_abstention": fn,
            "precision": tp / (tp + fp) if tp + fp else None,
            "recall": tp / support if support else None,
            "f1": 2 * tp / (2 * tp + fp + fn) if support else None,
            "unknown": grid[label].get("unknown", 0),
        }
    f1 = [v["f1"] for v in by_class.values()]
    known = sum(v["n"] for v in by_class.values())
    abstained = sum(v["unknown"] for v in by_class.values())
    return {
        "confusion": grid,
        "classes": by_class,
        "macro_f1": None if None in f1 else sum(f1) / len(f1),
        "known": known,
        "coverage": (known - abstained) / known if known else None,
    }


def vector(row, name):
    f = row["features"]
    if name == "full_arm":
        return (
            f["arm"] + f["elbow"]
            if f["arm"] is not None and f["elbow"] is not None
            else None
        )
    return f[name]


def fit(rows, task, strength):
    from sklearn.linear_model import LogisticRegression

    models = {}
    for name in ("full_arm", "arm") if task == "range" else ("trunk",):
        usable = [
            r for r in rows if r[task] in CLASSES[task] and vector(r, name) is not None
        ]
        groups = defaultdict(Counter)
        for r in usable:
            groups[r[task]][r["group"]] += 1
        if set(groups) != set(CLASSES[task]):
            continue
        y = [r[task] for r in usable]
        x = np.array([vector(r, name) for r in usable])
        weights = np.array(
            [
                1 / (len(groups[t]) * groups[t][r["group"]])
                for r, t in zip(usable, y, strict=True)
            ]
        )
        weights *= len(usable) / weights.sum()
        center = np.median(x, axis=0)
        iqr = np.quantile(x, 0.75, axis=0) - np.quantile(x, 0.25, axis=0)
        scale = np.where(iqr > 1.0e-7, iqr, 1.0)
        model = LogisticRegression(C=strength, solver="lbfgs", max_iter=500, tol=1.0e-7)
        model.fit((x - center) / scale, y, sample_weight=weights)
        models[name] = {
            "classes": model.classes_.tolist(),
            "scale": scale.tolist(),
            "center": center.tolist(),
            "coefficients": model.coef_.tolist(),
            "intercept": model.intercept_.tolist(),
        }
    return models


def predict(row, task, models):
    for name in ("full_arm", "arm") if task == "range" else ("trunk",):
        x, m = vector(row, name), models.get(name)
        if x is None or m is None:
            continue
        z = (
            np.array(m["coefficients"]) @ ((np.array(x) - m["center"]) / m["scale"])
            + m["intercept"]
        )
        if len(z) == 1:
            z = np.array([0.0, z[0]])
        probs = np.exp(z - max(z))
        probs /= probs.sum()
        i = int(probs.argmax())
        return m["classes"][i], float(probs[i])
    return "unknown", 0.0


def apply_cutoff(raw, threshold):
    return [
        label if probability >= threshold else "unknown" for label, probability in raw
    ]


def operating_point(train, task, group_scores):
    # For each inner person, models were fit without that person or the outer person.
    target = [r[task] for r in train]
    operating_points = []
    for strength in STRENGTHS:
        for threshold in CUTOFFS:
            pred = apply_cutoff(group_scores[strength], threshold)
            result = score(target, pred, CLASSES[task])
            good = CLASSES[task][0]
            false_cues = sum(
                v
                for k, v in result["confusion"][good].items()
                if k not in (good, "unknown")
            )
            f1, coverage = result["macro_f1"], result["coverage"]
            rank = (
                -1 if f1 is None else f1,
                -false_cues,
                -1 if coverage is None else coverage,
                -strength,
                threshold,
            )
            operating_points.append((rank, strength, threshold))
    _, c, p = max(operating_points)
    return c, p


def grouped(rows, task, select=operating_point):
    train = [r for r in rows if r["cohort"] == "mendeley"]
    people = sorted({r["group"] for r in train})
    out = {}
    cache = {}

    def fitted(excluded, c):
        key = tuple(sorted(excluded)), c
        if key not in cache:
            cache[key] = fit([r for r in train if r["group"] not in excluded], task, c)
        return cache[key]

    def choose(excluded):
        inner = [r for r in train if r["group"] not in excluded]
        scores = {
            c: [predict(r, task, fitted(excluded | {r["group"]}, c)) for r in inner]
            for c in STRENGTHS
        }
        return select(inner, task, scores)

    settings = {}
    for person in people:
        c, threshold = choose({person})
        settings[person] = [c, threshold]
        model = fitted({person}, c)
        for r in (r for r in train if r["group"] == person):
            label, p = predict(r, task, model)
            out[(r["group"], r["clip"], r["first"])] = (
                label if threshold < 1 and p >= threshold else "unknown",
                round(p, 7),
            )
    c, threshold = choose(set())
    full = fitted(set(), c)
    for r in rows:
        if r["cohort"] != "mendeley":
            label, p = predict(r, task, full)
            out[(r["group"], r["clip"], r["first"])] = (
                label if threshold < 1 and p >= threshold else "unknown",
                round(p, 7),
            )
    return out, settings, {"strength": c, "threshold": threshold, "models": full}


def truth_binary(values, normal):
    return [
        "unknown" if v == "unknown" else "pass" if v == normal else "fail"
        for v in values
    ]


def report(rows):
    result = {}
    for task, labels in CLASSES.items():
        ref = [r[task] for r in rows]
        pred = [r[f"pred_{task}"] for r in rows]
        ref_bin, pred_bin = truth_binary(ref, labels[0]), truth_binary(pred, labels[0])
        baseline = (
            [r["baseline_trunk"] for r in rows]
            if task == "trunk"
            else truth_binary([r["baseline_range"] for r in rows], labels[0])
        )
        result[task] = {
            "candidate_subtypes": score(ref, pred, labels),
            "baseline_binary": score(ref_bin, baseline, ("pass", "fail")),
            "candidate_binary": score(ref_bin, pred_bin, ("pass", "fail")),
        }
    return result


def run(out):
    rows = examples()
    out.mkdir(parents=True, exist_ok=False)
    settings, models = {}, {}
    for task in CLASSES:
        oof, settings[task], models[task] = grouped(rows, task)
        for r in rows:
            pred, p = oof[(r["group"], r["clip"], r["first"])]
            r["pred_" + task], r["top_probability_" + task] = pred, p
    tables = {
        cohort: report([r for r in rows if r["cohort"] == cohort])
        for cohort in ("mendeley", "mmfit")
    }
    groups = {
        p: report([r for r in rows if r["group"] == p])
        for p in sorted({r["group"] for r in rows})
    }
    write_json(out / "predictions.json", rows)
    write_json(out / "model.json", {"features": NAMES, "tasks": models})
    write_json(
        out / "metrics.json", {"folds": settings, "cohorts": tables, "people": groups}
    )
    for cohort, tasks in tables.items():
        print(
            cohort,
            [
                (name, [(k, s["macro_f1"], s["coverage"]) for k, s in info.items()])
                for name, info in tasks.items()
            ],
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    run(parser.parse_args().out)
