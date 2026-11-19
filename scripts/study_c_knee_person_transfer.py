"""Fit personal knee-spacing decision limits with every query person or entire source excluded."""

import argparse
from itertools import product
from math import isfinite
from pathlib import Path

from study_c_grouped_floor import score
from study_c_side_pushups import read, sha256, write_json

GRID = list(product((0.75, 0.775, 0.8, 0.825, 0.85), (0.875, 0.9, 0.925, 0.95)))


def vote(row, limits):
    x = row["spacing"]
    a, b = row["anchors"]
    if (
        any(v is None or not isfinite(v) or v <= 0 for v in (a, b))
        or x is None
        or not isfinite(x)
    ):
        return "unknown"
    lo, hi = sorted((a, b))
    if hi - lo > 0.15 * (hi + lo) / 2:
        return "unknown"
    if x <= limits[0] * lo:
        return "fail"
    if limits[1] * hi <= x <= 1.25 * lo:
        return "pass"
    return "unknown"


def report(rows, labels):
    return score([r["truth"] for r in rows], labels, ("pass", "fail"))


def run(path, out):
    if out.exists():
        raise FileExistsError(out)
    data = read(path)
    rows = []
    for source in ("true_frontal", "ec3d_projection"):
        panel = data[source]
        supports = {(r["group"], r["view"], r["first"]): r for r in panel["supports"]}
        for r in panel["rows"]:
            anchors = [
                supports[r["group"], r["view"], first] for first in r["supports"]
            ]
            if len(anchors) != 2 or any(a["last"] >= r["first"] for a in anchors):
                raise ValueError("Query and reference intervals overlap")
            item = {
                k: r[k]
                for k in (
                    "trial",
                    "view",
                    "first",
                    "last",
                    "truth",
                    "spacing",
                    "supports",
                )
            }
            item.update(
                source=source,
                group=source + "/" + str(r["group"]),
                anchors=[a["spacing"] for a in anchors],
            )
            if vote(item, (0.825, 0.90)) != r["prediction"]:
                raise ValueError("Fixed rule mismatch")
            rows.append(item)
    folds = {}
    for key in ("group", "source"):
        for held in sorted({r[key] for r in rows}):
            train = [r for r in rows if r[key] != held]
            query = [r for r in rows if r[key] == held]
            people = sorted({r["group"] for r in train})
            if set(people) & {r["group"] for r in query}:
                raise ValueError("Subject leakage")
            fits = []
            for limits in GRID:
                s = report(train, [vote(r, limits) for r in train])
                fits.append(
                    (
                        (
                            s["macro_f1"],
                            -s["classes"]["fail"]["fp"],
                            s["coverage"],
                            round(limits[1] - limits[0], 6),
                        ),
                        limits,
                    )
                )
            _, limits = max(fits, key=lambda f: f[0])
            folds[key + "/" + held] = {"train_people": people, "limits": limits}
            for r in query:
                r["leave_" + key] = vote(r, limits)

    def tables(field):
        result = {}
        for key in sorted({r[field] for r in rows}):
            part = [r for r in rows if r[field] == key]
            result[key] = {
                k: report(part, [r[k] for r in part])
                for k in ("leave_group", "leave_source")
            }
        return result

    results, people = tables("source"), tables("group")
    write_json(
        out,
        {
            "source_sha256": sha256(path),
            "folds": folds,
            "cohorts": results,
            "people": people,
            "rows": rows,
        },
    )
    print(
        {
            s: {k: (v["macro_f1"], v["confusion"]) for k, v in t.items()}
            for s, t in results.items()
        }
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--measurements", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    run(args.measurements, args.out)
