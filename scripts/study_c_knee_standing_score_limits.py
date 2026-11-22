"""Compare person-held two-class calibration with the retrospective common threshold limit."""

import argparse
from collections import defaultdict
from itertools import combinations
from pathlib import Path

import numpy as np
from fetch_c_external_motion import EVIDENCE
from study_c_expanded_camera_knees import additional
from study_c_frontal_knee_alignment import RULES
from study_c_knee_cycle_limits import peak, predict
from study_c_knee_matched_controls import (
    cached_cases,
    fit_excluding,
    scores_for,
    source_id,
    training_matches,
)
from study_c_knee_new_front_training import obtain_new, short_cases, standing_reference
from study_c_knee_prior_score_limits import best_limits
from study_c_paired_leg_training import score
from study_c_side_pushups import ROOT, load_config, read, sha256, write_json
from study_c_signed_knee_state import observations
from study_c_temporal_optical_knees import signed_comparison

PLAN = ROOT / "configs/c_knee_standing_score_limits.json"
FROZEN = EVIDENCE / "knee_standing_front_training.json"


def scalar_record(r, probability):
    return {
        "person": r["person"],
        "frames": r["frames"],
        "reference": r["reference"],
        "peaks": {
            "mixed": {
                "value": peak(probability, r["time"]),
                "complete": bool(np.isfinite(probability).all()),
            }
        },
    }


def decision(r, probability, scalar, cutoff, rules):
    result = predict(
        probability, r["time"], scalar["peaks"]["mixed"]["value"], cutoff, rules
    )
    return {**result, **signed_comparison(result, r["ref_mask"], r["time"], rules)}


def main(args):
    if args.out.exists():
        raise FileExistsError(args.out)
    rules = load_config(RULES).rules
    late08, normal = obtain_new(args, rules)
    late06 = short_cases(args, rules)
    original = observations(
        args.previous_optical, args.previous_phones, rules
    ) + additional(args.cache, rules)
    earlier = cached_cases(
        args.cache, args.previous_optical, args.previous_phones, rules
    )
    training = original + late08 + [normal] + late06
    for row in training + earlier:
        row["x"] = standing_reference(row["x"])
    lookup = {source_id(r): r for r in training}
    if len(lookup) != len(training) or set(lookup) & {source_id(r) for r in earlier}:
        raise ValueError("Duplicate source cycles across training and time panels")
    pair_map, _ = training_matches(training)
    source_people = sorted({r["person"] for r in training})
    inner = defaultdict(list)
    for u, v in combinations(source_people, 2):
        model = fit_excluding((u, v), training, pair_map, lookup, ("mixed",))["mixed"]
        for r in training:
            p = r["person"]
            if p in (u, v) and r["reference"] in ("pass", "fail"):
                inner[v if p == u else u].append(scalar_record(r, scores_for(model, r)))
    saved = read(FROZEN)
    previous = {source_id(r): r for r in saved["rows"]}
    groups = {
        "original": original,
        "extra_06": late06,
        "extra_08": late08,
        "previous_tail": earlier,
    }
    folds, records, tracks = {}, [], {}
    for held in sorted({r["person"] for r in original}):
        inner_rows = inner[held]
        if any(r["person"] == held for r in inner_rows) or len(
            {source_id(r) for r in inner_rows}
        ) != len(inner_rows):
            raise ValueError("Inner study contains duplicate or outer-held rows")
        cut = best_limits(inner_rows, "mixed")
        donors = sorted(set(source_people) - {held})
        folds[held] = {
            "training_people": donors,
            "inner_predictions": inner_rows,
            "two_class_cut": cut,
        }
        model = fit_excluding((held,), training, pair_map, lookup, ("mixed",))["mixed"]
        old = saved["folds"][held]
        if donors != old["training_people"]:
            raise ValueError("Frozen person split changed")
        for tag, group in groups.items():
            for r in group:
                if r["person"] != held:
                    continue
                pr = scores_for(model, r)
                row = scalar_record(r, pr)
                baseline = decision(r, pr, row, old["cutoffs"]["whole"], rules)
                expected = previous.pop(source_id(r))
                if (
                    expected["population"] != tag
                    or expected["reference"] != r["reference"]
                    or baseline != expected["methods"]["mixed_full_calibrated"]
                ):
                    raise ValueError(
                        "Prior held-person decisions or timing failed to reproduce"
                    )
                row.update(population=tag, two_class=decision(r, pr, row, cut, rules))
                records.append(row)
                tracks[source_id(r)] = (r, pr)
    if previous:
        raise ValueError("Missing frozen test repetitions")
    main_rows = [r for r in records if r["population"] == "original"]
    oracle = best_limits(main_rows, "mixed")
    for row in main_rows:
        r, pr = tracks[source_id(row)]
        row["retrospective_common"] = decision(r, pr, row, oracle, rules)
    limit = score(main_rows, "retrospective_common")
    if not np.isclose(limit["macro_f1"], oracle["macro_f1"], atol=1e-12, rtol=0):
        raise ValueError("Peak-count bound and actual signed decisions differ")
    tables = {
        tag: score([r for r in records if r["population"] == tag], "two_class")
        for tag in groups
    }
    write_json(
        args.out,
        {
            "plan_sha256": sha256(PLAN),
            "frozen_model_sha256": sha256(FROZEN),
            "source_bytes_added": 0,
            "folds": folds,
            "tables": tables,
            "retrospective_common_limit_original_only": {"cut": oracle, "table": limit},
            "rows": records,
        },
    )
    print(
        "Nested Macro-F1",
        tables["original"]["macro_f1"],
        "retrospective common cutoff limit",
        limit["macro_f1"],
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key, root in (
        ("cache", "outputs/c_external_200m/capital"),
        ("previous-optical", "outputs/c_effectiveness_1119/capital_four"),
        ("previous-phones", "outputs/c_effectiveness_1119/capital10_phones"),
        ("dest", "outputs/c_sumedipose_200m/capital_pair"),
        ("short-cache", "outputs/c_sumedipose_200m/capital_second"),
    ):
        p.add_argument("--" + key, type=Path, default=ROOT / root)
    p.set_defaults(fetch=False)
    p.add_argument("--out", type=Path, required=True)
    main(p.parse_args())
