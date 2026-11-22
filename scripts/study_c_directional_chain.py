"""Estimate a sag-only ear-to-heel alarm boundary from independently held-out normal repetitions."""

import argparse
from collections import Counter
from itertools import combinations
from pathlib import Path

import numpy as np
from diagnose_c_external_hip_offset import sustained_peak
from report_c_effectiveness import subject_interval, summarize
from study_c_ear_heel_chain import native_data
from study_c_external_floor_panels import EVIDENCE, LABEL, floor
from study_c_floor_contour_transfer import fit, samples

PLAN = floor.ROOT / "configs/c_floor_directional_chain.json"
PRIOR = EVIDENCE / "ear_heel_results.json"
SIGNS = ("sag", "pike")


def fitted(training, excluded, method):
    donors = [r for r in training if r["person"] not in excluded]
    x, y, w, _ = samples(donors, method)
    return fit(x, y, w)


def probabilities(row, method, model):
    scale, clf = model
    x = row[method]
    good = np.isfinite(x).all(axis=1)
    probs = np.full((len(x), len(SIGNS)), np.nan)
    if good.any():
        cols = [list(clf.classes_).index(s) for s in SIGNS]
        probs[good] = clf.predict_proba(scale.transform(x[good]))[:, cols]
    return probs


def peaks(row, probs):
    t = row["times"]
    ok = np.isfinite(probs).all(axis=1)
    result = dict.fromkeys(SIGNS)
    if ok.mean() < 0.75 or np.diff(np.r_[t[0], t[ok], t[-1]]).max() > 200:
        return result
    for j, s in enumerate(SIGNS):
        peak = sustained_peak(
            t, [p if good else None for p, good in zip(probs[:, j], ok, strict=True)]
        )
        if peak is not None:
            value, a, b = peak
            result[s] = {
                "score": value,
                "frames": [row["frames"][0] + a, row["frames"][0] + b],
                "ms": [int(t[a]), int(t[b])],
            }
    return result


def cutoff(controls):
    entries = sorted(controls, key=lambda r: r["score"])
    counts = Counter(r["person"] for r in entries)
    if len(counts) < 3:
        return None
    weights = np.array([1 / (len(counts) * counts[r["person"]]) for r in entries])
    j = int(np.searchsorted(np.cumsum(weights), 0.95))
    return {"limit": entries[j]["score"], "normal_people": dict(sorted(counts.items()))}


def estimate_controls(training, people, outer):
    normal = {
        p: [r for r in training if r["person"] == p and r["label"] == "straight"]
        for p in people
    }
    controls = {p: [] for p in [*people, None]}

    def add_control(held, inner, model):
        for r in normal[inner]:
            v = peaks(r, probabilities(r, "chain", model))["sag"]
            if v is not None:
                controls[held].append(
                    {
                        "person": inner,
                        "clip": r["clip"],
                        "frames": r["frames"],
                        "score": v["score"],
                    }
                )

    for p in people:
        add_control(None, p, outer[p]["chain"])
    for a, b in combinations(people, 2):
        if not normal[a] and not normal[b]:
            continue
        model = fitted(training, {a, b}, "chain")
        add_control(a, b, model)
        add_control(b, a, model)
    return controls


def policies(solo, joint, limit):
    sag = solo["sag"] and solo["sag"]["score"]
    pike = solo["pike"] and solo["pike"]["score"]
    agreement = [s for s in SIGNS if joint[s] is not None and joint[s]["score"] >= 0.80]
    calibrated = (
        ["sag"]
        if limit is not None and sag is not None and sag > limit["limit"]
        else []
    )
    return {
        "sag_calibrated": calibrated,
        "sag_fixed": ["sag"] if sag is not None and sag >= 0.8 else [],
        "pike_fixed": ["pike"] if pike is not None and pike >= 0.8 else [],
        "agreement": agreement,
        "calibrated_with_pike_agreement": calibrated
        + (["pike"] if "pike" in agreement else []),
    }


def run(out):
    data = native_data()
    training = data["mendeley"]
    people = sorted({r["person"] for r in training})
    models = {
        p: {m: fitted(training, {p}, m) for m in ("chain", "control")}
        for p in [*people, None]
    }
    controls = estimate_controls(training, people, models)
    limits = {p: cutoff(rs) for p, rs in controls.items()}
    previous = floor.read(PRIOR)["rows"]
    records, tables = {}, {}
    for name, rows in data.items():
        expected = {(r["clip"], *r["frames"]): r for r in previous[name]}
        evaluated = []
        for r in rows:
            who = r["person"] if name == "mendeley" else None
            scores = {m: probabilities(r, m, model) for m, model in models[who].items()}
            solo = peaks(r, scores["chain"])
            joint = peaks(r, np.minimum(scores["chain"], scores["control"]))
            cues = policies(solo, joint, limits[who])
            old = expected.pop((r["clip"], *r["frames"]))
            if (
                r["base"] == "fail" or bool(cues["sag_fixed"] or cues["pike_fixed"])
            ) != (old["predictions"]["chain"]["decision"] == "fail"):
                raise ValueError(
                    "Independent score maxima do not reproduce the frozen two-direction classifier"
                )
            evaluated.append(
                {
                    **{
                        k: r[k]
                        for k in (
                            "person",
                            "clip",
                            "frames",
                            "label",
                            "duration_seconds",
                            "base",
                            "overlap",
                        )
                    },
                    "solo": solo,
                    "joint": joint,
                    "cues": cues,
                    "predictions": {
                        k: "fail" if v else r["base"] for k, v in cues.items()
                    },
                }
            )
        if expected:
            raise ValueError("Original held rows not reproduced")
        records[name] = evaluated
        groups = {"retained": [r for r in evaluated if not r["overlap"]]}
        if name == "kaggle":
            groups["all"] = evaluated
        tables[name] = {}
        for group, subset in groups.items():
            results = {}
            for method in evaluated[0]["predictions"]:
                obs = [
                    (
                        LABEL[r["label"]],
                        r["predictions"][method],
                        r["duration_seconds"],
                        r["person"],
                    )
                    for r in subset
                ]
                m = summarize(obs)
                if name == "mendeley":
                    m["interval"] = subject_interval(obs)
                results[method] = m
            tables[name][group] = results
            print(
                name,
                group,
                [
                    (
                        k,
                        t["macro_f1"],
                        t["false_positive"],
                        t["wrong_pass"],
                        t["rejected_known"],
                    )
                    for k, t in results.items()
                ],
                flush=True,
            )
    folds = {
        p or "all_training_people": {
            "cutoff": limits[p],
            "inner_held_normal_repetitions": rs,
        }
        for p, rs in controls.items()
    }
    floor.write_json(
        out,
        {
            "plan_sha256": floor.sha256(PLAN),
            "prior_sha256": floor.sha256(PRIOR),
            "folds": folds,
            "rows": records,
            "tables": tables,
        },
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    if a.out.exists():
        raise FileExistsError(a.out)
    run(a.out)
