"""Transfer previous frontal rules to every unseen paired tail repetition of the excluded participant."""

import argparse
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from confirm_c_capital_complete_tails import (
    PRIOR,
    CapitalMembers,
    CapitalRanges,
    paired_front_rows,
)
from fetch_c_camera_evidence import publish
from fetch_c_external_motion import EVIDENCE, OPTICAL, PHONE
from study_c_expanded_camera_knees import additional
from study_c_frontal_knee_alignment import RULES
from study_c_knee_matched_controls import fit_excluding, source_id, training_matches
from study_c_paired_leg_training import score
from study_c_side_pushups import ROOT, load_config, read, sha256, write_json
from study_c_signed_knee_state import observations

PLAN = ROOT / "configs/c_capital_complete_paired_tail.json"
LAST = EVIDENCE / "capital_complete_motion_tails.json"


def main(a):
    if a.out.exists():
        raise FileExistsError(a.out)
    src = CapitalRanges(a)
    saved = read(LAST)
    src.include(saved["source_intervals"], a.unseen)
    records = read(PRIOR)["people"]
    opt, cam = (CapitalMembers(src, z, a.previous_optical) for z in (OPTICAL, PHONE))
    start = saved["total_tranche_bytes"]
    eligible = [
        p
        for p, r in records.items()
        if r["positive_in_trained_panel"]
        and start + opt.cost(p) + cam.cost(p) <= 200000000
    ]
    p = max(eligible, key=lambda s: records[s]["counts"]["fail"])
    if p != "08" or opt.cost(p) + cam.cost(p) != 3663451:
        raise ValueError("Registered participant or additional source cost changed")
    held = "Capital/" + p
    rules = load_config(RULES).rules
    panel = observations(a.previous_optical, a.previous_phones, rules) + additional(
        a.cache, rules
    )
    pairs, _ = training_matches(panel)
    models = fit_excluding(
        (held,), panel, pairs, {source_id(r): r for r in panel}, ("matched", "mixed")
    )
    fold = read(EVIDENCE / "knee_frontal_motion_gate.json")["folds"][held]
    if held in fold["eligible_donors"] or set(fold["eligible_donors"]) != {
        r["person"] for r in panel if r["person"] != held
    }:
        raise ValueError("A model or calibration fold includes the target")
    prior = max(
        records[p]["optical"]["seconds"], records[p]["confirmed_front"]["seconds"]
    )
    with TemporaryDirectory() as temp:
        work = Path(temp)
        file = work / f"{p}.trc"
        publish(file, opt.read(opt.name(p)))
        optical_sha = sha256(file)
        meta, grids, cycles = paired_front_rows(
            p,
            cam.read(cam.name(p)),
            cam,
            work,
            prior,
            models,
            fold["full_cut"],
            fold["phase_cut"],
            rules,
        )
    matched = {tuple(r["source_cycle"]) for r in grids}
    if len(matched) != len(grids):
        raise ValueError("Two front repetitions mapped to the same optical trough")
    receipts = src.receipts()
    added = sum(r["bytes"] for r in receipts)
    if added != opt.cost(p) + cam.cost(p):
        raise ValueError("Unexpected source byte overlap or missing receipt")
    expanded = [{**r, **r["methods"]} for r in grids]
    tables = {m: score(expanded, m) for m in grids[0]["methods"]} if grids else {}
    write_json(
        a.out,
        {
            "plan_sha256": sha256(PLAN),
            "previous_tranche_sha256": sha256(LAST),
            "excluded_person": held,
            "fold": fold,
            "cutoff_seconds_both_clocks": prior,
            "optical_sha256": optical_sha,
            "optical_crc32": f"{opt.members[opt.name(p)][2].CRC:08x}",
            "front": meta,
            "complete_optical_tail_counts": dict(
                Counter(c["whole"]["verdict"] for c in cycles)
            ),
            "cycles": cycles,
            "unmatched_optical_error_cycles": [
                r["frames"]
                for r in cycles
                if r["whole"]["verdict"] == "fail" and tuple(r["frames"]) not in matched
            ],
            "paired_rows": grids,
            "tables": tables,
            "source_intervals": receipts,
            "source_bytes_added": added,
            "total_tranche_bytes": start + added,
        },
    )
    print(
        "complete",
        len(cycles),
        Counter(c["whole"]["verdict"] for c in cycles),
        "clock",
        meta["clock"],
        "paired",
        len(grids),
        "new tranche total",
        start + added,
    )
    for m, r in tables.items():
        print(m, r["confusion"], r["sustained_same_side"])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for k, v in (
        ("cache", "outputs/c_external_200m/capital"),
        ("previous-optical", "outputs/c_effectiveness_1119/capital_four"),
        ("previous-phones", "outputs/c_effectiveness_1119/capital10_phones"),
        ("dest", "outputs/c_sumedipose_200m/capital_pair"),
        ("unseen", "outputs/c_sumedipose_200m/capital"),
    ):
        p.add_argument("--" + k, type=Path, default=ROOT / v)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--fetch", action="store_true")
    main(p.parse_args())
