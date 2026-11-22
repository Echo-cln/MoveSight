"""Localize frontal-camera knee cues in time and test bilateral progress through the squat."""

import argparse
from collections import Counter
from itertools import groupby
from pathlib import Path

import numpy as np
from study_c_continuous_leg_optics import smooth_supported
from study_c_expanded_camera_knees import additional
from study_c_frontal_knee_alignment import RULES
from study_c_knee_previous_repetitions import phase_clock
from study_c_paired_leg_training import score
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

PLAN = ROOT / "configs/c_knee_phase_progress.json"
PRIOR = ROOT / "docs/C/evidence/effectiveness/knee_cycle_limits.json"


def reflect_progress(x):
    if x.ndim != 2 or x.shape[1] != 65:
        raise ValueError("Invalid leg progress dimensions")
    return np.column_stack((reflect(x[:, :50]), -x[:, 50:]))


def derivative(x, t):
    out = np.full_like(x, np.nan)
    for i, stamp in enumerate(t):
        lo = np.searchsorted(t, stamp - 50, side="right") - 1
        hi = np.searchsorted(t, stamp + 50)
        if (
            lo < 0
            or hi >= len(t)
            or t[hi] - t[lo] > 180
            or np.any(np.diff(t[lo : hi + 1]) > 100)
        ):
            continue
        part = x[lo : hi + 1]
        if np.isfinite(part).all():
            out[i] = (part[-1] - part[0]) * 1000 / (t[hi] - t[lo])
    return out


def progress(t, x):
    phase = phase_clock(t, x[:, 49])
    out = np.full((len(x), 15), np.nan)
    if phase is None:
        return np.column_stack((x, out)), phase
    mean = x[:, 40:50][:, [9, 1, 3]]
    half = x[:, :10][:, [9, 1, 3]] / 2
    legs = np.stack((mean + half, mean - half), axis=1)
    bottom = int(np.argmin(abs(phase - 1)))
    frac = (t - t[0]) / (t[-1] - t[0])
    masks = (frac <= 0.15, frac >= 0.85, abs(t - t[bottom]) <= 100)
    anchors = []
    for mask in masks:
        valid = mask & np.isfinite(legs).all(axis=(1, 2))
        if not valid.any():
            return np.column_stack((x, out)), phase
        anchors.append(np.median(legs[valid], axis=0))
    standing = (anchors[0] + anchors[1]) / 2
    distance = standing - anchors[2]
    if np.any(distance < 0.04):
        return np.column_stack((x, out)), phase
    normalized = np.clip((standing - legs) / distance, -0.5, 1.5)
    smoothed = smooth_supported(normalized.reshape(len(x), -1)).reshape(legs.shape)
    left, right = smoothed[:, 0], smoothed[:, 1]
    diff = left - right
    raw_change = (standing - legs)[:, 0] - (standing - legs)[:, 1]
    direction = np.sign(1 - phase)[:, None]
    out = np.column_stack(
        (
            diff,
            diff * (left + right) / 2,
            derivative(diff, t),
            diff * direction,
            raw_change,
        )
    )
    return np.column_stack((x, out)), phase


def ref_windows(mask, t):
    windows = []
    for s, g in groupby(range(len(mask)), key=lambda i: int(mask[i])):
        indices = list(g)
        if not s:
            continue
        # The 120-Hz reference can be sustained even if only three camera samples coincide.
        blocks = np.split(indices, np.flatnonzero(np.diff(t[indices]) > 100) + 1)
        for v in blocks:
            windows.append(
                {
                    "ms": [int(t[v[0]]), int(t[v[-1]])],
                    "side": "right" if s == 1 else "left",
                }
            )
    return windows


def signed_gap(pred, ref):
    a, b = pred
    c, d = ref
    if b < c:
        return b - c
    if a > d:
        return a - d
    return 0


def diagnose(windows, ref, phase, t):
    def center_stage(window):
        if phase is None:
            return None
        stamp = sum(window) / 2
        return float(np.interp(stamp, t, phase))

    def closest(interval, candidates):
        if not candidates:
            return None
        other = min(
            candidates,
            key=lambda item: (abs(signed_gap(interval, item["ms"])), item["ms"][0]),
        )
        return {
            **other,
            "signed_gap_ms": signed_gap(interval, other["ms"]),
            "phase": center_stage(other["ms"]),
        }

    result = []
    for w in windows:
        interval = [w["ms"][0], w["ms"][-1]]
        result.append(
            {
                "prediction_ms": interval,
                "side": w["more_flexed"],
                "phase": center_stage(interval),
                "nearest_any": closest(interval, ref),
                "nearest_same": closest(
                    interval, [v for v in ref if v["side"] == w["more_flexed"]]
                ),
            }
        )
    return result


def run(cache, optics, phones, out):
    rules = load_config(RULES).rules
    data = observations(optics, phones, rules) + additional(cache, rules)
    prior = {(r["person"], *r["frames"]): r for r in read(PRIOR)["rows"]}
    if len(prior) != len(data):
        raise ValueError("Different reference cohort")
    for r in data:
        r["context"], r["phase"] = progress(r["time"], r["x"])
    records, folds = [], {}
    for person in sorted({r["person"] for r in data}):
        training = [r for r in data if r["person"] != person]
        models, folds[person] = {}, {}
        for field, mirror in (("x", reflect), ("context", reflect_progress)):
            donors = [{**r, "x": r[field]} for r in training]
            has_event = any(
                np.any(np.isfinite(r["x"]).all(axis=1) & (np.abs(r["y"]) == 1))
                for r in donors
            )
            if not has_event:
                continue
            x, y, w, folds[person][field] = balanced_samples(donors, mirror)
            models[field] = fit_classifiers(x, y, w, ("linear",))["linear"]
        for r in (r for r in data if r["person"] == person):
            t, mask = r["time"], r["ref_mask"]
            old = prior.pop((person, *r["frames"]))
            if r["reference"] != old["reference"]:
                raise ValueError("Changed independent label")
            base = probabilities(models["x"], r["x"])
            augmented = base.copy()
            supported = np.zeros(len(t), bool)
            if "context" in models:
                local = probabilities(models["context"], r["context"], reflect_progress)
                supported = np.isfinite(local).all(axis=1)
                augmented[supported] = local[supported]
            methods = {
                "control": decide(base, t, 0.60, rules),
                "progress": decide(augmented, t, 0.60, rules),
            }
            ref = ref_windows(mask, t)
            for m in methods.values():
                m.update(signed_comparison(m, mask, t, rules))
            if methods["control"] != old["methods"]["fixed"]:
                raise ValueError("Baseline disagrees with locked 171-repetition study")
            methods["prior_cycle_limit"] = old["methods"]["pooled"]
            records.append(
                {
                    **{k: r[k] for k in ("person", "source", "frames", "reference")},
                    "progress_frames": int(supported.sum()),
                    "total_frames": len(t),
                    "optical_windows": ref,
                    "methods": methods,
                    "timing": {
                        k: diagnose(m["windows_ms"], ref, r["phase"], t)
                        for k, m in methods.items()
                    },
                }
            )
    if prior:
        raise ValueError("Missing registered repetitions")
    tables, reports = {}, {}
    for g in [
        "all",
        *sorted({r["source"] for r in records}),
        *sorted({r["person"] for r in records}),
    ]:
        select = [
            {**r, **r["methods"]}
            for r in records
            if g == "all" or g in (r["person"], r["source"])
        ]
        tables[g], reports[g] = {}, {}
        for method in ("control", "progress", "prior_cycle_limit"):
            tab = score(select, method)
            tab["confirmed_sustained_errors"] = sum(
                r["reference"] == "fail"
                and r[method]["decision"] == "fail"
                and r[method]["sustained_same_side"]
                for r in select
            )
            tables[g][method] = tab
            best = []
            for r in select:
                if r["reference"] != "fail" or r[method]["decision"] != "fail":
                    continue
                matches = [
                    v for v in r["timing"][method] if v["nearest_any"] is not None
                ]
                if matches:
                    best.append(
                        min(
                            matches,
                            key=lambda v: abs(v["nearest_any"]["signed_gap_ms"]),
                        )
                    )
            gaps = [v["nearest_any"]["signed_gap_ms"] for v in best]
            reports[g][method] = {
                "flagged_errors_with_references": len(best),
                "relative_to_nearest_optical_interval": dict(
                    Counter(
                        "before" if v < 0 else "after" if v > 0 else "overlap"
                        for v in gaps
                    )
                ),
                "signed_gap_ms_by_repetition": gaps,
                "median_absolute_gap_ms": float(np.median(np.abs(gaps)))
                if gaps
                else None,
            }
        if g in ("all", "Capital", "REHAB24"):
            print(
                g,
                [
                    (
                        k,
                        t["macro_f1"],
                        t["false_positive"],
                        t["wrong_pass"],
                        t["rejected_known"],
                        t["confirmed_sustained_errors"],
                    )
                    for k, t in tables[g].items()
                ],
                reports[g]["prior_cycle_limit"],
                flush=True,
            )
    write_json(
        out,
        {
            "plan_sha256": sha256(PLAN),
            "prior_sha256": sha256(PRIOR),
            "folds": folds,
            "rows": records,
            "tables": tables,
            "timing": reports,
        },
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for option in ("cache", "previous-optical", "previous-phones", "out"):
        p.add_argument("--" + option, type=Path, required=True)
    a = p.parse_args()
    if a.out.exists():
        raise FileExistsError(a.out)
    run(a.cache, a.previous_optical, a.previous_phones, a.out)
