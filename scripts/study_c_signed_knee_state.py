"""Test mirrored, frame-level frontal knee state classifiers against independent optical windows."""

import argparse
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from c_squat_optical_pelvis import optical_inventory
from study_c_capital_cross_ankle import recordings
from study_c_continuous_leg_optics import smooth_supported
from study_c_frontal_knee_alignment import RULES, signed_runs
from study_c_paired_leg_training import leg_series, score
from study_c_profile_knee_transfer import gap, temporal_support
from study_c_side_camera_squat import EVIDENCE
from study_c_side_pushups import ROOT, load_config, read, sha256, write_json
from study_c_temporal_optical_knees import (
    camera_trials,
    feature_sets,
    signed_comparison,
)
from study_c_two_positive_phone_transfer import add_phone

PLAN = ROOT / "configs/c_signed_knee_state.json"
BASE = EVIDENCE / "paired_leg_training.json"
CUTOFFS = (0.60, 0.80)


def reflect(x):
    if x.ndim != 2 or x.shape[1] != 50:
        raise ValueError("Expected forty signed and ten side-invariant features")
    return np.column_stack((-x[:, :40], x[:, 40:]))


def observations(extension, phones, rules):
    _, signals = optical_inventory(extension, rules)
    trials = camera_trials(signals, rules)
    add_phone(trials, phones, signals, rules)
    by_leg = leg_series(rules, extension, phones)
    clocks = {
        (f"Capital/{who}", *rep["frames"]): rep["optical_frames"]
        for who, _, _, _, reps in recordings(extension, phones)
        for rep in reps
    }
    old = {(r["person"], *r["frames"]): r for r in read(BASE)["rows"]}
    for r in trials:
        person = r["person"]
        key = (person, *r["frames"])
        ref = r["truth"].get("anatomical", r["truth"]["original"])
        archived = old.pop(key)
        legs, angles = by_leg.pop(key)
        np.testing.assert_allclose(gap(angles), r["target"], rtol=0, atol=1e-7)
        if r["source"] == "Capital":
            a, b = clocks.pop(key)
            s = signals[person.split("/")[1]]
            separate = np.stack([s[k][a : b + 1 : 4] for k in ("bell", "harrington")])
            np.testing.assert_allclose(
                separate.mean(axis=0), r["target"], rtol=0, atol=1e-7
            )
        else:
            separate = r["target"][None, :]
        if archived["reference"] != ref or archived["simultaneous"][
            "native_reference_active_camera_frames"
        ] != np.count_nonzero(r["ref_mask"]):
            raise ValueError("Optical evidence differs from previous signed study")
        r["reference"] = ref
        r["regression"] = archived["simultaneous"]
        r["x"] = np.column_stack((feature_sets(legs)["temporal"], legs.mean(axis=1)))
        good = np.all(np.abs(separate) <= rules.squat_symmetry_pass_max_deg, axis=0)
        r["y"] = np.where(r["ref_mask"] != 0, r["ref_mask"], np.where(good, 0, np.nan))
        if ref == "unknown":
            r["y"][:] = np.nan
    if old or by_leg or clocks:
        raise ValueError("Missing paired repetitions")
    return trials


def balanced_samples(donors, mirror=reflect):
    chunks, groups, reps = [], defaultdict(set), Counter()
    for r in donors:
        p, x, y = r["person"], r["x"], r["y"]
        ok = np.isfinite(x).all(axis=1) & np.isfinite(y)
        x, y = x[ok], y[ok].astype(int)
        x, y = np.vstack((x, mirror(x))), np.r_[y, -y]
        for state in np.unique(y):
            part = x[y == state]
            chunks.append((part, p, state))
            groups[state].add(p)
            reps[p, state] += 1
    if set(groups) != {-1, 0, 1}:
        raise ValueError("Training folds lack normal or sustained event frames")
    x = np.vstack([v for v, _, _ in chunks])
    y = np.concatenate([np.full(len(v), c) for v, _, c in chunks])
    w = np.concatenate(
        [
            np.full(len(v), 1 / (len(groups[c]) * reps[p, c] * len(v)))
            for v, p, c in chunks
        ]
    )
    meta = {
        str(int(c)): {"people": sorted(ps), "augmented_frames": int(np.sum(y == c))}
        for c, ps in sorted(groups.items())
    }
    return x, y, w * len(w) / w.sum(), meta


def fit_classifiers(x, y, w, names):
    from sklearn.kernel_approximation import RBFSampler
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler

    scale = StandardScaler().fit(x, sample_weight=w)
    z = scale.transform(x)
    fitted = {}
    for name in names:
        kernel = (
            RBFSampler(gamma=1 / 50, n_components=384, random_state=19).fit(z)
            if name == "fourier"
            else None
        )
        features = kernel.transform(z) if kernel is not None else z
        classifier = LogisticRegression(C=1.0, max_iter=600).fit(
            features, y, sample_weight=w
        )
        if list(classifier.classes_) != [-1, 0, 1]:
            raise ValueError("Unexpected state order")
        fitted[name] = scale, kernel, classifier
    return fitted


def models(donors):
    x, y, w, meta = balanced_samples(donors)
    return fit_classifiers(x, y, w, ("linear", "fourier")), meta


def probabilities(model, x, mirror=reflect):
    scale, kernel, clf = model
    valid = np.isfinite(x).all(axis=1)
    probs = np.full((len(x), 3), np.nan)
    if valid.any():

        def infer(a):
            z = scale.transform(a)
            return clf.predict_proba(kernel.transform(z) if kernel is not None else z)

        direct = infer(x[valid])
        reflected = infer(mirror(x[valid]))[:, ::-1]
        probs[valid] = (direct + reflected) / 2
    smoothed = smooth_supported(probs)
    return smoothed / smoothed.sum(axis=1, keepdims=True)


def decide(probs, t, cutoff, rules):
    valid, coverage, longest = temporal_support(probs, t)
    verdict, windows = "unknown", []
    if longest is not None and coverage >= 0.75 and longest <= 100:
        # signed_runs consumes threshold crossings; these tokens encode states, not estimated angles.
        side = np.where(probs[:, 2] > probs[:, 0], 1, -1)
        active = (
            valid
            & (np.maximum(probs[:, 0], probs[:, 2]) >= cutoff)
            & (probs[:, 0] != probs[:, 2])
        )
        windows = signed_runs(
            np.where(active, side * rules.squat_symmetry_fail_min_deg, np.nan), t, rules
        )
        if windows:
            verdict = "fail"
        elif valid.all() and (probs[:, 1] >= cutoff).all():
            verdict = "pass"
    return {
        "decision": verdict,
        "windows_ms": windows,
        "observed": int(valid.sum()),
        "max_gap_ms": longest,
    }


def run(extension, phones, out):
    if out.exists():
        raise FileExistsError(out)
    rules = load_config(RULES).rules
    data = observations(extension, phones, rules)
    rows = [
        {k: r[k] for k in ("person", "source", "frames", "reference", "regression")}
        | {"methods": {}}
        for r in data
    ]
    folds = {}
    names = []
    for level in ("person", "source"):
        for held in sorted({r[level] for r in data}):
            donors = [r for r in data if r[level] != held]
            fitted, details = models(donors)
            people = sorted({r["person"] for r in donors})
            folds[level + "/" + held] = {
                "eligible_donors": people,
                "training_frames_by_state": details,
            }
            for r, rec in zip(data, rows, strict=True):
                if r[level] != held:
                    continue
                if r["person"] in people:
                    raise ValueError("Query pilot entered training")
                for name, model in fitted.items():
                    probs = probabilities(model, r["x"])
                    for c in CUTOFFS:
                        method = f"{level}/{name}/{c:.2f}"
                        obs = decide(probs, r["time"], c, rules)
                        rec["methods"][method] = {
                            **obs,
                            **signed_comparison(obs, r["ref_mask"], r["time"], rules),
                        }
                        if method not in names:
                            names.append(method)
    tables = {}
    for field in ("source", "person"):
        tables[field] = {}
        for val in sorted({r[field] for r in rows}):
            group = [{**r, **r["methods"]} for r in rows if r[field] == val]
            table = {}
            for name in ["regression", *names]:
                v = score(group, name)
                v["errors_with_emitted_same_side_run"] = sum(
                    r["reference"] == "fail"
                    and r[name]["decision"] == "fail"
                    and r[name]["sustained_same_side"]
                    for r in group
                )
                table[name] = v
            tables[field][val] = table
            if field == "source":
                for name in (
                    "regression",
                    "person/linear/0.60",
                    "person/fourier/0.60",
                    "source/fourier/0.60",
                ):
                    v = table[name]
                    print(
                        val,
                        name,
                        v["macro_f1"],
                        v["confusion"],
                        v["same_side_frames"],
                        v["errors_with_emitted_same_side_run"],
                    )
    write_json(
        out,
        {
            "plan_sha256": sha256(PLAN),
            "baseline_sha256": sha256(BASE),
            "training": folds,
            "tables": tables,
            "rows": rows,
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capital-extension", required=True, type=Path)
    parser.add_argument("--phones", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    run(args.capital_extension, args.phones, args.out)
