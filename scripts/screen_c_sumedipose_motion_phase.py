"""Check for sustained bilateral knee differences during the loaded part of real squats."""

import argparse
from collections import Counter
from pathlib import Path

import numpy as np
from c_squat_optical_pelvis import signed_evidence
from c_sumedipose_source import Members, Source, arguments
from confirm_c_sumedipose_pilot import PUBLISHED_HZ
from screen_c_sumedipose_squats import full_cycles, traces
from study_c_frontal_knee_alignment import RULES
from study_c_side_pushups import ROOT, load_config, read, sha256, write_json

PLAN = ROOT / "configs/c_sumedipose_motion_phase.json"
EVIDENCE = ROOT / "docs/C/evidence/effectiveness"
STAGE1 = EVIDENCE / "sumedipose_optical.json"


def motion_phase(h, feet, floor, standing, lo, bottom, hi):
    active = np.flatnonzero(h[lo : hi + 1] <= 0.9 * standing) + lo
    for block in np.split(active, np.flatnonzero(np.diff(active) != 1) + 1):
        if (
            len(block) > 1
            and block[0] < bottom < block[-1]
            and block[0] > lo
            and block[-1] < hi
        ):
            a, b = int(block[0]), int(block[-1])
            offset = feet[a : b + 1] - floor
            return [a, b], bool(np.isfinite(offset).all() and np.max(offset) <= 60)
    return None, False


def run_trial(person, speed, archive, rules):
    name = f"{person}A3{speed}.json"
    _, _, info = archive.members[name]
    h, feet, signals = traces(archive.read(name))
    floor = np.nanpercentile(feet, 10, axis=0)
    standing = float(np.nanpercentile(h, 90))
    series = np.stack(list(signals.values()))
    rows = []
    for a, low, b in full_cycles(h):
        offset = feet[a : b + 1] - floor
        whole, _ = signed_evidence(series[:, a : b + 1], a, PUBLISHED_HZ, rules)
        planted = bool(np.isfinite(offset).all() and np.max(offset) <= 60)
        span, good = motion_phase(h, feet, floor, standing, a, low, b)
        phase = {"verdict": "unknown", "windows": []}
        if span:
            start, end = span
            phase, _ = signed_evidence(
                series[:, start : end + 1], start, PUBLISHED_HZ, rules
            )
        rows.append(
            {
                "frames": [a, low, b],
                "whole_reference": whole["verdict"] if planted else "unknown",
                "whole_grounded": planted,
                "whole_windows": whole["windows"],
                "phase_frames": span,
                "phase_grounded": good,
                "phase_reference": phase["verdict"] if good else "unknown",
                "phase_evidence": phase,
            }
        )
    return {
        "person": person,
        "speed": speed,
        "member": name,
        "datafile_id": archive.ident,
        "member_crc32": f"{info.CRC:08x}",
        "frames": len(h),
        "standing_height_mm": round(standing, 3),
        "cycles": rows,
    }


def has_both(rows):
    positive = [
        (p["person"], w["side"])
        for p in rows
        for c in p["cycles"]
        if c["phase_reference"] == "fail"
        for w in c["phase_evidence"]["windows"]
    ]
    return len({p for p, _ in positive}) >= 2 and {d for _, d in positive} == {
        "left",
        "right",
    }


def main(args):
    if args.out.exists():
        raise FileExistsError(args.out)
    src = Source(args.cache, args.pilot, args.catalog, args.fetch)
    stage1 = read(STAGE1)
    src.include(stage1["source_intervals"], args.first_cache)
    src.limit = 110000000
    original = {p["person"]: p for p in stage1["people"]}
    rules = load_config(RULES).rules
    people = sorted(
        (v["filesize"], n[:-4])
        for (folder, n), v in src.catalog.items()
        if folder == "WCS"
    )
    orders = []
    for speed in ("D1", "D2", "D3"):
        eligible = [
            p
            for _, p in people
            if (f"frames/C1/{p}", f"C1{p}A3{speed}.zip") in src.catalog
        ]
        if speed == "D1":
            eligible = list(original) + [p for p in eligible if p not in original]
        orders.extend((p, speed) for p in eligible)
    trials = []
    archive = {}
    seen = set()
    reason = "all eligible people and speeds"
    for p, speed in orders:
        if len(seen) == len(original) and has_both(trials):
            reason = "two people and both sides during the loaded squat"
            break
        if p not in archive:
            archive[p] = Members(src, "WCS", p + ".zip")
        z = archive[p]
        lo, hi, _ = z.members[p + "A3" + speed + ".json"]
        remaining = sum(
            b - a for a, b, f, _ in src.pieces(z.ident, lo, hi) if f is None
        )
        if remaining and src.used + remaining > src.limit:
            reason = "registered cumulative world allocation"
            break
        data = run_trial(p, speed, z, rules)
        if speed == "D1" and p in original:
            first = original[p]
            if [
                (r["frames"], r["reference"], r["agreement"]["windows"])
                for r in first["cycles"]
            ] != [
                (r["frames"], r["whole_reference"], r["whole_windows"])
                for r in data["cycles"]
            ]:
                raise ValueError("Prior optical cycle reference changed")
            seen.add(p)
        trials.append(data)
        cases = [
            (r["frames"], r["phase_evidence"]["windows"])
            for r in data["cycles"]
            if r["phase_reference"] == "fail"
        ]
        print(p, speed, "in-motion errors", cases, "new tranche", src.used, flush=True)
    receipts = src.receipts()
    write_json(
        args.out,
        {
            "plan_sha256": sha256(PLAN),
            "stage1_sha256": sha256(STAGE1),
            "stop_reason": reason,
            "prior_new_bytes": stage1["new_optical_bytes"],
            "this_stage_bytes": sum(r["bytes"] for r in receipts),
            "source_intervals": receipts,
            "reference_counts": dict(
                Counter(r["phase_reference"] for t in trials for r in t["cycles"])
            ),
            "trials": trials,
        },
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    arguments(p)
    p.set_defaults(cache=ROOT / "outputs/c_sumedipose_200m/extension")
    p.add_argument(
        "--first-cache", type=Path, default=ROOT / "outputs/c_sumedipose_200m/ranges"
    )
    main(p.parse_args())
