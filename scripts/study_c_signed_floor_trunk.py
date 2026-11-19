"""Evaluate a two-sided hip-deviation classifier and its ability to revise a definite geometric cue."""

import argparse
from collections import Counter
from functools import lru_cache
from pathlib import Path

import numpy as np
from study_c_floor_supplement import CUTS
from study_c_grouped_floor import STRENGTHS, score
from study_c_side_pushups import read, sha256, write_json


def vector(row):
    raw = row["features"]["trunk"]
    if raw is None:
        return None
    x = np.array(raw)
    return np.r_[
        np.maximum(0, x),
        np.maximum(0, -x),
        abs(x[2] - x[0]),
        row["baseline_trunk"] == "pass",
        row["baseline_trunk"] == "fail",
    ]


def run(path, out):
    from sklearn.linear_model import LogisticRegression

    if out.exists():
        raise FileExistsError(out)
    rows = read(path)
    x = [vector(r) for r in rows]
    groups = sorted({r["group"] for r in rows if r["cohort"] == "mendeley"})
    truth = [
        {"straight": "pass", "sag": "fail", "pike": "fail", "unknown": "unknown"}[
            r["trunk"]
        ]
        for r in rows
    ]

    def members(excluded):
        return [
            i
            for i, r in enumerate(rows)
            if r["cohort"] == "mendeley" and r["group"] not in excluded
        ]

    @lru_cache(None)
    def probability(excluded, strength):
        train = [
            i for i in members(excluded) if truth[i] != "unknown" and x[i] is not None
        ]
        test = [
            i
            for i, r in enumerate(rows)
            if r["group"] in excluded or r["cohort"] != "mendeley"
        ]
        counts = Counter((rows[i]["trunk"], rows[i]["group"]) for i in train)
        persons = Counter(t for t, _ in counts)
        if {truth[i] for i in train} != {"pass", "fail"}:
            return {}
        tx = np.stack([x[i] for i in train])
        center = np.median(tx, axis=0)
        spread = np.quantile(tx, 0.75, axis=0) - np.quantile(tx, 0.25, axis=0)
        scale = np.where(spread > 1.0e-7, spread, 1.0)
        w = np.array(
            [
                1
                / (
                    persons[rows[i]["trunk"]]
                    * counts[rows[i]["trunk"], rows[i]["group"]]
                )
                for i in train
            ]
        )
        w *= len(w) / w.sum()
        model = LogisticRegression(
            C=strength, solver="newton-cholesky", max_iter=500, tol=1.0e-7
        ).fit((tx - center) / scale, [truth[i] for i in train], sample_weight=w)
        test = [i for i in test if x[i] is not None]
        if not test:
            return {}
        probs = model.predict_proba((np.stack([x[i] for i in test]) - center) / scale)
        return {
            i: (str(model.classes_[p.argmax()]), float(p.max()))
            for i, p in zip(test, probs, strict=True)
        }

    def vote(i, p, cut):
        return p[0] if p and cut < 1 and p[1] >= cut else rows[i]["baseline_trunk"]

    folds = {}
    observed = {}
    for outer in [*groups, None]:
        excluded = {outer} if outer else set()
        inner = members(excluded)
        candidates = []
        for c in STRENGTHS:
            ps = [
                probability(tuple(sorted(excluded | {rows[i]["group"]})), c).get(i)
                for i in inner
            ]
            for cut in CUTS:
                pred = [vote(i, p, cut) for i, p in zip(inner, ps, strict=True)]
                metrics = score([truth[i] for i in inner], pred, ("pass", "fail"))
                rank = (
                    metrics["macro_f1"],
                    -metrics["classes"]["fail"]["fp"],
                    metrics["coverage"],
                    -c,
                    cut,
                )
                candidates.append((rank, c, cut))
        _, c, cut = max(candidates)
        folds[outer or "external"] = {"strength": c, "minimum_probability": cut}
        probs = probability(tuple(sorted(excluded)), c)
        for i, r in enumerate(rows):
            if (outer and r["group"] == outer) or (
                not outer and r["cohort"] != "mendeley"
            ):
                p = probs.get(i)
                observed[i] = {
                    "prediction": vote(i, p, cut),
                    "candidate": p[0] if p else None,
                    "probability": p[1] if p else None,
                }
    results = [
        {
            **{
                k: r[k]
                for k in (
                    "clip",
                    "source",
                    "first",
                    "last",
                    "group",
                    "cohort",
                    "trunk",
                    "baseline_trunk",
                )
            },
            **observed[i],
            "truth": truth[i],
        }
        for i, r in enumerate(rows)
    ]

    def report(batch):
        return score(
            [r["truth"] for r in batch],
            [r["prediction"] for r in batch],
            ("pass", "fail"),
        )

    cohorts = {
        c: report([r for r in results if r["cohort"] == c])
        for c in ("mendeley", "mmfit")
    }
    write_json(
        out,
        {
            "input_sha256": sha256(path),
            "folds": folds,
            "cohorts": cohorts,
            "people": {
                g: report([r for r in results if r["group"] == g]) for g in groups
            },
            "rows": results,
        },
    )
    print(cohorts["mendeley"]["macro_f1"], cohorts["mendeley"]["confusion"])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--features", required=True, type=Path)
    p.add_argument("--out", required=True, type=Path)
    args = p.parse_args()
    run(args.features, args.out)
