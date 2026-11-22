"""Inspect the frozen camera scores during the independent optical windows of Capital 06."""

import argparse
from hashlib import sha256 as digest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from confirm_c_capital10_phone_knees import phone
from confirm_c_knee_cached_tail import local_member, source_blocks
from diagnose_c_external_hip_offset import sustained_peak
from fetch_c_external_motion import EVIDENCE, PHONE, capital_entries, prefix
from study_c_dual_squat import DIMS
from study_c_expanded_camera_knees import additional
from study_c_frontal_knee_alignment import RULES
from study_c_knee_cycle_limits import peak, predict
from study_c_knee_matched_controls import (
    fit_excluding,
    scores_for,
    source_id,
    training_matches,
)
from study_c_knee_new_front_training import obtain_new
from study_c_profile_knee_transfer import clock, pixel_joints
from study_c_projected_knee_motion import design
from study_c_side_pushups import ROOT, load_config, read, sha256, write_json
from study_c_signed_knee_state import observations
from study_c_temporal_optical_knees import signed_comparison

FROZEN = EVIDENCE / "knee_new_front_training.json"
TAIL = EVIDENCE / "capital_second_paired_tail.json"
HELD = "Capital/06"


def supported_peak(time, values, include):
    values = [
        float(x) if keep and np.isfinite(x) else None
        for keep, x in zip(include, values, strict=True)
    ]
    result = sustained_peak(time, values)
    if result is not None:
        value, i, j = result
        return {"score": value, "ms": [int(time[i]), int(time[j])]}


def main(args):
    if args.out.exists():
        raise FileExistsError(args.out)
    tail = read(TAIL)
    if sha256(FROZEN) != tail["frozen_training_sha256"] or tail["person"] != HELD:
        raise ValueError("Frozen model or test person changed")
    rules = load_config(RULES).rules
    base = observations(
        args.previous_optical, args.previous_phones, rules
    ) + additional(args.cache, rules)
    extra, normal = obtain_new(args, rules)
    donors = [r for r in base + extra + [normal] if r["person"] != HELD]
    fold = read(FROZEN)["folds"][HELD]
    if set(fold["training_people"]) != {r["person"] for r in donors}:
        raise ValueError("Training donors differ from frozen fold")
    cutoff = fold["cutoffs"]["whole"]
    if HELD in cutoff["people"]:
        raise ValueError("Held person appears in calibration")
    pairs, _ = training_matches(donors)
    model = fit_excluding(
        (HELD,), donors, pairs, {source_id(r): r for r in donors}, ("mixed",)
    )["mixed"]
    member = read(EVIDENCE / "knee_cached_tail.json")["archives"][PHONE]["06"]["member"]
    bounds = capital_entries(args.previous_optical, PHONE)[member]
    blocks = source_blocks(args.cache, args.previous_optical, args.previous_phones)[
        PHONE
    ]
    lines, _ = local_member(member, *bounds, blocks)
    seconds = tail["front"]["front_seconds"]
    blob = prefix(lines, False, seconds)
    if digest(blob).hexdigest() != tail["front"]["front_prefix_sha256"]:
        raise ValueError("Frozen camera source changed")
    with TemporaryDirectory() as temp:
        path = Path(temp) / "06.csv"
        path.write_bytes(blob)
        raw = phone(path, "06", "front", seconds)

    # The control set includes every optically normal repetition on both disjoint panels.
    controls = []
    for r in base:
        if r["person"] == HELD and r["reference"] == "pass":
            controls.append(
                {
                    "frames": r["frames"],
                    "panel": "original",
                    "peak_either_side": peak(scores_for(model, r), r["time"]),
                }
            )
    rows = []
    for r in tail["paired_rows"]["augmented"]:
        a, b = r["frames"]
        t = clock(a, b)
        xy, good = pixel_joints(raw[a : b + 1], DIMS[-1], False)
        prob = scores_for(
            model, {"x": design(np.where(good[:, :, None], xy, np.nan)), "time": t}
        )
        lo, hi = r["optical_frames"]
        ticks = np.arange(lo, hi + 1, 4)
        if len(ticks) != len(t):
            raise ValueError("Camera and optical clocks have differing lengths")
        signed = np.zeros(len(t), dtype=int)
        for w in r["optical_windows"]:
            left, _, right = w["frames"]
            signed[(left <= ticks) & (ticks <= right)] = {"right": 1, "left": -1}[
                w["side"]
            ]
        whole = peak(prob, t)
        pred = predict(prob, t, whole, cutoff, rules)
        if {**pred, **signed_comparison(pred, signed, t, rules)} != r["methods"][
            "mixed_full_calibrated"
        ]:
            raise ValueError(
                "Recorded decision, timing or reference mask failed to reproduce"
            )
        if r["reference"] == "pass":
            controls.append(
                {"frames": r["frames"], "panel": "tail", "peak_either_side": whole}
            )
        if r["reference"] != "fail":
            continue
        # Every reference error on this extension is right-sided. Keep the sign explicit.
        if set(signed) - {0, 1} or not (signed == 1).any():
            raise ValueError(
                "This right-sided comparison requires the documented optical population"
            )
        mask = signed == 1
        correct = supported_peak(t, prob[:, 2], mask)
        opposite = supported_peak(t, prob[:, 0], mask)
        right_dominant = mask & (prob[:, 2] > prob[:, 0])
        rows.append(
            {
                "frames": r["frames"],
                "optical_windows": r["optical_windows"],
                "reference_camera_ticks": int(mask.sum()),
                "observed_reference_ticks": int(
                    np.isfinite(prob[mask]).all(axis=1).sum()
                ),
                "right_above_left_ticks": int(right_dominant.sum()),
                "right_above_left_for_100ms": supported_peak(
                    t, prob[:, 2], right_dominant
                )
                is not None,
                "right_peak_inside_reference": correct,
                "left_peak_inside_reference": opposite,
            }
        )
    if len({tuple(c["frames"]) for c in controls}) != len(controls):
        raise ValueError("Duplicate controls")
    observed = [
        c["peak_either_side"] for c in controls if c["peak_either_side"] is not None
    ]
    for r in rows:
        event = r["right_peak_inside_reference"]
        r["normal_reps_reaching_or_exceeding_true_side_peak"] = (
            sum(v >= event["score"] for v in observed) if event is not None else None
        )
    write_json(
        args.out,
        {
            "scope": "Retrospective comparison of frozen scores at optical error times. Control comparisons count threshold crossings on either side, prior to any abstention or conflicting windows. Each repetition belongs to the same held-out person.",
            "person": HELD,
            "source_bytes_added": 0,
            "frozen_training_sha256": sha256(FROZEN),
            "paired_tail_sha256": sha256(TAIL),
            "calibrated_low": cutoff["low"],
            "calibrated_high": cutoff["high"],
            "normal_controls": controls,
            "measurable_normal_controls": len(observed),
            "errors": rows,
        },
    )
    print(
        "errors",
        len(rows),
        "true side favored for 100 ms",
        sum(r["right_above_left_for_100ms"] for r in rows),
        "measurable normal controls",
        len(observed),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name, default in (
        ("cache", "outputs/c_external_200m/capital"),
        ("previous-optical", "outputs/c_effectiveness_1119/capital_four"),
        ("previous-phones", "outputs/c_effectiveness_1119/capital10_phones"),
        ("dest", "outputs/c_sumedipose_200m/capital_pair"),
    ):
        parser.add_argument("--" + name, type=Path, default=ROOT / default)
    parser.set_defaults(fetch=False)
    parser.add_argument("--out", type=Path, required=True)
    main(parser.parse_args())
