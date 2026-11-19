"""Evaluate whole-cycle posture and calibrate directional proposals outside each test person."""

import argparse
from collections import Counter
from functools import lru_cache
from pathlib import Path

import numpy as np
from prepare_c_floor_unused_windows import EVIDENCE, floor
from report_c_effectiveness import summarize
from study_c_floor_evidence_frame_transfer import rows
from study_c_trunk_frame_transfer import fit_parameters

PLAN = floor.ROOT / "configs/c_floor_cycle_direction.json"
SOURCE = EVIDENCE / "floor_evidence_frame_transfer.json"
CUTOFFS = (0.5, 0.6, 0.7, 0.8, 0.9, None)
TRUTH = {"straight": "pass", "sag": "fail", "pike": "fail", "unknown": "unknown"}


def cycle(times, windows):
    if windows is None:
        return None
    centers, values = windows
    clock = times[centers]
    quarter = (times[-1] - times[0]) / 4
    early = values[clock <= times[0] + quarter]
    late = values[clock >= times[-1] - quarter]
    if not len(early) or not len(late):
        return None
    first = 0
    intervals, postures = [], []
    for end in range(len(clock)):
        if end and (
            centers[end] != centers[end - 1] + 1 or clock[end] - clock[end - 1] > 100
        ):
            first = end
        while first < end and clock[end] - clock[first + 1] >= 100:
            first += 1
        if clock[end] - clock[first] >= 100:
            intervals.append([int(clock[first]), int(clock[end])])
            postures.append(np.median(values[first : end + 1], axis=0))
    if not postures:
        return None
    observed = np.stack(postures)
    indices = {
        "sag": int(np.argmax(observed[:, 0])),
        "pike": int(np.argmin(observed[:, 0])),
    }
    features, extremes = [], {}
    for label, index in indices.items():
        posture = observed[index]
        features.extend(posture[[0, 1, 2, 6]].tolist())
        extremes[label] = {"offset": float(posture[0]), "interval_ms": intervals[index]}
    features.extend(
        float(np.median(section[:, 0])) for section in (values, early, late)
    )
    features.append(float(np.ptp(values[:, 2])))
    return {"features": features, "extremes": extremes}


def proposal(model_output, trajectory, cutoff):
    if model_output is None or cutoff is None:
        return None
    label, probability = model_output
    if label not in ("sag", "pike") or probability < cutoff:
        return None
    distance = trajectory["extremes"][label]["offset"]
    correct_sign = distance > 0 if label == "sag" else distance < 0
    return label if correct_sign else None


def control_cutoff(controls):
    if not controls:
        raise ValueError("Missing training-side straight reference")
    for cutoff in CUTOFFS:
        false_cues = sum(proposal(v, traj, cutoff) is not None for v, traj in controls)
        if false_cues * 20 <= len(controls):
            return cutoff, false_cues
    raise AssertionError("Disabling proposals must produce zero false corrections")


def tables(data):
    output = {}
    for method in ("prior", "direct", "fixed", "nested"):
        output[method] = summarize(
            [
                (TRUTH[r["label"]], r[method], r["duration_seconds"], r["person"])
                for r in data
            ]
        )
    for method in ("fixed", "nested"):
        output[method]["subtype"] = {
            label: dict(Counter(r[method] for r in data if r["label"] == label))
            for label in TRUTH
        }
        proposed = [r for r in data if r[method + "_proposal"] is not None]
        errors = [r for r in proposed if TRUTH[r["label"]] == "fail"]
        same = [r for r in errors if r[method + "_proposal"] == r["label"]]
        output[method]["directional_proposals"] = {
            "on_reference_errors": len(errors),
            "correct_subtype": len(same),
            "correct_subtype_and_visual_frame_within_interval": sum(
                r["distance_to_visual_ms"] == 0 for r in same
            ),
            "correct_subtype_and_visual_frame_within_100ms": sum(
                r["distance_to_visual_ms"] <= 100 for r in same
            ),
            "new_on_straight": sum(
                r["label"] == "straight" and r["prior"] != "fail" for r in proposed
            ),
        }
    return output


def overlap_on_missed_cycles(data, subtype):
    """Post-hoc scalar diagnostic for the remaining panel; this never selects a model cutoff."""
    sign = 1 if subtype == "sag" else -1
    missed = [
        r
        for r in data
        if r["panel"] == "remaining" and r["label"] == subtype and r["prior"] == "pass"
    ]
    measured = [r for r in missed if r["extremes"] is not None]
    if not measured:
        return {"missed": len(missed), "measured": 0}

    def displacement(r):
        return sign * r["extremes"][subtype]["offset"]

    threshold = min(displacement(r) for r in measured)
    people = {r["person"] for r in measured}
    controls = [
        r for r in data if r["label"] == "straight" and r["extremes"] is not None
    ]
    groups = {
        "all": controls,
        "remaining": [r for r in controls if r["panel"] == "remaining"],
        "other_people": [r for r in controls if r["person"] not in people],
    }
    return {
        "missed": len(missed),
        "measured": len(measured),
        "people": sorted(people),
        "minimum_to_cover_all": threshold,
        "maximum": max(displacement(r) for r in measured),
        "control_overlap": {
            name: {
                "observed": len(group),
                "at_or_above": sum(displacement(r) >= threshold for r in group),
            }
            for name, group in groups.items()
        },
    }


def run(out):
    if out.exists():
        raise FileExistsError(out)
    data = rows()
    trajectories = [cycle(r["times"], r["windows"]) for r in data]
    people = sorted({r["person"] for r in data})
    members = {p: [i for i, r in enumerate(data) if r["person"] == p] for p in people}
    training = [
        {"person": r["person"], "label": r["label"], "features": [t["features"]]}
        for r, t in zip(data, trajectories, strict=True)
        if t and r["label"] != "unknown"
    ]

    @lru_cache(None)
    def predict(excluded):
        donors = [r for r in training if r["person"] not in excluded]
        scale, model, used = fit_parameters(donors)
        if set(used).intersection(excluded) or set(model.classes_) != {
            "sag",
            "pike",
            "straight",
        }:
            raise ValueError("Missing class or incomplete person exclusion")
        query = [i for p in excluded for i in members[p] if trajectories[i] is not None]
        predictions = {}
        if query:
            x = [trajectories[i]["features"] for i in query]
            for i, probabilities in zip(
                query, model.predict_proba(scale.transform(x)), strict=True
            ):
                best = int(np.argmax(probabilities))
                predictions[i] = str(model.classes_[best]), float(probabilities[best])
        return predictions, used

    folds, records = {}, []
    for person in people:
        controls = []
        for validation in people:
            if person == validation:
                continue
            idx = [i for i in members[validation] if data[i]["label"] == "straight"]
            if idx:
                inner, _ = predict(tuple(sorted((person, validation))))
                controls.extend((inner.get(i), trajectories[i]) for i in idx)
        cutoff, false_train = control_cutoff(controls)
        held, trained = predict((person,))
        folds[person] = {
            "training_people": trained,
            "cutoff": cutoff,
            "inner_straight": len(controls),
            "inner_observed_straight": sum(v is not None for v, _ in controls),
            "inner_false_proposals": false_train,
        }
        for i in members[person]:
            r, t, v = data[i], trajectories[i], held.get(i)
            rec = {
                k: r[k]
                for k in (
                    "panel",
                    "person",
                    "clip",
                    "frames",
                    "label",
                    "prior",
                    "duration_seconds",
                )
            }
            fixed, nested = proposal(v, t, 0.60), proposal(v, t, cutoff)
            direct = "pass" if v and v[0] == "straight" and v[1] >= 0.60 else "unknown"
            rec.update(
                {
                    "extremes": t["extremes"] if t else None,
                    "winning_class_probability": v,
                    "direct": "fail" if fixed else direct,
                    "fixed_proposal": fixed,
                    "nested_proposal": nested,
                    "fixed": "fail" if fixed else r["prior"],
                    "nested": "fail" if nested else r["prior"],
                    "distance_to_visual_ms": None,
                }
            )
            if (fixed or nested) and r["label"] in ("sag", "pike"):
                a, b = t["extremes"][v[0]]["interval_ms"]
                rec["distance_to_visual_ms"] = int(
                    min(max(a - m, 0, m - b) for m in r["support_ms"])
                )
            records.append(rec)
    panels = {
        name: tables([r for r in records if r["panel"] == name])
        for name in ("original", "unused", "tail", "remaining")
    }
    prior = floor.read(SOURCE)["tables"]
    for name, result in panels.items():
        if result["prior"] != prior[name]["prior"]:
            raise ValueError("Reference or duration differs from the published panel")
        print(
            name,
            [
                (key, round(m["macro_f1"], 3), m["false_positive"], m["rejected_known"])
                for key, m in result.items()
            ],
        )
    floor.write_json(
        out,
        {
            "sha256": {p.name: floor.sha256(p) for p in (PLAN, SOURCE)},
            "folds": folds,
            "panels": panels,
            "posthoc_displacement_overlap": {
                k: overlap_on_missed_cycles(records, k) for k in ("sag", "pike")
            },
            "by_person": {
                p: tables([r for r in records if r["person"] == p])["nested"]
                for p in people
            },
            "rows": records,
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    run(parser.parse_args().out)
