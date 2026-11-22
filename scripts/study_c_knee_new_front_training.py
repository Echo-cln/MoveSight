"""Refit using the newly observed true signed errors, leaving whole people out at every level."""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256 as digest
from itertools import combinations
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from c_squat_optical_pelvis import capture_reference
from confirm_c_capital10_phone_knees import phone
from confirm_c_capital_complete_tails import CapitalMembers, CapitalRanges, optical_rows
from confirm_c_knee_cached_tail import local_member, source_blocks, whole_seconds
from fetch_c_camera_evidence import publish
from fetch_c_external_motion import EVIDENCE, OPTICAL, PHONE, capital_entries, prefix
from score_c_sumedipose_frontal import POSES, SOURCES, image_observations
from study_c_dual_squat import DIMS
from study_c_expanded_camera_knees import additional
from study_c_frontal_knee_alignment import RULES
from study_c_knee_cycle_limits import limits, peak
from study_c_knee_frontal_motion_gate import analyze, phase_slice
from study_c_knee_matched_controls import (
    cached_cases,
    fit_excluding,
    scores_for,
    source_id,
    training_matches,
)
from study_c_paired_leg_training import score
from study_c_profile_knee_transfer import clock, pixel_joints
from study_c_projected_knee_motion import design
from study_c_side_pushups import ROOT, load_config, read, sha256, write_json
from study_c_signed_knee_state import observations

PLAN = ROOT / "configs/c_knee_new_camera_training.json"
CAP = EVIDENCE / "capital_paired_full_tail.json"
BASE = EVIDENCE / "knee_frontal_motion_gate.json"
SHORT = EVIDENCE / "capital_second_paired_tail.json"
SHORT_PLAN = ROOT / "configs/c_knee_short_front_training.json"
FIRST_FIT = EVIDENCE / "knee_new_front_training.json"


def capital_cases(person, op, mp, blob, cutoff, paired, rules):
    who = "Capital/" + person
    cases = []
    lines = blob.splitlines()
    sec = whole_seconds(lines, False)
    publish(mp, prefix(lines, False, sec))
    raw = phone(mp, person, "front", sec)
    _, _, sig = optical_rows(op, cutoff, rules)
    for row in paired:
        a0, b = row["frames"]
        lo, hi = row["optical_frames"]
        ref, mask, _ = capture_reference(sig, lo, hi, 120, rules)
        if (
            ref["anatomical"]["agreement"]["verdict"] != row["reference"]
            or ref["anatomical"]["agreement"]["windows"] != row["optical_windows"]
        ):
            raise ValueError("Signed holdout reference changed")
        xy, g = pixel_joints(raw[a0 : b + 1], DIMS[-1], False)
        absolute = np.maximum(
            np.abs(sig["bell"][lo : hi + 1 : 4]),
            np.abs(sig["harrington"][lo : hi + 1 : 4]),
        )
        y = np.where(
            mask[::4] != 0,
            mask[::4],
            np.where(absolute <= rules.squat_symmetry_pass_max_deg, 0, np.nan),
        )
        if row["reference"] == "unknown":
            y[:] = np.nan
        cases.append(
            {
                "person": who,
                "source": "Capital",
                "frames": [a0, b],
                "reference": row["reference"],
                "x": design(np.where(g[:, :, None], xy, np.nan)),
                "time": clock(a0, b),
                "ref_mask": mask[::4],
                "y": y,
            }
        )
    return cases


def obtain_new(a, rules):
    cap = read(CAP)
    who = cap["excluded_person"]
    person = who.split("/")[1]
    src = CapitalRanges(a)
    opt, cam = (CapitalMembers(src, n, a.previous_optical) for n in (OPTICAL, PHONE))
    with TemporaryDirectory() as folder:
        op = Path(folder) / "original.trc"
        mp = op.with_suffix(".csv")
        publish(op, opt.read(opt.name(person)))
        blob = cam.read(cam.name(person))
        if (
            sha256(op) != cap["optical_sha256"]
            or digest(blob).hexdigest() != cap["front"]["front_original_sha256"]
        ):
            raise ValueError("New training inputs differ from their scored sources")
        cases = capital_cases(
            person,
            op,
            mp,
            blob,
            cap["cutoff_seconds_both_clocks"],
            cap["paired_rows"],
            rules,
        )
    photos = read(POSES)
    inputs = read(SOURCES)
    if photos["sources_sha256"] != sha256(SOURCES):
        raise ValueError("External image chain changed")
    control = []
    for group, est in zip(inputs["grids"], photos["records"], strict=True):
        if (
            group["grid"] != "neighbor"
            or group["reference"]["whole_reference"] != "pass"
        ):
            continue
        if group["speed"] != "D1" or est["cycle_index"] != group["cycle_index"]:
            raise ValueError("Expected a single original control cycle")
        xy, t, _ = image_observations(est, group)
        n = len(t)
        control.append(
            {
                "person": "SUMediPose/S14",
                "source": "SUMediPose",
                "recording": "S14A3D1",
                "frames": [group["samples"][i]["target"] // 2 for i in (0, -1)],
                "reference": "pass",
                "x": design(xy),
                "time": t,
                "y": np.zeros(n),
                "ref_mask": np.zeros(n, dtype=int),
            }
        )
    if len(control) != 1:
        raise ValueError("Duplicated or missing external control")
    return cases, control[0]


def short_cases(a, rules):
    """Restore the 06 inputs and reconstruct signed frame supervision from optical data."""
    tail = read(SHORT)
    if tail["person"] != "Capital/06" or tail["frozen_training_sha256"] != sha256(
        FIRST_FIT
    ):
        raise ValueError("Second held-person test differs from its published inputs")
    blocks = source_blocks(a.cache, a.previous_optical, a.previous_phones)
    for entry in tail["source_intervals"]:
        path = a.short_cache / entry["file"]
        archive, lo, hi = map(int, path.name.split(".")[:3])
        if (
            archive != 2
            or path.stat().st_size != hi - lo
            or sha256(path) != entry["sha256"]
        ):
            raise ValueError("Changed source block for Capital 06")
        blocks[OPTICAL].append((lo, hi, path, entry["sha256"]))
    old = read(EVIDENCE / "knee_cached_tail.json")["archives"]
    blobs = {}
    for name in (OPTICAL, PHONE):
        key = old[name]["06"]["member"]
        bounds = capital_entries(a.previous_optical, name)[key]
        lines, _ = local_member(key, *bounds, sorted(blocks[name]))
        tag = tail["prefixes"][name]
        blobs[name] = prefix(lines, name == OPTICAL, tag["seconds"])
        if digest(blobs[name]).hexdigest() != tag["prefix_sha256"]:
            raise ValueError("Second held-person source failed to reproduce")
    with TemporaryDirectory() as temp:
        op = Path(temp) / "06.trc"
        publish(op, blobs[OPTICAL])
        return capital_cases(
            "06",
            op,
            op.with_suffix(".csv"),
            blobs[PHONE],
            tail["cutoff_seconds_both_clocks"],
            tail["paired_rows"]["augmented"],
            rules,
        )


def standing_reference(x):
    """Subtract a repetition's camera-measured standing asymmetry from its signed features."""
    if x.ndim != 2 or x.shape[1] != 50:
        raise ValueError("Expected the original fifty camera features")
    result = x.copy()
    good = np.isfinite(x).all(axis=1)
    index = np.arange(len(x))
    edges = (index < len(x) / 4) | (index >= 3 * len(x) / 4)
    if good.any():
        standing = good & edges & (x[:, -1] >= np.percentile(x[good, -1], 80))
        if standing.sum() >= 4:
            result[:, :10] -= np.median(x[standing, :10], axis=0)
            result[:, 10:20] = result[:, :10] * x[:, 40:50]
            return result
    result[:] = np.nan
    return result


def main(a):
    if a.out.exists():
        raise FileExistsError(a.out)
    rules = load_config(RULES).rules
    extra, normal = obtain_new(a, rules)
    base = read(BASE)
    old = observations(a.previous_optical, a.previous_phones, rules) + additional(
        a.cache, rules
    )
    tails = cached_cases(a.cache, a.previous_optical, a.previous_phones, rules)
    short = short_cases(a, rules) if a.short_transfer else []
    if a.short_transfer == "standing":
        for r in old + extra + short + [normal] + tails:
            r["x"] = standing_reference(r["x"])
    all_inputs = old + extra + [normal] + short
    lookup = {source_id(r): r for r in all_inputs}
    if len(lookup) != len(all_inputs) or set(lookup) & {source_id(r) for r in tails}:
        raise ValueError("Repeated source cycles")
    for r in extra + short:
        if any(
            s["person"] == r["person"]
            and r["frames"][0] <= s["frames"][-1]
            and s["frames"][0] <= r["frames"][-1]
            for s in old + tails
        ):
            raise ValueError("Tail frames overlap a previous episode")
    donors = sorted({r["person"] for r in all_inputs})
    original = sorted({r["person"] for r in old})
    pairs, _ = training_matches(all_inputs)
    inner = defaultdict(lambda: defaultdict(list))
    for u, v in combinations(donors, 2):
        fit = fit_excluding((u, v), all_inputs, pairs, lookup, ("mixed",))["mixed"]
        for r in all_inputs:
            p = r["person"]
            if p not in (u, v) or r["reference"] != "pass":
                continue
            pr = scores_for(fit, r)
            t = r["time"]
            sl = phase_slice(r["x"], t)
            for name, subset in (("whole", slice(None)), ("phase", sl)):
                if subset is None:
                    continue
                val = peak(pr[subset], t[subset])
                if val is not None:
                    inner[v if p == u else u][name].append({"person": p, "peak": val})
    tables = {}
    rows = []
    folds = {}
    populations_in = {"original": old, "extra_08": extra, "previous_tail": tails}
    if a.short_transfer:
        populations_in["extra_06"] = short
    for held in original:
        fits = fit_excluding((held,), all_inputs, pairs, lookup, ("mixed", "matched"))
        cut = {k: limits(v) for k, v in inner[held].items()}
        if held in cut["whole"]["people"] or held in cut["phase"]["people"]:
            raise ValueError("Inner person leakage")
        folds[held] = {
            "training_people": [p for p in donors if p != held],
            "cutoffs": cut,
            "added_late_cycles_in_training": sum(r["person"] != held for r in extra),
            "new_normal_controls_in_training": int(held != normal["person"]),
        }
        if a.short_transfer:
            folds[held]["short_tail_cycles_in_training"] = sum(
                r["person"] != held for r in short
            )
        for tag, subset in populations_in.items():
            for r in subset:
                if r["person"] != held:
                    continue
                result = analyze(r, fits, cut["whole"], cut["phase"], rules)
                historical = analyze(
                    r,
                    fits,
                    base["folds"][held]["full_cut"],
                    base["folds"][held]["phase_cut"],
                    rules,
                )
                m = result["methods"]
                m["mixed_full_previous_cut"] = historical["methods"][
                    "mixed_full_calibrated"
                ]
                m["mixed_phase_previous_cut"] = historical["methods"][
                    "mixed_phase_phase_cut"
                ]
                rows.append(
                    {
                        "population": tag,
                        "person": held,
                        "frames": r["frames"],
                        "reference": r["reference"],
                        **result,
                    }
                )
    populations = {k: [r for r in rows if r["population"] == k] for k in populations_in}
    populations["original_people_other_than_08"] = [
        r for r in populations["original"] if r["person"] != "Capital/08"
    ]
    if a.short_transfer:
        populations["original_people_other_than_06"] = [
            r for r in populations["original"] if r["person"] != "Capital/06"
        ]
    for name, sub in populations.items():
        merged = [{**r, **r["methods"]} for r in sub]
        tables[name] = {m: score(merged, m) for m in sub[0]["methods"]}
    count = Counter(
        int(s)
        for r in extra
        for s in r["y"][np.isfinite(r["y"]) & np.isfinite(r["x"]).all(axis=1)]
    )
    extra_details = {}
    if a.short_transfer:
        if a.short_transfer == "raw":
            expected = {
                source_id(r): r["methods"]["mixed_full_calibrated"]
                for r in read(SHORT)["paired_rows"]["augmented"]
            }
            previous = read(FIRST_FIT)
            if folds["Capital/06"]["cutoffs"] != previous["folds"]["Capital/06"][
                "cutoffs"
            ] or expected != {
                source_id(r): r["methods"]["mixed_full_calibrated"]
                for r in populations["extra_06"]
            }:
                raise ValueError(
                    "Adding 06 changed its own excluded training or calibration fold"
                )
        extra_details = {
            "short_transfer": a.short_transfer,
            "previous_fit_sha256": sha256(FIRST_FIT),
            "second_optical_sha256": sha256(SHORT),
            "short_observed_frames_before_mirroring": dict(
                Counter(
                    int(v)
                    for r in short
                    for v in r["y"][
                        np.isfinite(r["y"]) & np.isfinite(r["x"]).all(axis=1)
                    ]
                )
            ),
            "cycles_with_camera_features": {
                k: sum(np.isfinite(r["x"]).all(axis=1).any().item() for r in obs)
                for k, obs in populations_in.items()
            },
        }
    write_json(
        a.out,
        {
            **extra_details,
            "plan_sha256": sha256(SHORT_PLAN if a.short_transfer else PLAN),
            "original_sha256": sha256(BASE),
            "extra_optical_sha256": sha256(CAP),
            "normal_camera_sha256": sha256(POSES),
            "source_bytes_added": 0,
            "extra_observed_frames_before_mirroring": dict(count),
            "new_normal_observed_frames": int(
                np.isfinite(normal["x"]).all(axis=1).sum()
            ),
            "folds": folds,
            "tables": tables,
            "rows": rows,
        },
    )
    for group in ("original", "original_people_other_than_08", "extra_08"):
        print(
            group,
            {
                m: (
                    round(v["macro_f1"], 4),
                    v["false_positive"],
                    v["wrong_pass"],
                    v["rejected_known"],
                    v["sustained_same_side"],
                )
                for m, v in tables[group].items()
            },
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for k, v in (
        ("cache", "outputs/c_external_200m/capital"),
        ("previous-optical", "outputs/c_effectiveness_1119/capital_four"),
        ("previous-phones", "outputs/c_effectiveness_1119/capital10_phones"),
        ("dest", "outputs/c_sumedipose_200m/capital_pair"),
    ):
        p.add_argument("--" + k, type=Path, default=ROOT / v)
    p.add_argument("--short-transfer", choices=("raw", "standing"))
    p.add_argument(
        "--short-cache",
        type=Path,
        default=ROOT / "outputs/c_sumedipose_200m/capital_second",
    )
    p.set_defaults(fetch=False)
    p.add_argument("--out", type=Path, required=True)
    main(p.parse_args())
