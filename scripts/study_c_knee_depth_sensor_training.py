"""Fit with independently labelled depth-camera observations, test only on held real frontal RGB."""

import argparse
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

import numpy as np
from confirm_c_knee_opposite_sides import ui_trials
from fetch_c_external_motion import EVIDENCE
from study_c_expanded_camera_knees import additional
from study_c_frontal_knee_alignment import RULES
from study_c_knee_cycle_limits import limits, peak, predict
from study_c_knee_matched_controls import (
    cached_cases,
    matched_training,
    scores_for,
    source_id,
    training_matches,
)
from study_c_paired_leg_training import score
from study_c_side_pushups import ROOT, load_config, read, sha256, write_json
from study_c_signed_knee_state import (
    balanced_samples,
    decide,
    fit_classifiers,
    observations,
)
from study_c_temporal_optical_knees import signed_comparison

PLAN = ROOT / "configs/c_knee_depth_sensor_training.json"
PREVIOUS = EVIDENCE / "knee_matched_controls.json"
AUXILIARY = EVIDENCE / "knee_opposite_sides.json"


def fit_augmented(excluded, rgb, paired, lookup, auxiliary):
    donors = [r for r in rgb if r["person"] not in excluded]
    ordinary = balanced_samples(donors)[:3]
    positive = [v for p, g in paired.items() if p not in excluded for v in g]
    matched = matched_training(positive, lookup)
    if matched is None:
        raise ValueError("No paired RGB event in fold")
    blocks = (ordinary, matched, auxiliary)
    total = ordinary[2].sum()
    x = np.vstack([v[0] for v in blocks])
    y = np.concatenate([v[1] for v in blocks])
    w = np.concatenate(
        [
            v[2] * (coefficient * total / v[2].sum())
            for v, coefficient in zip(blocks, (0.25, 0.25, 0.50), strict=True)
        ]
    )
    return fit_classifiers(x, y, w, ("linear",))["linear"]


def estimate(r, fit, aux_only, thresholds, rules, baseline):
    t = r["time"]
    output = {
        "rgb_mixed_fixed": baseline["mixed"],
        "rgb_mixed_calibrated": baseline["mixed_calibrated"],
    }
    for name, model in (("augmented", fit), ("auxiliary_only", aux_only)):
        prob = scores_for(model, r)
        fixed = decide(prob, t, 0.60, rules)
        calibrated = predict(prob, t, peak(prob, t), thresholds[name], rules)
        for suffix, d in (("fixed", fixed), ("calibrated", calibrated)):
            output[f"{name}_{suffix}"] = {
                **d,
                **signed_comparison(d, r["ref_mask"], t, rules),
            }
    return {
        "person": r["person"],
        "source": r["person"].split("/")[0],
        "frames": r["frames"],
        "reference": r["reference"],
        "methods": output,
    }


def run(cache, optical, phones, out):
    rules = load_config(RULES).rules
    rgb = observations(optical, phones, rules) + additional(cache, rules)
    previous = read(PREVIOUS)
    old = {source_id(r): r for r in previous["rows"]}
    inputs = {source_id(r): r for r in rgb}
    if old.keys() != inputs.keys() or any(
        old[k]["reference"] != r["reference"] for k, r in inputs.items()
    ):
        raise ValueError("Fixed RGB panel differs")
    aux_previous = {tuple(r["trial"]): r for r in read(AUXILIARY)["rows"]}
    aux, frame_people, support = [], defaultdict(Counter), []
    for row, arr in ui_trials(rules):
        check = aux_previous.pop(tuple(row["trial"]))
        if any(
            row[k] != check[k]
            for k in ("source_sha256", "clock", "vicon_windows", "reference")
        ):
            raise ValueError("Auxiliary optical or clock mapping changed")
        r = {**row, **arr}
        aux.append(r)
        valid = np.isfinite(r["x"]).all(axis=1)
        states = {}
        for sign, name in ((-1, "left"), (0, "normal"), (1, "right")):
            n = int(np.sum(valid & (r["y"] == sign)))
            if n:
                frame_people[name][r["person"]] += n
            states[name] = n
        support.append(
            {
                "trial": row["trial"],
                "person": row["person"],
                "usable_signed_frames": states,
            }
        )
    people = sorted({r["person"] for r in rgb})
    depth_people = sorted({r["person"] for r in aux})
    if aux_previous or set(people) & set(depth_people):
        raise ValueError("Missing auxiliary trial or overlapping person")
    dop = balanced_samples(aux)[:3]
    aux_only = fit_classifiers(*dop, ("linear",))["linear"]
    pairs, _ = training_matches(rgb)
    inner = defaultdict(list)
    for a, b in combinations(people, 2):
        model = fit_augmented((a, b), rgb, pairs, inputs, dop)
        for r in rgb:
            who = r["person"]
            if who not in (a, b) or r["reference"] != "pass":
                continue
            value = peak(scores_for(model, r), r["time"])
            if value is not None:
                inner[b if who == a else a].append({"person": who, "peak": value})
    projected_normals = []
    for r in rgb:
        if r["reference"] == "pass":
            val = peak(scores_for(aux_only, r), r["time"])
            if val is not None:
                projected_normals.append({"person": r["person"], "peak": val})
    late = cached_cases(cache, optical, phones, rules)
    late_old = {source_id(r): r for r in previous["cached_rows"]}
    if late_old.keys() != {source_id(r) for r in late} or late_old.keys() & old.keys():
        raise ValueError("Fixed temporal panel differs")
    folds, rows, tail_rows = {}, [], []
    for p in people:
        fitted = fit_augmented((p,), rgb, pairs, inputs, dop)
        thresholds = {
            "augmented": limits(inner[p]),
            "auxiliary_only": limits(
                [r for r in projected_normals if r["person"] != p]
            ),
        }
        folds[p] = {
            "rgb_donors": [q for q in people if q != p],
            "auxiliary_donors": depth_people,
            "inner_rgb_limits": thresholds,
        }
        for pop, saved, dest in ((rgb, old, rows), (late, late_old, tail_rows)):
            for r in pop:
                if r["person"] == p:
                    dest.append(
                        estimate(
                            r,
                            fitted,
                            aux_only,
                            thresholds,
                            rules,
                            saved[source_id(r)]["methods"],
                        )
                    )
    tables = {}
    for group, select in [
        ("all", rows),
        ("cached", tail_rows),
        *(
            (x, [r for r in rows if x in (r["source"], r["person"])])
            for x in ["REHAB24", "Capital", *people]
        ),
    ]:
        merged = [{**r, **r["methods"]} for r in select]
        tables[group] = {m: score(merged, m) for m in select[0]["methods"]}
    write_json(
        out,
        {
            "plan_sha256": sha256(PLAN),
            "auxiliary_sha256": sha256(AUXILIARY),
            "frozen_rgb_sha256": sha256(PREVIOUS),
            "source_bytes_added": 0,
            "auxiliary_observed_frame_counts": frame_people,
            "auxiliary_trials": support,
            "folds": folds,
            "tables": tables,
            "rows": rows,
            "cached_rows": tail_rows,
        },
    )
    print("real auxiliary frames", {s: dict(v) for s, v in frame_people.items()})
    for g in ("all", "cached"):
        print(
            g,
            {
                k: (
                    v["macro_f1"],
                    v["confusion"]["fail"],
                    v["false_positive"],
                    v["rejected_known"],
                    v["sustained_same_side"],
                )
                for k, v in tables[g].items()
            },
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for k in ("cache", "previous-optical", "previous-phones", "out"):
        p.add_argument("--" + k, type=Path, required=True)
    a = p.parse_args()
    if a.out.exists():
        raise FileExistsError(a.out)
    run(a.cache, a.previous_optical, a.previous_phones, a.out)
