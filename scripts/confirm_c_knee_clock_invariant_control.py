"""Test one held-out camera subject using optical normality across every admissible clock."""

import argparse
from collections import Counter
from itertools import groupby
from pathlib import Path

import numpy as np
from c_squat_optical_pelvis import capture_reference
from confirm_c_capital10_phone_knees import phone, view_clock
from confirm_c_external_squat import optical_data
from fetch_c_external_motion import EVIDENCE
from report_c_effectiveness import summarize
from study_c_dual_squat import DIMS, smooth, valleys_and_cycles
from study_c_expanded_camera_knees import additional
from study_c_frontal_knee_alignment import RULES
from study_c_knee_cycle_limits import limits, peak, predict
from study_c_knee_matched_controls import (
    fit_excluding,
    scores_for,
    source_id,
    training_matches,
)
from study_c_profile_knee_transfer import clock, pixel_joints
from study_c_projected_knee_motion import design
from study_c_side_pushups import ROOT, load_config, read, sha256, write_json
from study_c_signed_knee_state import decide, observations

PLAN = ROOT / "configs/c_knee_clock_invariant_control.json"
PREVIOUS = EVIDENCE / "knee_prior_score_limits.json"
LOCK = ROOT / "docs/C/evidence/camera_followup/dual_prefixes.json"
CLOCK_RESULT = LOCK.with_name("dual_results.json")
PERSON = "Capital/01"


def all_lags(signals, a, b, rules):
    by_lag = {}
    for lag in range(-150, 151):
        lo, hi = 4 * (a + lag), 4 * (b + lag + 1) - 1
        if lo < 0 or hi >= len(signals["bell"]):
            by_lag[lag] = "outside optical recording"
            continue
        check, _, _ = capture_reference(signals, lo, hi, 120, rules)
        by_lag[lag] = check["anatomical"]["agreement"]["verdict"]
    spans = []
    for verdict, members in groupby(by_lag, key=by_lag.get):
        values = list(members)
        spans.append({"lag_frames": [values[0], values[-1]], "verdict": verdict})
    counts = Counter(by_lag.values())
    return {
        "reference": "pass" if counts["pass"] == 301 else "unknown",
        "offset_counts": dict(counts),
        "ranges": spans,
    }


def run(cache, optics, phones, dual, out):
    rules = load_config(RULES).rules
    saved, manifest = read(PREVIOUS), read(LOCK)
    data = observations(optics, phones, rules) + additional(cache, rules)
    ids = {source_id(r): r for r in data}
    if {source_id(r) for r in saved["rows"]} != ids.keys() or any(
        r["person"] == PERSON for r in data
    ):
        raise ValueError("Control person in training or earlier cohort changed")
    pairs, _ = training_matches(data)
    classifiers = fit_excluding(
        (PERSON,), data, pairs, ids, ("ordinary", "matched", "mixed")
    )
    cal = limits(
        [
            {"person": r["person"], "peak": r["peaks"]["mixed"]["value"]}
            for r in saved["rows"]
            if r["reference"] == "pass" and r["peaks"]["mixed"]["value"] is not None
        ]
    )
    opt = saved["retrospective_cutoff_limits"]["mixed"]["cutoffs"]
    front = "03_markerless_data/01/front/Squat.csv"
    optical = "02_markerbased_data/01/Squat.trc"
    if sha256(dual / front) != manifest[front]["sha256"]:
        raise ValueError("Prior phone source changed")
    signals, height = optical_data(dual, {"member": optical, **manifest[optical]}, 30)
    raw = phone(dual / front, "01", "front", 30)
    qa, matches = view_clock(raw, height, rules)
    prior = next(
        v["clock"] for v in read(CLOCK_RESULT)["subjects"] if v["person"] == "01"
    )
    if qa != prior or matches or qa["accepted"]:
        raise ValueError("Original ambiguous clock differs")
    w = (raw[:, [0, 1, 4, 5], 2] >= rules.min_visibility).all(axis=1)
    h = (raw[:, 4:, 1] - raw[:, :2, 1]).mean(axis=1)
    turns, cycles = valleys_and_cycles(smooth(np.where(w, h, np.nan)))
    if [int(v) for v in turns] != qa["camera_valleys"] or len(cycles) != qa[
        "camera_complete_cycles"
    ]:
        raise ValueError("Camera-only cycle definition changed")
    rows = []
    for a, turn, b in cycles:
        t = clock(a, b)
        xy, valid = pixel_joints(raw[a : b + 1], DIMS[-1], False)
        x = design(np.where(valid[:, :, None], xy, np.nan))
        outcomes = {}
        for name, model in classifiers.items():
            prob = scores_for(model, {"x": x, "time": t})
            outpoints = {"fixed": decide(prob, t, 0.6, rules)}
            if name == "mixed":
                maximum = peak(prob, t)
                outpoints.update(
                    calibrated=predict(prob, t, maximum, cal, rules),
                    previous_best=predict(prob, t, maximum, opt, rules),
                )
            for variant, decision in outpoints.items():
                outname = name if variant == "fixed" else name + "_" + variant
                outcomes[outname] = decision
        rows.append(
            {
                "person": PERSON,
                "frames": [a, b],
                "turn": turn,
                "methods": outcomes,
                **all_lags(signals, a, b, rules),
            }
        )
    tables = {
        name: summarize(
            [
                (
                    r["reference"],
                    r["methods"][name]["decision"],
                    (r["frames"][1] - r["frames"][0]) / 30,
                    PERSON,
                )
                for r in rows
            ]
        )
        for name in rows[0]["methods"]
    }
    write_json(
        out,
        {
            "plan_sha256": sha256(PLAN),
            "sources": {k: manifest[k] for k in (front, optical)},
            "previous_panel_sha256": sha256(PREVIOUS),
            "old_camera_result_sha256": sha256(CLOCK_RESULT),
            "source_bytes_added": 0,
            "fit_subjects": sorted({r["person"] for r in data}),
            "clock": qa,
            "nested_held_control_limits": cal,
            "prior_retrospective_limits": opt,
            "rows": rows,
            "tables": tables,
        },
    )
    print(
        "summaries",
        {
            k: (
                v["known_reference"],
                v["unknown_reference"],
                v["false_positive"],
                v["rejected_known"],
            )
            for k, v in tables.items()
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("cache", "previous-optical", "previous-phones", "out"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument(
        "--dual", type=Path, default=ROOT / "data/public/c_camera_followup/dual"
    )
    a = parser.parse_args()
    if a.out.exists():
        raise FileExistsError(a.out)
    run(a.cache, a.previous_optical, a.previous_phones, a.dual, a.out)
