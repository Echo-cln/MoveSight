"""Can a front view locate asymmetry relative to the same person's preceding squat cycles?"""

import argparse
from collections import defaultdict
from pathlib import Path

import numpy as np
from study_c_continuous_leg_optics import smooth_supported
from study_c_expanded_camera_knees import additional
from study_c_frontal_knee_alignment import RULES
from study_c_paired_leg_training import score
from study_c_side_pushups import ROOT, load_config, sha256, write_json
from study_c_signed_knee_state import (
    balanced_samples,
    decide,
    fit_classifiers,
    observations,
    probabilities,
    reflect,
)
from study_c_temporal_optical_knees import signed_comparison

PLAN = ROOT / "configs/c_knee_previous_repetitions.json"


def phase_clock(time, height):
    """The bottom is measured from bilateral image height alone, at native frame times."""
    t = np.asarray(time)
    if len(t) != len(height) or not len(t) or np.any(np.diff(t) <= 0):
        raise ValueError("Missing or non-increasing knee clock")
    h = smooth_supported(np.asarray(height)[:, None])[:, 0]
    available = np.flatnonzero(np.isfinite(h))
    if len(available) < max(3, 0.6 * len(t)) or t[-1] == t[0]:
        return None
    fraction = (t - t[0]) / (t[-1] - t[0])
    middle = available[(fraction[available] >= 0.15) & (fraction[available] <= 0.85)]
    tails = [
        available[fraction[available] <= 0.15],
        available[fraction[available] >= 0.85],
    ]
    if not len(middle) or any(not len(a) for a in tails):
        return None
    turn = middle[np.argmin(h[middle])]
    if min(np.median(h[s]) for s in tails) - h[turn] < 0.04:
        return None
    return np.where(
        t <= t[turn],
        (t - t[0]) / (t[turn] - t[0]),
        1 + (t - t[turn]) / (t[-1] - t[turn]),
    )


def at_phases(history, query):
    """Interpolate a camera trajectory only between supported observations on the same phase."""
    values = history["x"][:, :10]
    valid = np.isfinite(values).all(axis=1)
    index = np.flatnonzero(valid)
    out = np.full((len(query), values.shape[1]), np.nan)
    if not len(index) or history["phase"] is None:
        return out
    phase, times = history["phase"][index], history["time"][index]
    for i, q in enumerate(query):
        j = int(np.searchsorted(phase, q))
        if j < len(index) and abs(phase[j] - q) < 1e-9:
            out[i] = values[index[j]]
        elif 0 < j < len(index) and times[j] - times[j - 1] <= 100:
            if phase[j - 1] < 1 < phase[j]:
                continue
            fraction = (q - phase[j - 1]) / (phase[j] - phase[j - 1])
            out[i] = values[index[j - 1]] + fraction * (
                values[index[j]] - values[index[j - 1]]
            )
    return out


def attach_history(rows):
    groups = defaultdict(list)
    for r in rows:
        r["phase"] = phase_clock(r["time"], r["x"][:, 49])
        recording = (
            r["person"] + "/front/Squat.csv"
            if r["source"] == "Capital"
            else r["recording"]
        )
        groups[r["person"], recording].append(r)
    for (_, recording), group in groups.items():
        group.sort(key=lambda r: tuple(r["frames"]))
        if len({tuple(r["frames"]) for r in group}) != len(group):
            raise ValueError("Duplicated native interval in the same recording")
        for r in group:
            start = r["frames"][0]
            past = []
            for earlier in reversed(group):
                end = earlier["frames"][-1]
                if (
                    0 < start - end <= 900
                    and earlier["phase"] is not None
                    and (not past or end < past[-1]["frames"][0])
                ):
                    past.append(earlier)
                    if len(past) == 3:
                        break
            r["camera_history"] = [v["frames"] for v in past]
            r["recording_key"] = recording
            n = len(r["time"])
            typical = np.full((n, 10), np.nan)
            if past and r["phase"] is not None:
                aligned = np.stack([at_phases(v, r["phase"]) for v in past])
                for i in range(n):
                    supported = aligned[:, i][np.isfinite(aligned[:, i]).all(axis=1)]
                    if len(supported):
                        typical[i] = np.median(supported, axis=0)
            change = r["x"][:, :10] - typical
            r["context"] = np.column_stack((r["x"], change, change * r["x"][:, 40:50]))


def reflect_history(x):
    if x.ndim != 2 or x.shape[1] != 70:
        raise ValueError("Expected 50 camera and 20 signed contextual channels")
    return np.column_stack((reflect(x[:, :50]), -x[:, 50:]))


def run(cache, optics, phones, out):
    rules = load_config(RULES).rules
    old = observations(optics, phones, rules)
    for r in old:
        r["cohort"] = r["source"] + "/earlier"
    rows = old + additional(cache, rules)
    attach_history(rows)
    output, folds = [], {}
    for person in sorted({r["person"] for r in rows}):
        donors = [r for r in rows if r["person"] != person]
        models, folds[person] = {}, {}
        for field, mirror in (("x", reflect), ("context", reflect_history)):
            training = [{**r, "x": r[field]} for r in donors]
            has_event = any(
                np.any(np.isfinite(v["x"]).all(axis=1) & (np.abs(v["y"]) == 1))
                for v in training
            )
            if not has_event:
                models[field], folds[person][field] = {}, {}
                continue
            x, y, w, folds[person][field] = balanced_samples(training, mirror)
            models[field] = fit_classifiers(x, y, w, ("linear", "fourier"))
        for r in (v for v in rows if v["person"] == person):
            obs = np.isfinite(r["context"]).all(axis=1)
            row = {
                k: r[k]
                for k in (
                    "person",
                    "cohort",
                    "source",
                    "reference",
                    "frames",
                    "recording_key",
                    "camera_history",
                )
            }
            row.update(
                camera_phase=r["phase"] is not None,
                history_frames=int(obs.sum()),
                total_frames=len(obs),
                observed_reference_history_frames=int(
                    (obs & (r["ref_mask"] != 0)).sum()
                ),
                methods={},
            )
            for classifier in ("linear", "fourier"):
                original = probabilities(models["x"][classifier], r["x"])
                combined = original.copy()
                if classifier in models["context"]:
                    extra = probabilities(
                        models["context"][classifier], r["context"], reflect_history
                    )
                    ok = np.isfinite(extra).all(axis=1)
                    combined[ok] = extra[ok]
                for name, prob in (("baseline", original), ("history", combined)):
                    d = decide(prob, r["time"], 0.60, rules)
                    row["methods"][name + "/" + classifier] = {
                        **d,
                        **signed_comparison(d, r["ref_mask"], r["time"], rules),
                    }
            output.append(row)
    groups = {"all": output}
    for f in ("source", "cohort", "person"):
        for value in sorted({r[f] for r in output}):
            groups[value] = [r for r in output if r[f] == value]
    tables = {}
    for key, rows in groups.items():
        records = [{**r, **r["methods"]} for r in rows]
        tables[key] = {}
        for method in records[0]["methods"]:
            t = score(records, method)
            t["confirmed_sustained_errors"] = sum(
                r["reference"] == "fail"
                and r[method]["decision"] == "fail"
                and r[method]["sustained_same_side"]
                for r in records
            )
            tables[key][method] = t
    for k, t in tables["all"].items():
        print(
            k,
            *(
                t[f]
                for f in (
                    "macro_f1",
                    "false_positive",
                    "wrong_pass",
                    "rejected_known",
                    "same_side_frames",
                    "native_reference_active_camera_frames",
                    "confirmed_sustained_errors",
                )
            ),
            flush=True,
        )
    write_json(
        out,
        {"plan_sha256": sha256(PLAN), "rows": output, "tables": tables, "folds": folds},
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for option in ("cache", "previous-optical", "previous-phones", "out"):
        p.add_argument("--" + option, type=Path, required=True)
    args = p.parse_args()
    if args.out.exists():
        raise FileExistsError(args.out)
    run(args.cache, args.previous_optical, args.previous_phones, args.out)
