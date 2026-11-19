"""Calibrate frame model thresholds using people disjoint from each outer query."""

import argparse
from functools import cache
from pathlib import Path
from statistics import median

from study_c_grouped_floor import score
from study_c_trunk_frame_transfer import (
    EVIDENCE,
    ROOT,
    actual_floors,
    decision,
    fit,
    metrics,
    read,
    sha256,
    write_json,
)

PLAN = ROOT / "configs/c_trunk_frame_grouped_calibration.json"
BASELINE = EVIDENCE / "fms_trunk_frame_transfer.json"
CUTOFFS = (0.5, 0.55, 0.6, 0.65, 0.7)


def aggregate(predict, row):
    if len(row["features"]) != 3 or any(f is None for f in row["features"]):
        return None
    return median(predict(f) for f in row["features"])


def calibrate(rows, photos, binary):
    groups = sorted({r["person"] for r in rows})

    @cache
    def fitted(excluded):
        model, used = fit(
            [r for r in rows if r["person"] not in excluded], binary=binary
        )
        if set(used) & excluded:
            raise ValueError("Query person in fit")
        return model, used

    def cutoff(excluded):
        inner = [r for r in rows if r["person"] not in excluded]
        all_probs = [aggregate(fitted(excluded | {r["person"]})[0], r) for r in inner]
        truths = [r["reference"] for r in inner]
        candidates = []
        for c in CUTOFFS:
            stats = score(truths, [decision(p, c) for p in all_probs], ("pass", "fail"))
            candidates.append(
                (
                    stats["macro_f1"],
                    -stats["classes"]["fail"]["fp"],
                    stats["coverage"],
                    c,
                )
            )
        return max(candidates)[-1]

    results = []
    folds = {}
    for g in groups:
        exclude = frozenset([g])
        bound = cutoff(exclude)
        model, train = fitted(exclude)
        folds[g] = {"cutoff": bound, "trained_people": train}
        for r in (r for r in rows if r["person"] == g):
            prob = aggregate(model, r)
            candidate = decision(prob, bound)
            results.append(
                {k: r[k] for k in ("person", "clip", "frames", "reference", "original")}
                | {
                    "p_error": prob,
                    "frame_model": candidate,
                    "supplement": candidate
                    if r["original"] == "unknown"
                    else r["original"],
                }
            )
    whole = frozenset()
    final_cutoff = cutoff(whole)
    final_model, train = fitted(whole)
    out = []
    for r in photos:
        prob = final_model(r["features"])
        out.append(
            {k: r[k] for k in ("person", "image", "reference", "geometry")}
            | {"p_error": prob, "frame_model": decision(prob, final_cutoff)}
        )
    without_021 = [r for r in results if r["person"] != "mendeley/21"]
    return {
        "floor": {
            "folds": folds,
            "rows": results,
            "metrics": metrics(results, ("original", "frame_model", "supplement")),
            "without_021": metrics(
                without_021, ("original", "frame_model", "supplement")
            ),
        },
        "fms": {
            "cutoff": final_cutoff,
            "training_people": train,
            "rows": out,
            "metrics": metrics(out, ("geometry", "frame_model")),
        },
    }


def run(out):
    if out.exists():
        raise FileExistsError(out)
    floor = actual_floors()
    fms = read(BASELINE)["fms"]["rows"]
    blocks = {
        label: calibrate(floor, fms, binary)
        for label, binary in (("three_classes", False), ("binary", True))
    }
    write_json(
        out,
        {
            "plan_sha256": sha256(PLAN),
            "source_sha256": sha256(BASELINE),
            "methods": blocks,
        },
    )
    for name, block in blocks.items():
        for cohort, field in (("floor", "supplement"), ("fms", "frame_model")):
            m = block[cohort]["metrics"][field]
            print(name, cohort, m["macro_f1"], m["confusion"])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    run(p.parse_args().out)
