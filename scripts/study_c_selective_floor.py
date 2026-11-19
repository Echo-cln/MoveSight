"""Fill original abstentions only; evaluate retained predictions across all grouped floor trials."""

import argparse
from pathlib import Path

from study_c_grouped_floor import CLASSES, score, truth_binary
from study_c_side_pushups import read, write_json

CUTS = (0.80, 0.90, 0.95)


def evaluate(rows, task, cutoff):
    normal = CLASSES[task][0]
    truth = truth_binary([r[task] for r in rows], normal)
    candidate = truth_binary([r["pred_" + task] for r in rows], normal)
    baseline = [r["baseline_" + task] for r in rows]
    if task == "range":
        baseline = truth_binary(baseline, normal)
    pred = list(baseline)
    changed = []
    for i, r in enumerate(rows):
        if (
            baseline[i] == "unknown"
            and r["top_probability_" + task] >= cutoff
            and candidate[i] != "unknown"
        ):
            pred[i] = candidate[i]
            changed.append(
                {
                    "source": r["source"],
                    "first": r["first"],
                    "group": r["group"],
                    "reference": r[task],
                    "suggestion": r["pred_" + task],
                    "confidence": r["top_probability_" + task],
                }
            )
    return {
        "score": score(truth, pred, ("pass", "fail")),
        "original": score(truth, baseline, ("pass", "fail")),
        "added": changed,
    }


def run(path, out):
    if out.exists():
        raise FileExistsError(out)
    rows = read(path)
    results = {
        cohort: {
            task: {
                str(c): evaluate([r for r in rows if r["cohort"] == cohort], task, c)
                for c in CUTS
            }
            for task in CLASSES
        }
        for cohort in sorted({r["cohort"] for r in rows})
    }
    write_json(out, results)
    for cohort, tasks in results.items():
        print(
            cohort,
            {
                task: {
                    p: (s["score"]["macro_f1"], s["score"]["coverage"])
                    for p, s in cases.items()
                }
                for task, cases in tasks.items()
            },
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--predictions", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    run(args.predictions, args.out)
