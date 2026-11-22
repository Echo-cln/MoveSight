"""Evaluate a camera-only loaded-phase gate with independent person-level normal calibration."""

import argparse
from collections import defaultdict
from itertools import combinations
from pathlib import Path

import numpy as np
from fetch_c_external_motion import EVIDENCE
from study_c_expanded_camera_knees import additional
from study_c_frontal_knee_alignment import RULES
from study_c_knee_cycle_limits import limits, peak, predict
from study_c_knee_matched_controls import (
    cached_cases,
    fit_excluding,
    scores_for,
    source_id,
    training_matches,
)
from study_c_paired_leg_training import score
from study_c_side_pushups import ROOT, load_config, read, sha256, write_json
from study_c_signed_knee_state import decide, observations
from study_c_temporal_optical_knees import signed_comparison

PLAN = ROOT / "configs/c_knee_frontal_motion_gate.json"
OLD = EVIDENCE / "knee_matched_controls.json"


def phase_slice(x, t):
    height = x[:, -1]
    valid = np.isfinite(height)
    if valid.mean() < 0.75:
        return None
    stand = np.percentile(height[valid], 90)
    if stand <= 0:
        return None
    bottom = np.nanargmin(height)
    available = np.flatnonzero(valid & (height <= 0.90 * stand))
    for block in np.split(available, np.flatnonzero(np.diff(available) != 1) + 1):
        if len(block) < 3:
            continue
        a, b = int(block[0]), int(block[-1])
        if (
            0 < a < bottom < b < len(t) - 1
            and t[b] - t[a] >= 100
            and valid[a - 1]
            and valid[b + 1]
        ):
            return slice(a, b + 1)
    return None


def analyze(r, models, full_cut, phase_cut, rules):
    t = r["time"]
    loc = phase_slice(r["x"], t)
    result = {}
    mixed = scores_for(models["mixed"], r)
    matched = scores_for(models["matched"], r)
    result["mixed_full_fixed"] = decide(mixed, t, 0.60, rules)
    result["matched_full_fixed"] = decide(matched, t, 0.60, rules)
    result["mixed_full_calibrated"] = predict(mixed, t, peak(mixed, t), full_cut, rules)
    for name, prob in (("matched", matched), ("mixed", mixed)):
        allowed = {"decision": "unknown", "windows_ms": []}
        if loc is not None:
            tq, p = t[loc], prob[loc]
            allowed = decide(p, tq, 0.60, rules)
        result[name + "_phase_fixed"] = allowed
    for name, cut in (("full_cut", full_cut), ("phase_cut", phase_cut)):
        ans = {"decision": "unknown", "windows_ms": []}
        if loc is not None:
            p, tq = mixed[loc], t[loc]
            ans = predict(p, tq, peak(p, tq), cut, rules)
        result["mixed_phase_" + name] = ans
    methods = {
        k: {**v, **signed_comparison(v, r["ref_mask"], t, rules)}
        for k, v in result.items()
    }
    return {
        "camera_phase_ms": [int(t[loc.start]), int(t[loc.stop - 1])] if loc else None,
        "methods": methods,
    }


def run(cache, optical, phones, out):
    rules = load_config(RULES).rules
    data = observations(optical, phones, rules) + additional(cache, rules)
    tails = cached_cases(cache, optical, phones, rules)
    old = read(OLD)
    previous = {source_id(r): r for r in old["rows"] + old["cached_rows"]}
    lookup = {source_id(r): r for r in data}
    people = sorted({r["person"] for r in data})
    paired, _ = training_matches(data)
    if set(previous) != {source_id(r) for r in data + tails} or set(lookup) & {
        source_id(r) for r in tails
    }:
        raise ValueError("Unmatched or overlapping repetition panel")
    selected = {source_id(r): phase_slice(r["x"], r["time"]) for r in data}
    inner = defaultdict(list)
    for a, b in combinations(people, 2):
        model = fit_excluding((a, b), data, paired, lookup, ("mixed",))["mixed"]
        for r in data:
            person = r["person"]
            loc = selected[source_id(r)]
            if person not in (a, b) or r["reference"] != "pass" or loc is None:
                continue
            value = peak(scores_for(model, r)[loc], r["time"][loc])
            if value is not None:
                inner[b if person == a else a].append({"person": person, "peak": value})
    rows, late, folds, external_normals = [], [], {}, []
    for held in people:
        fits = fit_excluding((held,), data, paired, lookup, ("matched", "mixed"))
        full_cut = old["folds"][held]["inner_cutoff"]
        phase_cut = limits(inner[held])
        folds[held] = {
            "eligible_donors": [p for p in people if p != held],
            "phase_cut": phase_cut,
            "full_cut": full_cut,
        }
        for population, dest in ((data, rows), (tails, late)):
            for r in population:
                if r["person"] != held:
                    continue
                item = analyze(r, fits, full_cut, phase_cut, rules)
                base = previous[source_id(r)]
                if r["reference"] != base["reference"] or any(
                    item["methods"][k] != base["methods"][v]
                    for k, v in (
                        ("mixed_full_fixed", "mixed"),
                        ("matched_full_fixed", "matched"),
                        ("mixed_full_calibrated", "mixed_calibrated"),
                    )
                ):
                    raise ValueError("Frozen all-phase baseline did not reproduce")
                dest.append(
                    {
                        "person": held,
                        "source": held.split("/")[0],
                        "frames": r["frames"],
                        "reference": r["reference"],
                        **item,
                    }
                )
                if (
                    population is data
                    and r["reference"] == "pass"
                    and (loc := selected[source_id(r)]) is not None
                ):
                    val = peak(scores_for(fits["mixed"], r)[loc], r["time"][loc])
                    if val is not None:
                        external_normals.append({"person": held, "peak": val})
    tables = {}
    for group, subset in [
        ("all", rows),
        ("cached", late),
        *(
            (p, [r for r in rows if p in (r["source"], r["person"])])
            for p in ["Capital", "REHAB24", *people]
        ),
    ]:
        merged = [{**r, **r["methods"]} for r in subset]
        tables[group] = {m: score(merged, m) for m in merged[0]["methods"]}
    write_json(
        out,
        {
            "plan_sha256": sha256(PLAN),
            "baseline_sha256": sha256(OLD),
            "source_bytes_added": 0,
            "folds": folds,
            "external_phase_cut": limits(external_normals),
            "tables": tables,
            "rows": rows,
            "cached_rows": late,
        },
    )
    print(
        "camera phase", sum(r["camera_phase_ms"] is not None for r in rows), len(rows)
    )
    for k, v in tables["all"].items():
        print(
            k,
            v["macro_f1"],
            v["confusion"]["fail"],
            v["false_positive"],
            v["rejected_known"],
            v["sustained_same_side"],
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for k in ("cache", "previous-optical", "previous-phones", "out"):
        p.add_argument("--" + k, type=Path, required=True)
    args = p.parse_args()
    if args.out.exists():
        raise FileExistsError(args.out)
    run(args.cache, args.previous_optical, args.previous_phones, args.out)
