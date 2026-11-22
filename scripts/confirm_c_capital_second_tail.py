"""Compare pre- and post-augmentation models on new tail data of a second excluded person."""

import argparse
from collections import Counter
from hashlib import sha256 as digest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from confirm_c_capital_complete_tails import (
    CapitalMembers,
    CapitalRanges,
    paired_front_rows,
)
from confirm_c_knee_cached_tail import local_member, source_blocks, whole_seconds
from fetch_c_camera_evidence import publish
from fetch_c_external_motion import EVIDENCE, OPTICAL, PHONE, capital_entries, prefix
from study_c_expanded_camera_knees import additional
from study_c_frontal_knee_alignment import RULES
from study_c_knee_matched_controls import fit_excluding, source_id, training_matches
from study_c_knee_new_front_training import obtain_new
from study_c_paired_leg_training import score
from study_c_side_pushups import ROOT, load_config, read, sha256, write_json
from study_c_signed_knee_state import observations

PLAN = ROOT / "configs/c_capital_second_paired_tail.json"
NEW = EVIDENCE / "knee_new_front_training.json"
LAST = EVIDENCE / "capital_paired_full_tail.json"


def main(a):
    if a.out.exists():
        raise FileExistsError(a.out)
    prior = read(LAST)["total_tranche_bytes"]
    person = "06"
    held = "Capital/06"
    lo, hi = 152043520, 153293520
    if prior + hi - lo > 200000000:
        raise ValueError("Third-tranche source allowance exceeded")
    src = CapitalRanges(a)
    src.limit = hi - lo
    if src.original_cost(2, lo, hi) != hi - lo:
        raise ValueError("Registered byte interval is not wholly new")
    src.take(2, lo, hi)
    f = src.cache / f"2.{lo}.{hi}.bin"
    archive = source_blocks(a.cache, a.previous_optical, a.previous_phones)
    archive[OPTICAL] = sorted([*archive[OPTICAL], (lo, hi, f, sha256(f))])
    old = read(EVIDENCE / "knee_cached_tail.json")["archives"]
    blobs = {}
    details = {}
    for name in (OPTICAL, PHONE):
        tag = old[name][person]
        key = tag["member"]
        is_opt = name == OPTICAL
        offset, size = capital_entries(a.previous_optical, name)[key]
        lines, manifest = local_member(key, offset, size, archive[name])
        if digest(prefix(lines, is_opt, tag["seconds"])).hexdigest() != tag["sha256"]:
            raise ValueError("Earlier verified source changed")
        sec = whole_seconds(lines, is_opt)
        blobs[name] = prefix(lines, is_opt, sec)
        details[name] = {
            "seconds": sec,
            "previous_seconds": tag["seconds"],
            "prefix_sha256": digest(blobs[name]).hexdigest(),
            **manifest,
        }
    rules = load_config(RULES).rules
    base = observations(a.previous_optical, a.previous_phones, rules) + additional(
        a.cache, rules
    )
    extra, normal = obtain_new(
        SimpleNamespace(**(vars(a) | {"dest": a.pair_cache, "fetch": False})), rules
    )
    gates = read(EVIDENCE / "knee_frontal_motion_gate.json")["folds"][held]
    revised = read(NEW)["folds"][held]
    prior_frames = [
        r["frames"]
        for r in read(EVIDENCE / "knee_matched_controls.json")["rows"]
        + read(EVIDENCE / "knee_matched_controls.json")["cached_rows"]
        if r["person"] == held
    ]
    where = CapitalMembers(src, PHONE, a.previous_optical)
    predictions = {}
    tables = {}
    with TemporaryDirectory() as folder:
        work = Path(folder)
        publish(work / (person + ".trc"), blobs[OPTICAL])
        for label, pool, fold, wcut, pcut in (
            (
                "original",
                base,
                gates["eligible_donors"],
                gates["full_cut"],
                gates["phase_cut"],
            ),
            (
                "augmented",
                base + extra + [normal],
                revised["training_people"],
                revised["cutoffs"]["whole"],
                revised["cutoffs"]["phase"],
            ),
        ):
            if (
                set(fold) != {r["person"] for r in pool if r["person"] != held}
                or held in wcut["people"]
                or held in pcut["people"]
            ):
                raise ValueError("Held subject leakage")
            pairs, _ = training_matches(pool)
            models = fit_excluding(
                (held,),
                pool,
                pairs,
                {source_id(r): r for r in pool},
                ("mixed", "matched"),
            )
            meta, rows, cycles = paired_front_rows(
                person,
                blobs[PHONE],
                where,
                work,
                64,
                models,
                wcut,
                pcut,
                rules,
                complete_front=False,
            )
            if any(
                a0 <= r["frames"][1] and r["frames"][0] <= b
                for r in rows
                for a0, b in prior_frames
            ):
                raise ValueError("Overlap in camera test windows")
            predictions[label] = rows
            merged = [{**r, **r["methods"]} for r in rows]
            tables[label] = (
                {m: score(merged, m) for m in rows[0]["methods"]} if rows else {}
            )
    receipts = src.receipts()
    used = sum(i["bytes"] for i in receipts)
    if used != hi - lo:
        raise ValueError("New optical interval accounting changed")
    write_json(
        a.out,
        {
            "plan_sha256": sha256(PLAN),
            "frozen_training_sha256": sha256(NEW),
            "previous_receipt_sha256": sha256(LAST),
            "person": held,
            "prefixes": details,
            "cutoff_seconds_both_clocks": 64,
            "front": meta,
            "optical_cycles": cycles,
            "paired_rows": predictions,
            "tables": tables,
            "previously_examined_front_intervals": prior_frames,
            "source_intervals": receipts,
            "source_bytes_added": used,
            "total_tranche_bytes": prior + used,
        },
    )
    print(
        "new optical",
        details[OPTICAL]["seconds"],
        "seconds; reference",
        Counter(c["whole"]["verdict"] for c in cycles),
        "clock",
        meta["camera_status"],
        "matched",
        len(rows),
        "new tranche",
        prior + used,
    )
    for group, tr in tables.items():
        print(
            group,
            {
                m: (v["confusion"], v["sustained_same_side"])
                for m, v in tr.items()
                if m
                in ("mixed_full_fixed", "mixed_phase_fixed", "mixed_full_calibrated")
            },
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for k, v in (
        ("cache", "outputs/c_external_200m/capital"),
        ("previous-optical", "outputs/c_effectiveness_1119/capital_four"),
        ("previous-phones", "outputs/c_effectiveness_1119/capital10_phones"),
        ("dest", "outputs/c_sumedipose_200m/capital_second"),
        ("pair-cache", "outputs/c_sumedipose_200m/capital_pair"),
    ):
        p.add_argument("--" + k, type=Path, default=ROOT / v)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--fetch", action="store_true")
    main(p.parse_args())
