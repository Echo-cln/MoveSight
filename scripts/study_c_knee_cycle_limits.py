"""Calibrate frontal knee alarms on each inner donor's complete optically normal squats."""

import argparse
from collections import Counter
from itertools import combinations, pairwise
from pathlib import Path

import numpy as np
from diagnose_c_external_hip_offset import sustained_peak
from study_c_continuous_leg_optics import temporal_support
from study_c_expanded_camera_knees import additional
from study_c_frontal_knee_alignment import RULES, signed_runs
from study_c_paired_leg_training import score
from study_c_side_pushups import ROOT, load_config, sha256, write_json
from study_c_signed_knee_state import (
    balanced_samples,
    decide,
    fit_classifiers,
    observations,
    probabilities,
)
from study_c_temporal_optical_knees import signed_comparison

PLAN = ROOT / "configs/c_knee_cycle_limits.json"


def peak(prob, time):
    ok, coverage, gap = temporal_support(prob, time)
    if coverage < 0.75 or gap is None or gap > 100:
        return None
    peaks = [
        sustained_peak(
            time,
            [
                float(p) if valid else None
                for p, valid in zip(prob[:, col], ok, strict=True)
            ],
        )
        for col in (0, 2)
    ]
    return max((v[0] for v in peaks if v is not None), default=None)


def limits(normals):
    records = sorted(normals, key=lambda r: r["peak"])
    counts = Counter(r["person"] for r in records)
    if len(counts) < 3:
        return None
    cumulative = np.cumsum([1 / (len(counts) * counts[r["person"]]) for r in records])
    a, b = np.searchsorted(cumulative, [0.90, 0.95])
    return {
        "low": records[a]["peak"],
        "high": records[b]["peak"],
        "people": dict(sorted(counts.items())),
    }


def predict(prob, time, maximum, calibration, rules):
    result = {"decision": "unknown", "windows_ms": []}
    if maximum is None or calibration is None:
        return result
    if maximum <= calibration["low"] and np.isfinite(prob).all():
        return {"decision": "pass", "windows_ms": []}
    if maximum <= calibration["high"]:
        return result
    windows = []
    for column, sign in ((0, -1), (2, 1)):
        active = prob[:, column] > calibration["high"]
        signal = np.where(active, sign * rules.squat_symmetry_fail_min_deg, np.nan)
        windows.extend(signed_runs(signal, time, rules))
    windows.sort(key=lambda v: v["ms"])
    if any(a["ms"][-1] >= b["ms"][0] for a, b in pairwise(windows)):
        return result
    return {"decision": "fail" if windows else "unknown", "windows_ms": windows}


def classifiers(training):
    has_signal = any(
        np.any(np.isfinite(r["x"]).all(axis=1) & (np.abs(r["y"]) == 1))
        for r in training
    )
    if not has_signal:
        return None
    x, y, w, _ = balanced_samples(training)
    return fit_classifiers(x, y, w, ("linear",))["linear"]


def run(cache, old_optics, old_phones, out):
    rules = load_config(RULES).rules
    data = observations(old_optics, old_phones, rules) + additional(cache, rules)
    people = sorted({r["person"] for r in data})
    calibration = {p: [] for p in people}
    for a, b in combinations(people, 2):
        # The same pair exclusion serves both outer directions. Only the inner donor is scored.
        model = classifiers([r for r in data if r["person"] not in (a, b)])
        if model is None:
            continue
        for r in data:
            who = r["person"]
            if who not in (a, b) or r["reference"] != "pass":
                continue
            maximum = peak(probabilities(model, r["x"]), r["time"])
            if maximum is not None:
                calibration[b if who == a else a].append(
                    {
                        "person": who,
                        "source": r["source"],
                        "frames": r["frames"],
                        "peak": maximum,
                    }
                )
    rows, folds = [], {}
    for held in people:
        model = classifiers([r for r in data if r["person"] != held])
        target = [r for r in data if r["person"] == held]
        sources = {r["source"] for r in target}
        if len(sources) != 1:
            raise ValueError("Held identity crosses source definitions")
        controls = calibration[held]
        cutoffs = {
            "pooled": limits(controls),
            "same_source": limits([r for r in controls if r["source"] in sources]),
        }
        folds[held] = {
            "cutoffs": cutoffs,
            "controls": controls,
            "frame_donors": [p for p in people if p != held],
        }
        for r in target:
            t = r["time"]
            prob = (
                probabilities(model, r["x"])
                if model is not None
                else np.full((len(t), 3), np.nan)
            )
            maximum = peak(prob, t)
            methods = {"fixed": decide(prob, t, 0.6, rules)}
            methods.update(
                {k: predict(prob, t, maximum, v, rules) for k, v in cutoffs.items()}
            )
            rows.append(
                {
                    **{k: r[k] for k in ("source", "person", "frames", "reference")},
                    "peak": maximum,
                    "methods": {
                        k: {**m, **signed_comparison(m, r["ref_mask"], t, rules)}
                        for k, m in methods.items()
                    },
                }
            )
    tables = {}
    for group in ["all", *sorted({r["source"] for r in rows}), *people]:
        select = [
            {**r, **r["methods"]}
            for r in rows
            if group == "all" or group in (r["source"], r["person"])
        ]
        tables[group] = {}
        for method in ("fixed", "pooled", "same_source"):
            table = score(select, method)
            table["confirmed_sustained_errors"] = sum(
                r["reference"] == "fail"
                and r[method]["decision"] == "fail"
                and r[method]["sustained_same_side"]
                for r in select
            )
            tables[group][method] = table
        if group in ("all", "Capital", "REHAB24"):
            print(
                group,
                [
                    (
                        k,
                        t["macro_f1"],
                        t["false_positive"],
                        t["wrong_pass"],
                        t["rejected_known"],
                        t["confirmed_sustained_errors"],
                    )
                    for k, t in tables[group].items()
                ],
                flush=True,
            )
    write_json(
        out,
        {"plan_sha256": sha256(PLAN), "rows": rows, "folds": folds, "tables": tables},
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("cache", "previous-optical", "previous-phones", "out"):
        parser.add_argument("--" + option, type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        raise FileExistsError(args.out)
    run(args.cache, args.previous_optical, args.previous_phones, args.out)
