"""Evaluate same-person, same-phase normal frames as supervision for frontal knee differences."""

import argparse
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from c_squat_optical_pelvis import capture_reference
from confirm_c_capital10_phone_knees import phone
from confirm_c_external_squat import optical_data
from confirm_c_knee_cached_tail import PRIOR, recover
from fetch_c_external_motion import EVIDENCE, OPTICAL, PHONE
from study_c_dual_squat import DIMS
from study_c_expanded_camera_knees import additional
from study_c_frontal_knee_alignment import RULES
from study_c_knee_cycle_limits import limits, peak, predict
from study_c_knee_previous_repetitions import phase_clock
from study_c_paired_leg_training import score
from study_c_profile_knee_transfer import clock, pixel_joints
from study_c_projected_knee_motion import design
from study_c_side_pushups import ROOT, load_config, read, sha256, write_json
from study_c_signed_knee_state import (
    balanced_samples,
    decide,
    fit_classifiers,
    observations,
    probabilities,
    reflect,
)
from study_c_temporal_optical_knees import signed_comparison

PLAN = ROOT / "configs/c_knee_matched_controls.json"
TAIL = EVIDENCE / "knee_cached_tail.json"
WINDOWS = EVIDENCE / "knee_cached_optical_windows.json"
METHODS = ("ordinary", "matched", "mixed", "mixed_calibrated")


def source_id(row):
    return row["person"], *row["frames"]


def find_matches(group):
    """Optical labels enter here only for selecting audited training/evaluation pairs."""
    controls = []
    events = []
    counts = Counter()
    for r in group:
        if r["reference"] not in ("pass", "fail"):
            continue
        height = r["x"][:, 49]
        phase = phase_clock(r["time"], height)
        observable = np.isfinite(r["x"]).all(axis=1)
        if r["reference"] == "fail":
            event = np.abs(r["y"]) == 1
            counts["optical_event_camera_frames"] += int(event.sum())
            counts["missing_pose_or_phase"] += int(
                (event & (~observable | (phase is None))).sum()
            )
            if phase is not None:
                events.append((r, phase, height, np.flatnonzero(event & observable)))
        elif phase is not None:
            # Every control comes from a different, fully normal repetition.
            use = np.flatnonzero(observable & (r["y"] == 0))
            controls.append((r, phase, height, use))
    matches = []
    for r, phase, height, indices in events:
        start, end = r["frames"]
        for i in indices:
            found = []
            for other, ph, h, use in controls:
                first, last = other["frames"]
                if not (last < start or end < first):
                    raise ValueError(
                        "Overlapping source repetitions in matched supervision"
                    )
                dp, dh = abs(ph[use] - phase[i]), abs(h[use] - height[i])
                cand = np.flatnonzero(
                    ((ph[use] <= 1) == (phase[i] <= 1)) & (dp <= 0.12) & (dh <= 0.10)
                )
                if not len(cand):
                    continue
                d = (dp[cand] / 0.12) ** 2 + (dh[cand] / 0.10) ** 2
                k = int(np.argmin(d))
                at = int(use[cand[k]])
                found.append((float(d[k]), first + at, source_id(other), at))
            if not found:
                counts["no_matching_control"] += 1
                continue
            selected = sorted(found)[:3]
            counts["matched_frames"] += 1
            matches.append(
                (
                    source_id(r),
                    int(i),
                    int(r["y"][i]),
                    [(key, j) for _, _, key, j in selected],
                )
            )
    return matches, counts


def matched_training(matches, lookup):
    repeats = defaultdict(set)
    frames = Counter(key for key, _, _, _ in matches)
    for key in frames:
        repeats[key[0]].add(key)
    if not repeats:
        return None
    samples, states, weights = [], [], []
    for key, index, sign, negative in matches:
        p = key[0]
        weight = 1 / (len(repeats) * len(repeats[p]) * frames[key])
        value = lookup[key]["x"][index]
        samples.extend([value, reflect(value[None])[0]])
        states.extend([sign, -sign])
        weights.extend([weight / 3, weight / 3])
        for other, i in negative:
            control = lookup[other]["x"][i]
            samples.extend([control, reflect(control[None])[0]])
            states.extend([0, 0])
            weights.extend([weight / (6 * len(negative))] * 2)
    x, y, w = np.stack(samples), np.asarray(states), np.asarray(weights)
    for c in (-1, 0, 1):
        np.testing.assert_allclose(w[y == c].sum(), 1 / 3, atol=1e-10)
    return x, y, w


def fit_excluding(excluded, records, pairs_by_person, inputs, choices):
    donors = [r for r in records if r["person"] not in excluded]
    selected = [
        v
        for person, rows in pairs_by_person.items()
        if person not in excluded
        for v in rows
    ]
    base_x, base_y, base_w, _ = balanced_samples(donors)
    size = base_w.sum()
    specific = matched_training(selected, inputs)
    fits = {}
    for name in choices:
        if name == "ordinary":
            x, y, w = base_x, base_y, base_w
        elif specific is None:
            fits[name] = None
            continue
        else:
            x, y, w = specific
            w = w * size / w.sum()
            if name == "mixed":
                x, y = np.vstack([base_x, x]), np.r_[base_y, y]
                w = np.r_[base_w, w] / 2
        fits[name] = fit_classifiers(x, y, w, ("linear",))["linear"]
    return fits


def scores_for(model, r):
    return (
        probabilities(model, r["x"])
        if model is not None
        else np.full((len(r["time"]), 3), np.nan)
    )


def grade(r, fits, threshold, rules):
    output, scores = {}, {}
    for name, model in fits.items():
        prob = scores_for(model, r)
        scores[name] = prob
        output[name] = decide(prob, r["time"], 0.6, rules)
    prob = scores["mixed"]
    output["mixed_calibrated"] = predict(
        prob, r["time"], peak(prob, r["time"]), threshold, rules
    )
    for d in output.values():
        d.update(signed_comparison(d, r["ref_mask"], r["time"], rules))
    return output, scores


def held_rank(pairs, scores):
    rows = []
    for source, frame, sign, matches in pairs:
        comparisons = []
        for other, index in matches:
            results = {}
            for name, risk in scores[source].items():
                event = risk[frame, sign + 1]
                normal = scores[other][name][index, sign + 1]
                if np.isfinite(event) and np.isfinite(normal):
                    results[name] = float(event > normal) + 0.5 * float(event == normal)
            comparisons.append(
                {
                    "control_rep": list(other[1:]),
                    "frame": other[1] + index,
                    "ordered": results,
                }
            )
        rows.append(
            {
                "rep": list(source[1:]),
                "frame": source[1] + frame,
                "side": "right" if sign == 1 else "left",
                "controls": comparisons,
            }
        )
    stats = {}
    for name in ("ordinary", "matched", "mixed"):
        rates = []
        n = 0
        for row in rows:
            values = [
                c["ordered"][name] for c in row["controls"] if name in c["ordered"]
            ]
            if values:
                n += len(values)
                rates.append(np.mean(values))
        stats[name] = {
            "pairs": n,
            "frames": len(rates),
            "event_weighted_concordance": float(np.mean(rates)) if rates else None,
        }
    return stats, rows


def cached_cases(cache, extension, phones, rules):
    tail, extra = read(TAIL), read(WINDOWS)
    unique = {}
    for r in tail["rows"] + [v for v in extra["rows"] if v["view"] == "front"]:
        key = source_id(r)
        if key in unique and any(
            r[k] != unique[key][k] for k in ("optical_frames", "reference", "methods")
        ):
            raise ValueError("Overlapping camera and optical intervals disagree")
        unique[key] = r
    result = []
    with TemporaryDirectory() as temp:
        work = Path(temp)
        sources = recover(cache, extension, phones, work)
        if sources != tail["archives"]:
            raise ValueError("Cached source digests changed")
        for group in sorted({k[0] for k in unique}):
            person = group.split("/")[-1]
            mobile, optical = sources[PHONE][person], sources[OPTICAL][person]
            raw = phone(work / mobile["member"], person, "front", mobile["seconds"])
            signals, _ = optical_data(work, optical, optical["seconds"])
            for (who, a, b), row in unique.items():
                if who != group:
                    continue
                lo, hi = row["optical_frames"]
                ref, mask, _ = capture_reference(signals, lo, hi, 120, rules)
                if (
                    len(mask) != 4 * (b - a + 1)
                    or ref["anatomical"]["agreement"]["verdict"] != row["reference"]
                ):
                    raise ValueError("Independent cycle or reference changed")
                xy, good = pixel_joints(raw[a : b + 1], DIMS[-1], False)
                result.append(
                    {
                        **row,
                        "x": design(np.where(good[:, :, None], xy, np.nan)),
                        "time": clock(a, b),
                        "ref_mask": mask[::4],
                    }
                )
    return result


def recording(row):
    return (
        "front/Squat.csv" if row["person"].startswith("Capital/") else row["recording"]
    )


def training_matches(data):
    by_recording = defaultdict(list)
    for r in data:
        key = r["person"], recording(r)
        by_recording[key].append(r)
    pairs_by_person, availability = defaultdict(list), defaultdict(Counter)
    for (person, _), group in sorted(by_recording.items()):
        pairs, counts = find_matches(group)
        pairs_by_person[person].extend(pairs)
        availability[person].update(counts)
    return pairs_by_person, availability


def run(cache, extension, phones, out):
    rules = load_config(RULES).rules
    data = observations(extension, phones, rules) + additional(cache, rules)
    inputs = {source_id(r): r for r in data}
    old = {source_id(r): r for r in read(PRIOR)["rows"]}
    if len(inputs) != len(data) or inputs.keys() != old.keys():
        raise ValueError("Original held-person panel changed")
    people = sorted({r["person"] for r in data})
    pairs_by_person, availability = training_matches(data)
    inner = defaultdict(list)
    for a, b in combinations(people, 2):
        model = fit_excluding((a, b), data, pairs_by_person, inputs, ("mixed",))[
            "mixed"
        ]
        for r in data:
            person = r["person"]
            if person not in (a, b) or r["reference"] != "pass":
                continue
            value = peak(scores_for(model, r), r["time"])
            if value is not None:
                inner[b if person == a else a].append({"peak": value, "person": person})
    tails = cached_cases(cache, extension, phones, rules)
    if {source_id(r) for r in tails} & inputs.keys():
        raise ValueError("A tail was already in the original panel")
    rows, additional_rows, folds, ranking = [], [], {}, {}
    for person in people:
        fits = fit_excluding(
            (person,), data, pairs_by_person, inputs, ("ordinary", "matched", "mixed")
        )
        cutoff = limits(inner[person])
        folds[person] = {
            "donors": [p for p in people if p != person],
            "matched_donors": [p for p in people if p != person and pairs_by_person[p]],
            "inner_cutoff": cutoff,
        }
        scores = {}
        for r in [v for v in data if v["person"] == person]:
            output, scores[source_id(r)] = grade(r, fits, cutoff, rules)
            if output["ordinary"] != old[source_id(r)]["methods"]["fixed"]:
                raise ValueError(
                    "Ordinary cross-person control differs from the previous study"
                )
            rows.append(
                {
                    "person": person,
                    "source": r["source"],
                    "frames": r["frames"],
                    "reference": r["reference"],
                    "methods": output,
                }
            )
        stats, detail = held_rank(pairs_by_person[person], scores)
        ranking[person] = {"summary": stats, "events": detail}
        for r in [v for v in tails if v["person"] == person]:
            output, _ = grade(r, fits, cutoff, rules)
            if output["ordinary"] != r["methods"]["fixed"]:
                raise ValueError("Cached ordinary control differs")
            additional_rows.append(
                {
                    "person": person,
                    "frames": r["frames"],
                    "optical_frames": r["optical_frames"],
                    "reference": r["reference"],
                    "methods": output,
                }
            )
    tables = {}
    for group, records in [
        ("all", rows),
        ("cached", additional_rows),
        *(
            (s, [r for r in rows if s in (r["person"], r["source"])])
            for s in ["Capital", "REHAB24", *people]
        ),
    ]:
        subset = [{**r, **r["methods"]} for r in records]
        tables[group] = {}
        for name in METHODS:
            table = score(subset, name)
            table["localized_error_decisions"] = sum(
                r["reference"] == "fail"
                and r[name]["decision"] == "fail"
                and r[name]["sustained_same_side"]
                for r in subset
            )
            tables[group][name] = table
        if group in ("all", "cached"):
            print(
                group,
                {
                    k: [
                        v["macro_f1"],
                        v["false_positive"],
                        v["wrong_pass"],
                        v["rejected_known"],
                        v["localized_error_decisions"],
                    ]
                    for k, v in tables[group].items()
                },
                flush=True,
            )
    write_json(
        out,
        {
            "plan_sha256": sha256(PLAN),
            "prior_sha256": sha256(PRIOR),
            "tail_sha256": sha256(TAIL),
            "optical_windows_sha256": sha256(WINDOWS),
            "additional_source_bytes": 0,
            "folds": folds,
            "matching_coverage": availability,
            "held_ranking": ranking,
            "rows": rows,
            "cached_rows": additional_rows,
            "tables": tables,
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("cache", "previous-optical", "previous-phones", "out"):
        parser.add_argument("--" + key, type=Path, required=True)
    a = parser.parse_args()
    if a.out.exists():
        raise FileExistsError(a.out)
    run(a.cache, a.previous_optical, a.previous_phones, a.out)
