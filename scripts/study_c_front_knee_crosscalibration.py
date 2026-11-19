"""Fit decision confidence on separate people and test transfer to measured front RGB."""

import argparse
from collections import Counter
from itertools import groupby
from pathlib import Path

import numpy as np
from capture_c_frontal_rgb import IMAGE_SIZE
from report_c_effectiveness import summarize
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from study_c_continuous_leg_optics import EVIDENCE, frontal_trials, temporal_support
from study_c_frontal_knee_alignment import RULES
from study_c_frontal_rgb import EVIDENCE as CAMERA
from study_c_frontal_stance_geometry import camera_inputs, signal, train
from study_c_grouped_symmetry import capital_trials
from study_c_native_knee_duration import measure
from study_c_rotation_order import legs, sources
from study_c_side_pushups import ROOT, load_config, read, sha256, write_json

PLAN = ROOT / "configs/c_front_knee_crosscalibration.json"
NATIVE = EVIDENCE / "native_knee_duration.json"
FMS = EVIDENCE / "fms_four_rgb.json"
CS = (0.1, 1.0, 10.0)
CUTS = (0.50, 0.60, 0.70)


def supported_stats(delta, t, rules):
    ok, cov, gap = temporal_support(delta[:, None], t)
    if cov < 0.75 or gap is None or gap > 100:
        return None
    blocks = []
    for present, group in groupby(range(len(t)), key=lambda i: bool(ok[i])):
        ids = list(group)
        if present:
            stats = measure(delta[ids], t[ids], rules)
            if stats is not None:
                blocks.append(stats[1])
    return [float(np.max(abs(delta[ok]))), max(blocks)] if blocks else None


def score(rows, ref="reference"):
    return summarize([(r[ref], r["decision"], r["seconds"], r["person"]) for r in rows])


def make_rows(raw, models, rules):
    rows = []
    for r in raw:
        values = [
            supported_stats(signal(model, m, r["camera"][m]), r["t"], rules)
            for m, model in models.items()
        ]
        x = (
            [v for s in values for v in s]
            if all(s is not None for s in values)
            else None
        )
        rows.append(
            {k: v for k, v in r.items() if k not in ("camera", "t")} | {"features": x}
        )
    return rows


def instrument_rows(rules):
    trials, _ = frontal_trials(rules, retain_points=True)
    training = [r for r in trials if "rgb" in r["sources"]]
    rehab = []
    for r in training:
        x = camera_inputs(r["image"], r["image_observed"])
        r["original"] = x
        rehab.append(
            {
                "person": r["person"],
                "id": [r["recording"], *r["frames"]],
                "reference": r["truth"],
                "t": r["t"],
                "seconds": (r["frames"][1] - r["frames"][0]) / 30,
                "camera": x,
            }
        )
    frozen = {(r["form"], r["person"], r["rep"]): r for r in read(NATIVE)["rows"]}
    ui = []
    for panel in ("reviewed", "confirmation"):
        order = read(CAMERA / f"ui_{panel}.json")["selection"]["chosen"]
        for k, paths in sorted(sources(panel, False, False).items()):
            old = frozen.pop(k)
            if [sha256(p) for p in paths] != old["source_sha256"]:
                raise ValueError("Native sensor files differ")
            pos, ang = [np.loadtxt(p, delimiter=",") for p in paths[:2]]
            kin = legs(pos, ang, order)
            xy = kin[:, :, :2] * [10.0, -10.0]
            ui.append(
                {
                    "person": k[1],
                    "id": [k[0], k[1], k[2]],
                    "reference": old["reference"]["midpoint"],
                    "hip_consensus": old["reference"]["hip_consensus"],
                    "seconds": old["duration_seconds"],
                    "t": np.rint(np.arange(len(xy)) * 1000 / 30).astype(int),
                    "camera": camera_inputs(xy, np.isfinite(xy).all(axis=2)),
                }
            )
    if frozen:
        raise ValueError("Incomplete native population")
    capital = []
    for p, (a, b), raw, ref, _ in capital_trials():
        capital.append(
            {
                "person": p,
                "id": [a, b],
                "reference": ref,
                "seconds": (b - a) / 30,
                "t": np.rint(np.arange(a, b + 1) * 1000 / 30).astype(int),
                "camera": camera_inputs(
                    raw[:, :, :2], raw[:, :, 2] >= rules.min_visibility
                ),
            }
        )
    poses = read(EVIDENCE / "fms_four_poses.json")["rows"]
    old = {r["person"]: r for r in read(FMS)["rows"]}
    fms = []
    for r in read(EVIDENCE / "fms_four_native.json")["people"]:
        p = r["person"]
        raw = np.full((r["front_count"], 6, 5), np.nan)
        for v in (v for v in poses if v["person"] == p and v["points"]):
            raw[v["ordinal"] - 1] = v["points"]
        ok = (raw[:, :, 3] >= rules.min_visibility) & (
            raw[:, :, 4] >= rules.min_presence
        )
        ok &= ((raw[:, :, :2] >= 0) & (raw[:, :, :2] <= 1)).all(axis=2)
        fms.append(
            {
                "person": p,
                "id": [r["front_ids"][0], r["front_ids"][-1]],
                "reference": old[p]["both_device_known"],
                "front_band": r["front_band"],
                "side_band": r["side_band"],
                "seconds": old[p]["duration_seconds"],
                "t": np.rint(np.array(r["front_times_usec"]) / 1000).astype(int),
                "camera": camera_inputs(raw[:, :, :2] * IMAGE_SIZE, ok),
            }
        )
    return training, rehab, ui, capital, fms


def fit_probability(rows, c):
    used = [
        r
        for r in rows
        if r["reference"] in ("fail", "pass") and r["features"] is not None
    ]
    counts = Counter((r["reference"], r["person"]) for r in used)
    per_class = Counter(label for label, _ in counts)
    if len(per_class) != 2:
        raise ValueError("Cannot train without both reference classes")
    x = np.array([r["features"] for r in used])
    y = np.array([int(r["reference"] == "fail") for r in used])
    weights = np.array(
        [
            len(used)
            / (2 * per_class[r["reference"]] * counts[r["reference"], r["person"]])
            for r in used
        ]
    )
    scaler = StandardScaler().fit(x, sample_weight=weights)
    model = LogisticRegression(C=c, max_iter=1000, tol=1e-8).fit(
        scaler.transform(x), y, sample_weight=weights
    )

    def predict(r):
        if r["features"] is None:
            return None
        return float(model.predict_proba(scaler.transform([r["features"]]))[0, 1])

    return predict, sorted({r["person"] for r in used})


def decide(p, cut):
    if p is None:
        return "unknown"
    if p >= cut:
        return "fail"
    if 1 - p >= cut:
        return "pass"
    return "unknown"


def calibrate(training):
    groups = sorted({r["person"] for r in training})
    table = []
    for c in CS:
        probs = []
        for g in groups:
            fn, used = fit_probability([r for r in training if r["person"] != g], c)
            if g in used:
                raise ValueError("Inner holdout leakage")
            probs.extend((r, fn(r)) for r in training if r["person"] == g)
        for cut in CUTS:
            m = score([r | {"decision": decide(v, cut)} for r, v in probs])
            table.append(
                {
                    "c": c,
                    "cutoff": cut,
                    "macro_f1": m["macro_f1"],
                    "false_positive": m["false_positive"],
                    "rejected_known": m["rejected_known"],
                }
            )
    best = max(
        table,
        key=lambda r: (
            r["macro_f1"],
            -r["false_positive"],
            -r["rejected_known"],
            -r["c"],
        ),
    )
    predict, used = fit_probability(training, best["c"])
    return (
        predict,
        best["cutoff"],
        {"trained_people": used, "selected": best, "inner_scores": table},
    )


def apply(rows, predict, cut):
    results = []
    for r in rows:
        p = predict(r)
        results.append(r | {"p_error": p, "decision": decide(p, cut)})
    return results


def panel(rows, refs):
    return {
        "rows": rows,
        "metrics": {ref: score(rows, ref) for ref in refs},
        "per_person": {
            p: score([r for r in rows if r["person"] == p])
            for p in sorted({r["person"] for r in rows})
        },
    }


def run(out):
    rules = load_config(RULES).rules
    train_rgb, rehab, ui, capital, fms = instrument_rows(rules)

    def first(excluded):
        pool = [r for r in train_rgb if r["person"] != excluded]
        fits = {k: train(pool, "original", k) for k in ("legs", "stance")}
        if any(excluded in v[1] for v in fits.values()):
            raise ValueError("RGB subject leakage")
        return {k: v[0] for k, v in fits.items()}, {k: v[1] for k, v in fits.items()}

    all_first, all_counts = first(None)
    ui_measured = make_rows(ui, all_first, rules)
    ui_results = []
    ui_folds = {}
    for p in sorted({r["person"] for r in ui_measured}):
        fn, cut, fold = calibrate([r for r in ui_measured if r["person"] != p])
        if p in fold["trained_people"]:
            raise ValueError("Native subject leakage")
        ui_folds[p] = fold
        ui_results += apply([r for r in ui_measured if r["person"] == p], fn, cut)
    real_results = []
    real_folds = {}
    for p in sorted({r["person"] for r in rehab}):
        models, counts = first(p)
        fn, cut, fold = calibrate(make_rows(ui, models, rules))
        real_folds[p] = {"first_stage_training": counts, "second_stage": fold}
        real_results += apply(
            make_rows([r for r in rehab if r["person"] == p], models, rules), fn, cut
        )
    fn, cut, final = calibrate(ui_measured)
    results = {
        "ui_projection": panel(ui_results, ("reference", "hip_consensus")),
        "rehab_rgb": panel(real_results, ("reference",)),
        "capital_phone": panel(
            apply(make_rows(capital, all_first, rules), fn, cut), ("reference",)
        ),
        "fms_rgb": panel(
            apply(make_rows(fms, all_first, rules), fn, cut),
            ("reference", "front_band", "side_band"),
        ),
    }
    write_json(
        out,
        {
            "plan_sha256": sha256(PLAN),
            "native_sha256": sha256(NATIVE),
            "fms_sha256": sha256(FMS),
            "ui_folds": ui_folds,
            "rehab_folds": real_folds,
            "full_second_stage": final,
            "full_first_stage": all_counts,
            "panels": results,
        },
    )
    for name, result in results.items():
        for ref, m in result["metrics"].items():
            print(name, ref, m["macro_f1"], m["confusion"])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    if a.out.exists():
        raise FileExistsError(a.out)
    run(a.out)
