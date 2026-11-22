"""Test phase-matched, unlabelled personal history and the achievable global score cutoffs."""

import argparse
from collections import defaultdict
from pathlib import Path

import numpy as np
from fetch_c_external_motion import EVIDENCE
from study_c_expanded_camera_knees import additional
from study_c_frontal_knee_alignment import RULES, signed_runs
from study_c_knee_cycle_limits import peak, predict
from study_c_knee_matched_controls import (
    cached_cases,
    fit_excluding,
    recording,
    scores_for,
    source_id,
    training_matches,
)
from study_c_knee_previous_repetitions import phase_clock
from study_c_paired_leg_training import score
from study_c_side_pushups import ROOT, load_config, read, sha256, write_json
from study_c_signed_knee_state import decide, observations
from study_c_temporal_optical_knees import signed_comparison

PLAN = ROOT / "configs/c_knee_prior_score_limits.json"
PREVIOUS = EVIDENCE / "knee_matched_controls.json"
BASE = ("ordinary", "matched", "mixed")
PERSONAL = ("matched", "mixed")
NO_RAW_ALARM = -2.0  # Below any feasible difference of two probabilities.


def earlier_cycles(r, sequences):
    a = r["frames"][0]
    previous = sorted(
        (v for v in sequences if 0 < a - v["frames"][1] <= 1800),
        key=lambda v: v["frames"][1],
        reverse=True,
    )
    use = []
    for v in previous:
        if v["person"] != r["person"] or v["camera"] != r["camera"]:
            raise ValueError("Invalid personal reference")
        if not use or v["frames"][1] < use[-1]["frames"][0]:
            use.append(v)
            if len(use) == 5:
                break
    return use


def history_contrast(r, earlier, name):
    prob = r["scores"][name]
    delta = np.full_like(prob, np.nan)
    support = np.zeros(len(prob), int)
    if r["phase"] is None or len(earlier) < 2:
        return delta, support
    for i in np.flatnonzero(
        np.isfinite(r["x"]).all(axis=1) & np.isfinite(prob).all(axis=1)
    ):
        phase, height = r["phase"][i], r["x"][i, 49]
        values = []
        for v in earlier:
            if v["phase"] is None:
                continue
            dphase = abs(v["phase"] - phase)
            dh = abs(v["x"][:, 49] - height)
            cand = np.flatnonzero(
                ((v["phase"] <= 1) == (phase <= 1))
                & (dphase <= 0.12)
                & (dh <= 0.10)
                & np.isfinite(v["x"]).all(axis=1)
                & np.isfinite(v["scores"][name]).all(axis=1)
            )
            if len(cand):
                distance = (dphase[cand] / 0.12) ** 2 + (dh[cand] / 0.10) ** 2
                values.append(v["scores"][name][cand[np.argmin(distance)]])
        support[i] = len(values)
        if len(values) >= 2:
            delta[i] = np.where(
                prob[i] >= 0.60, prob[i] - np.median(values, axis=0), NO_RAW_ALARM
            )
            delta[i, 1] = 0
    return delta, support


def confirm(v, delta, t, rules):
    if v["decision"] != "fail":
        return {k: v[k] for k in ("decision", "windows_ms")}
    token = np.where(delta[:, 2] >= 0.10, 1, np.where(delta[:, 0] >= 0.10, -1, 0))
    windows = signed_runs(
        np.where(token, token * rules.squat_symmetry_fail_min_deg, np.nan), t, rules
    )
    return {"decision": "fail" if windows else "unknown", "windows_ms": windows}


def tables(rows):
    matched = {}
    for name in (*BASE, "mixed_calibrated", "matched_history", "mixed_history"):
        ds = [{**r, **r["methods"]} for r in rows]
        report = score(ds, name)
        report["localized_error_decisions"] = sum(
            r["reference"] == "fail"
            and r[name]["decision"] == "fail"
            and r[name]["sustained_same_side"]
            for r in ds
        )
        matched[name] = report
    return matched


def best_limits(rows, name):
    """Enumerate all distinct pass/fail confusion counts of two ordered scalar cutoffs."""
    truth = np.asarray([r["reference"] for r in rows])
    maximum = np.array([r["peaks"][name]["value"] for r in rows], dtype=float)
    complete = np.array([r["peaks"][name]["complete"] for r in rows])
    floor = 0.0 if name.endswith("_history") else 0.5
    finite = maximum[np.isfinite(maximum)]
    endpoints = np.unique(
        np.r_[
            floor,
            finite,
            np.nextafter(min(floor, min(finite, default=floor)), -np.inf),
            np.nextafter(max(floor, max(finite, default=floor)), np.inf),
        ]
    )
    error, normal = truth == "fail", truth == "pass"
    npos, nneg = int(error.sum()), int(normal.sum())
    votes = []
    for low in endpoints:
        passed = complete & (maximum <= low)
        tn, wrong = int((passed & normal).sum()), int((passed & error).sum())
        votes.append((float(low), tn, wrong, 2 * tn / (nneg + tn + wrong)))
    best = None
    tested = 0
    for high in endpoints[endpoints >= floor]:
        alarm = maximum > high
        tp, fp = int((alarm & error).sum()), int((alarm & normal).sum())
        positive_f1 = 2 * tp / (npos + tp + fp)
        for low, tn, wrong, negative_f1 in votes:
            if low > high:
                break
            tested += 1
            value = (positive_f1 + negative_f1) / 2
            rejected = npos + nneg - tp - fp - tn - wrong
            key = (value, -fp, -rejected)
            if best is None or key > best[0]:
                best = (key, low, float(high))
    return {
        "low": best[1],
        "high": best[2],
        "macro_f1": best[0][0],
        "examined_pairs": tested,
    }


def run(cache, extension, phones, out):
    rules = load_config(RULES).rules
    saved = read(PREVIOUS)
    source = observations(extension, phones, rules) + additional(cache, rules)
    extra = cached_cases(cache, extension, phones, rules)
    original = {source_id(r): r for r in source}
    frozen = {source_id(r): r for r in saved["rows"] + saved["cached_rows"]}
    if len(frozen) != len(source) + len(extra):
        raise ValueError("Repeated source interval")
    by_recording = defaultdict(list)
    for r in source + extra:
        person = r["person"]
        r["camera"] = recording(r)
        r["phase"] = phase_clock(r["time"], r["x"][:, 49])
        by_recording[person, r["camera"]].append(r)
    pairs, _ = training_matches(source)
    for person in sorted({r["person"] for r in source}):
        models = fit_excluding((person,), source, pairs, original, BASE)
        for r in (v for v in source + extra if v["person"] == person):
            r["scores"] = {k: scores_for(m, r) for k, m in models.items()}
            old = frozen[source_id(r)]["methods"]
            for name, prob in r["scores"].items():
                checked = decide(prob, r["time"], 0.60, rules)
                if any(checked[k] != old[name][k] for k in checked):
                    raise ValueError("Refitted scores do not reproduce the original signed alerts")
            mixed = r["scores"]["mixed"]
            cutoff = saved["folds"][person]["inner_cutoff"]
            evaluated = predict(mixed, r["time"], peak(mixed, r["time"]), cutoff, rules)
            if any(evaluated[k] != old["mixed_calibrated"][k] for k in evaluated):
                raise ValueError("Refitted fold does not reproduce its original calibrated alerts")
    rows, late = [], []
    tracks = {}
    for r in source + extra:
        k = source_id(r)
        old = frozen[k]
        hist = earlier_cycles(r, by_recording[k[0], r["camera"]])
        # The main 171 cannot receive information from a newly recovered later motion.
        if k in original and any(source_id(v) not in original for v in hist):
            raise ValueError("Cached tail entered earlier frame history")
        measures = {**r["scores"]}
        results = {**old["methods"]}
        coverage = {}
        for name in PERSONAL:
            delta, matched = history_contrast(r, hist, name)
            measures[name + "_history"] = delta
            coverage[name] = int((matched >= 2).sum())
            verdict = confirm(results[name], delta, r["time"], rules)
            verdict.update(signed_comparison(verdict, r["ref_mask"], r["time"], rules))
            results[name + "_history"] = verdict
        peaks = {
            name: {"value": peak(v, r["time"]), "complete": bool(np.isfinite(v).all())}
            for name, v in measures.items()
        }
        tracks[k] = r, measures
        row = {
            "person": k[0],
            "frames": r["frames"],
            "reference": r["reference"],
            "earlier": [v["frames"] for v in hist],
            "frames_with_two_matches": coverage,
            "peaks": peaks,
            "methods": results,
        }
        (rows if k in original else late).append(row)
    oracle = {}
    for name in (*BASE, "matched_history", "mixed_history"):
        params = best_limits(rows, name)
        sets = {}
        for label, selected in (("development", rows), ("cached_transfer", late)):
            group = []
            for record in selected:
                r, measures = tracks[source_id(record)]
                value = record["peaks"][name]["value"]
                verdict = predict(measures[name], r["time"], value, params, rules)
                verdict.update(
                    signed_comparison(verdict, r["ref_mask"], r["time"], rules)
                )
                group.append({**record, "oracle": verdict})
            tab = score(group, "oracle")
            tab["localized_error_decisions"] = sum(
                r["reference"] == "fail"
                and r["oracle"]["decision"] == "fail"
                and r["oracle"]["sustained_same_side"]
                for r in group
            )
            sets[label] = tab
        if abs(sets["development"]["macro_f1"] - params["macro_f1"]) > 1e-12:
            raise ValueError(
                "Score search failed to reproduce the actual sided time windows"
            )
        oracle[name] = {"cutoffs": params, **sets}
    panels = {"all": tables(rows), "cached": tables(late)}
    write_json(
        out,
        {
            "plan_sha256": sha256(PLAN),
            "paired_study_sha256": sha256(PREVIOUS),
            "source_bytes_added": 0,
            "rows": rows,
            "cached_rows": late,
            "tables": panels,
            "retrospective_cutoff_limits": oracle,
        },
    )
    for label, table in panels.items():
        print(
            label,
            {
                k: [
                    v["macro_f1"],
                    v["false_positive"],
                    v["rejected_known"],
                    v["localized_error_decisions"],
                ]
                for k, v in table.items()
            },
        )
    print(
        "retrospective maxima",
        {
            k: [v["cutoffs"]["macro_f1"], v["development"]["localized_error_decisions"]]
            for k, v in oracle.items()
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
