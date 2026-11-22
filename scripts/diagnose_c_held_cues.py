"""Bound two-cutoff trunk corrections and locate missing knee evidence in the optical windows."""

import argparse
from pathlib import Path

import numpy as np
from capture_c_floor_contours import TRACKS
from report_c_effectiveness import summarize
from study_c_external_floor_panels import EVIDENCE, LABEL, floor
from study_c_floor_contour_transfer import collect, fit_models
from study_c_frontal_knee_alignment import RULES, marked_sides, signed_runs
from study_c_profile_knee_transfer import temporal_support
from study_c_signed_knee_state import (
    CUTOFFS,
    decide,
    models,
    observations,
    probabilities,
)

FLOOR_RESULTS = EVIDENCE / "floor_contour_transfer.json"
KNEE_RESULTS = EVIDENCE / "signed_knee_states.json"
SUBTYPES = ("sag", "pike")


def run_scores(probs, classes, times):
    """Maximum probability sustained by the winning subtype over any 100 ms interval."""
    valid, coverage, longest = temporal_support(probs, times)
    scores = dict.fromkeys(SUBTYPES)
    if longest is None or coverage < 0.75 or longest > 200:
        return scores
    for subtype in SUBTYPES:
        column = list(classes).index(subtype)
        active = np.flatnonzero(valid & (np.argmax(probs, axis=1) == column))
        split = (np.diff(active) != 1) | (np.diff(times[active]) > 100)
        for block in np.split(active, np.flatnonzero(split) + 1):
            t = times[block]
            for j, first in enumerate(np.searchsorted(t, t - 100, side="right") - 1):
                if first >= 0:
                    minimum = float(probs[block[first : j + 1], column].min())
                    if scores[subtype] is None or minimum > scores[subtype]:
                        scores[subtype] = minimum
    return scores


def cutoff_ceiling(rows, method):
    # Include disabled cues and every distinct observed cutoff; decisions are constant between cutoffs.
    scores = np.array(
        [
            [r[method][k] if r[method][k] is not None else -np.inf for k in SUBTYPES]
            for r in rows
        ]
    )
    truth = np.array([LABEL[r["label"]] for r in rows])
    baseline = np.array([r["held_18"] for r in rows])
    bad, good = truth == "fail", truth == "pass"
    if not bad.any() or not good.any():
        raise ValueError("Both known reference classes are needed to bound Macro-F1")
    cuts = [
        np.r_[np.inf, np.unique(col[np.isfinite(col) & (bad | good)])[::-1]]
        for col in scores.T
    ]
    best, result = None, None
    pike = scores[:, 1] >= cuts[1][:, None]
    for sag in cuts[0]:
        cue = (scores[:, 0] >= sag) | pike
        fail = cue | (baseline == "fail")
        passed = ~cue & (baseline == "pass")
        tp, fp = (fail & bad).sum(axis=1), (fail & good).sum(axis=1)
        tn, miss = (passed & good).sum(axis=1), (passed & bad).sum(axis=1)
        f1 = tp / (bad.sum() + tp + fp) + tn / (good.sum() + tn + miss)
        for j, v in enumerate(f1):
            # Resolve a tied best score by fewer false cues, then by the more conservative cutoffs.
            rank = float(v), -int(fp[j]), sag, cuts[1][j]
            if best is None or rank > best:
                best = rank
                result = (
                    sag,
                    cuts[1][j],
                    np.where(fail[j], "fail", np.where(passed[j], "pass", "unknown")),
                )
    sag, pike_cutoff, predictions = result
    summary = summarize(
        [
            (t, str(p), r["duration_seconds"], r["person"])
            for t, p, r in zip(truth, predictions, rows, strict=True)
        ]
    )
    if not np.isclose(summary["macro_f1"], best[0], atol=1e-14, rtol=0):
        raise ValueError("Ceiling disagrees with the public metric")
    return {
        "sag": None if not np.isfinite(sag) else float(sag),
        "pike": None if not np.isfinite(pike_cutoff) else float(pike_cutoff),
        "distinct_pairs": int(len(cuts[0]) * len(cuts[1])),
        "reference_selected": summary,
    }


def floor_limits():
    archived = {
        (r["person"], r["clip"], *r["frames"]): r
        for r in floor.read(FLOOR_RESULTS)["rows"]
    }
    rows, _ = collect(TRACKS)
    evidence = []
    for person in sorted({r["person"] for r in rows}):
        models_, _ = fit_models(
            [r for r in rows if r["person"] != person and r["panel"] != "uncounted"]
        )
        for r in (r for r in rows if r["person"] == person):
            old = archived.pop((person, r["clip"], *r["frames"]))
            sample = {
                k: r[k]
                for k in (
                    "person",
                    "clip",
                    "frames",
                    "label",
                    "held_18",
                    "duration_seconds",
                )
            }
            for method, (scale, clf) in models_.items():
                x = r["teacher"] if method == "teacher" else r["pose"]
                use = np.isfinite(x).all(axis=1)
                probs = np.full((len(x), 3), np.nan)
                if use.any():
                    probs[use] = clf.predict_proba(scale.transform(x[use]))
                sample[method] = run_scores(probs, clf.classes_, r["times"])
                for cutoff in CUTOFFS:
                    has_cue = any(
                        v is not None and v >= cutoff for v in sample[method].values()
                    )
                    previous = old["predictions"][f"{method}/{cutoff:.2f}"]["direct"]
                    if has_cue != (previous == "fail"):
                        raise ValueError(
                            "Sustained confidence failed to reproduce the frozen decision"
                        )
            evidence.append(sample)
    if archived:
        raise ValueError("Trunk evaluation omitted previously paired episodes")
    return {
        "rows": evidence,
        "ceilings": {
            k: cutoff_ceiling(evidence, k) for k in ("pose", "teacher", "student")
        },
    }


def optical_support(probs, times, signed, rules):
    """Describe the registered classifier at every originally marked optical camera frame."""
    valid, coverage, longest = temporal_support(probs, times)
    marked = signed != 0
    use = valid & marked
    cols = np.where(signed == 1, 2, 0)
    observed_winner = probs.argmax(axis=1)
    tie = (probs == probs.max(axis=1, keepdims=True)).sum(axis=1) > 1
    correct_top = use & ~tie & (observed_winner == cols)
    own = probs[np.arange(len(times)), cols]

    def supported(mask):
        encoded = np.where(mask, signed * rules.squat_symmetry_fail_min_deg, np.nan)
        return bool(signed_runs(encoded, times, rules))

    return {
        "marked": int(marked.sum()),
        "observable": int(use.sum()),
        "normal_wins": int((use & ~tie & (observed_winner == 1)).sum()),
        "opposite_wins": int((use & ~tie & (observed_winner == 2 - cols)).sum()),
        "same_wins": int(correct_top.sum()),
        "tied": int((use & tie).sum()),
        "correct_at_060": int((use & (own >= 0.60)).sum()),
        "correct_at_080": int((use & (own >= 0.80)).sum()),
        "observed_for_100ms": supported(use),
        "correct_top_for_100ms": supported(correct_top),
        "whole_rep_eligible": bool(
            longest is not None and coverage >= 0.75 and longest <= 100
        ),
    }


def knee_limits(extension, phones):
    rules = floor.load_config(RULES).rules
    trials = observations(extension, phones, rules)
    old = {(r["person"], *r["frames"]): r for r in floor.read(KNEE_RESULTS)["rows"]}
    rows = []
    for person in sorted({r["person"] for r in trials}):
        trained, _ = models([r for r in trials if r["person"] != person])
        for r in (r for r in trials if r["person"] == person):
            prev = old.pop((person, *r["frames"]))["methods"]["person/fourier/0.60"]
            probs = probabilities(trained["fourier"], r["x"])
            pred = decide(probs, r["time"], 0.60, rules)
            if any(prev[k] != v for k, v in pred.items()):
                raise ValueError("Knee study predictions changed")
            diag = optical_support(probs, r["time"], r["ref_mask"], rules)
            emitted = marked_sides(pred["windows_ms"], r["time"])
            if (
                int(((emitted == r["ref_mask"]) & (emitted != 0)).sum())
                != prev["same_side_frames"]
            ):
                raise ValueError("Active reference intervals changed")
            rows.append(
                {k: r[k] for k in ("person", "source", "frames", "reference")}
                | {"support": diag}
            )
    if old:
        raise ValueError("Incomplete frontal evaluation")
    sources = {}
    for src in sorted({r["source"] for r in rows}):
        errors = [
            r["support"]
            for r in rows
            if r["source"] == src and r["reference"] == "fail"
        ]
        sources[src] = {
            "errors": len(errors),
            **{k: sum(v[k] for v in errors) for k in errors[0]},
        }
    return {"rows": rows, "source_reference_errors": sources}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capital-extension", type=Path, required=True)
    parser.add_argument("--phones", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        raise FileExistsError(args.out)
    trunk = floor_limits()
    knee = knee_limits(args.capital_extension, args.phones)
    floor.write_json(
        args.out,
        {
            "scope": "Retrospective diagnostics on the fixed held-person scores. The per-subtype oracle chooses two cutoffs using the known labels; it is not a tested policy. Optical support is diagnostic only.",
            "trunk_results_sha256": floor.sha256(FLOOR_RESULTS),
            "knee_results_sha256": floor.sha256(KNEE_RESULTS),
            "floor": trunk,
            "knees": knee,
        },
    )
    print(
        {k: v["reference_selected"]["macro_f1"] for k, v in trunk["ceilings"].items()}
    )
    print(knee["source_reference_errors"])
