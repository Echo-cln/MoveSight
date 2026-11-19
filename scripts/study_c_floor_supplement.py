"""Choose supplemental feedback solely inside inner person folds, retain original definite decisions."""

import argparse
from pathlib import Path

from study_c_grouped_floor import CLASSES, STRENGTHS, grouped, score, truth_binary
from study_c_side_pushups import read, write_json

CUTS = (0.5, 0.65, 0.8, 0.9, 0.95, 1.0)


def supplement(row, task, label):
    base = row["baseline_" + task]
    if base != "unknown":
        return "fail" if base == "shallow" else base
    return truth_binary([label], CLASSES[task][0])[0]


def select(train, task, group_scores):
    y = truth_binary([r[task] for r in train], CLASSES[task][0])
    trials = []
    for c in STRENGTHS:
        for cutoff in CUTS:
            pred = [
                supplement(r, task, v if cutoff < 1 and p >= cutoff else "unknown")
                for r, (v, p) in zip(train, group_scores[c], strict=True)
            ]
            s = score(y, pred, ("pass", "fail"))
            trials.append(
                (
                    (
                        s["macro_f1"] if s["macro_f1"] is not None else -1,
                        -s["classes"]["fail"]["fp"],
                        s["coverage"],
                        cutoff,
                        -c,
                    ),
                    c,
                    cutoff,
                )
            )
    _, c, p = max(trials)
    return c, p


def study(rows):
    models = {}
    folds = {}
    for task in CLASSES:
        pred, folds[task], models[task] = grouped(rows, task, select)
        for row in rows:
            label, p = pred[row["group"], row["clip"], row["first"]]
            row[task + "_supplement"] = label
            row[task + "_probability"] = p
            row[task + "_final"] = supplement(row, task, label)

    def metrics(batch):
        return {
            t: score(
                truth_binary([r[t] for r in batch], classes[0]),
                [r[t + "_final"] for r in batch],
                ("pass", "fail"),
            )
            for t, classes in CLASSES.items()
        }

    return {
        "full_models": models,
        "folds": folds,
        "cohorts": {
            s: metrics([r for r in rows if r["cohort"] == s])
            for s in sorted({r["cohort"] for r in rows})
        },
        "groups": {
            s: metrics([r for r in rows if r["group"] == s])
            for s in sorted({r["group"] for r in rows})
        },
        "rows": [
            {
                k: v
                for k, v in r.items()
                if k != "features" and not k.startswith(("pred_", "top_probability_"))
            }
            for r in rows
        ],
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--features", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    if args.out.exists():
        p.error("Use a new output file")
    result = study(read(args.features))
    write_json(args.out, result)
    print(
        {
            cohort: {task: s["macro_f1"] for task, s in studies.items()}
            for cohort, studies in result["cohorts"].items()
        }
    )
