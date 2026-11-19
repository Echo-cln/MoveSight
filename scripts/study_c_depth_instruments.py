"""Transfer a depth threshold or physically measured height offset between entire sources."""

import argparse
from collections import defaultdict
from itertools import combinations, permutations
from math import isfinite
from pathlib import Path
from statistics import median

from study_c_grouped_floor import score
from study_c_side_pushups import ROOT, read, sha256, write_json
from study_c_thigh_transfer import ANCHORS, LABELS

PLAN = ROOT / "configs/c_depth_cross_instrument.json"
TABLE = ROOT / "docs/C/evidence/effectiveness/thigh_transfer.json"


def trials(data, source):
    rows = []
    for raw in data["rows"]:
        if source == "capital_phone":
            features = raw["features"].values()
            identity = raw["frames"]
        elif source == "ui_kinect":
            features = raw["features"]
            identity = raw["trial"]
        else:
            features = [raw["feature"]]
            identity = raw["trial"]
        values = [f["value"] for f in features]
        if any(v is None or not isfinite(v) for v in values):
            values = []
        target = None
        if "reference" in raw:
            markers = [
                raw["reference"][k].get("lowest_height_over_thigh") for k in ANCHORS
            ]
            if all(
                m is not None and len(m) == 2 and all(map(isfinite, m)) for m in markers
            ):
                target = median(median(m) for m in markers)
        rows.append(
            {
                "trial": identity,
                "group": raw["group"],
                "truth": raw["truth"],
                "values": values,
                "optical_height": target,
                "baseline": raw["prediction"],
            }
        )
    if len({(r["group"], str(r["trial"])) for r in rows}) != len(rows):
        raise ValueError("Duplicate source trial")
    if any(decide(r, 0, 0.075) != r["baseline"] for r in rows):
        raise ValueError("Physical baseline differs from the published results")
    return rows


def decide(row, low, high):
    values = row["values"]
    if not values:
        return "unknown"
    if max(values) <= low:
        return "pass"
    if min(values) >= high:
        return "fail"
    return "unknown"


def confusions(rows, low, high):
    return score(
        [r["truth"] for r in rows], [decide(r, low, high) for r in rows], LABELS
    )


def grid_limits(rows):
    if {r["truth"] for r in rows if r["truth"] in LABELS} != set(LABELS):
        raise ValueError("Both classes are required for calibration")

    def rank(bounds):
        low, high = bounds
        m = confusions(rows, low, high)
        return (
            m["macro_f1"],
            -m["classes"]["fail"]["fp"],
            m["coverage"],
            high - low,
            -low,
        )

    return max(combinations([i / 40 for i in range(-6, 37)], 2), key=rank)


def optical_bias(rows):
    groups = defaultdict(list)
    for r in rows:
        if r["values"] and r["optical_height"] is not None:
            groups[r["group"]].append(median(r["values"]) - r["optical_height"])
    if not groups:
        raise ValueError("No paired physical measurements")
    medians = {g: median(d) for g, d in sorted(groups.items())}
    return {
        "value": median(medians.values()),
        "person_medians": medians,
        "paired_trials_by_person": {g: len(d) for g, d in sorted(groups.items())},
    }


def study(source, out):
    if out.exists():
        raise FileExistsError(out)
    panels = {k: trials(v, k) for k, v in read(source).items()}
    expected = {"yao_retrospective", "capital_phone", "ui_kinect"}
    if set(panels) != expected:
        raise ValueError("Unexpected source panel")
    limits = {k: grid_limits(v) for k, v in panels.items()}
    bias = {k: optical_bias(v) for k, v in panels.items() if k != "yao_retrospective"}
    results = {}
    for train, test in permutations(sorted(panels), 2):
        rows = panels[test]
        cutoffs = {"training_source_threshold": limits[train]}
        if train in bias and test in bias:
            delta = bias[train]["value"]
            cutoffs["training_source_height_bias"] = (delta, delta + 0.075)
        outcomes = {}
        for method, (lo, hi) in cutoffs.items():
            summaries = confusions(rows, lo, hi)
            outcomes[method] = {
                "low": lo,
                "high": hi,
                "metrics": summaries,
                "rows": [
                    {
                        "person": r["group"],
                        "trial": r["trial"],
                        "truth": r["truth"],
                        "prediction": decide(r, lo, hi),
                    }
                    for r in rows
                ],
            }
            print(train, test, method, summaries["macro_f1"], summaries["confusion"])
        results[f"{train}_to_{test}"] = outcomes
    write_json(
        out,
        {
            "plan_sha256": sha256(PLAN),
            "input_sha256": sha256(source),
            "training_limits": limits,
            "training_optical_bias": bias,
            "source_pairs": results,
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=TABLE)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    study(args.source, args.out)
