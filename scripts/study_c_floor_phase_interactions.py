"""Test nonlinear interactions across native push-up phases on whole held-out people."""

import argparse
from collections import Counter
from pathlib import Path

import numpy as np
from capture_c_floor_relative_depth import (
    external_identity,
    external_inputs,
    load_depths,
)
from report_c_effectiveness import subject_interval, summarize
from study_c_external_floor_panels import EVIDENCE, LABEL, floor
from study_c_floor_causal_posture import joints
from study_c_floor_relative_depth import SUBTYPES, aggregate, geometry
from study_c_floor_trajectory_neighbors import align
from study_c_floor_view_offset import BASELINE, panels
from study_c_upper_arm import CONFIG

PLAN = floor.ROOT / "configs/c_floor_phase_interactions.json"


def features(k, clip, frames, depths, rules):
    side, turning, pts = floor.side_and_turn(frames, clip, rules)
    time, screen, spatial, turning_time = [], [], [], None
    ids = [j + side for j in (11, 23, 27)]
    for f, points in zip(frames, pts, strict=True):
        t, z = depths[k, f[0]]
        if t != f[1]:
            raise ValueError("Depth clock differs from registered frame")
        time.append(t)
        if f[0] == turning:
            turning_time = t
        xy = joints(f, points, side)
        screen.append(geometry(xy) if xy is not None else None)
        spatial.append(
            geometry(np.column_stack((xy, [z[j] for j in ids])))
            if xy is not None and all(j in z for j in ids)
            else None
        )
    xy, xyz = aggregate(screen, np.asarray(time)), aggregate(spatial, np.asarray(time))
    if xy is None or xyz is None:
        return {"geometry": None}
    curve = align(
        time,
        [[v[0], v[2], v[3]] if v is not None else None for v in spatial],
        turning_time,
    )
    return {
        "geometry": np.r_[
            xy, xyz, curve.ravel() if curve is not None else np.full(27, np.nan)
        ]
    }


def feature_vector(r):
    if r["geometry"] is None:
        return None
    p = r["peaks"]["depth"]
    return np.r_[
        r["geometry"],
        [p[k]["value"] if p[k] is not None else np.nan for k in ("sag", "pike")],
    ]


def fit(training, held):
    from sklearn.ensemble import HistGradientBoostingClassifier

    donors = [
        r
        for r in training
        if r["person"] != held and r["label"] in SUBTYPES and r["features"] is not None
    ]
    counts = Counter((r["person"], r["label"]) for r in donors)
    groups = Counter(s for _, s in counts)
    if set(groups) != SUBTYPES:
        raise ValueError("Missing training class")
    w = np.array(
        [1 / (groups[r["label"]] * counts[r["person"], r["label"]]) for r in donors]
    )
    model = HistGradientBoostingClassifier(
        max_depth=2,
        max_leaf_nodes=4,
        min_samples_leaf=12,
        learning_rate=0.05,
        max_iter=100,
        l2_regularization=3,
        early_stopping=False,
        random_state=31,
    )
    model.fit(
        [r["features"] for r in donors],
        [r["label"] for r in donors],
        sample_weight=w * len(w) / w.sum(),
    )
    return model, {
        s: sorted(p for p, label in counts if label == s) for s in sorted(groups)
    }


def inference(r, model):
    base = r["predictions"]["depth"]["decision"]
    result = {"base": base, "primary": base, "direct": "unknown", "probabilities": None}
    if r["features"] is not None:
        prob = dict(
            zip(
                model.classes_,
                map(float, model.predict_proba(r["features"][None, :])[0]),
                strict=True,
            )
        )
        result.update(probabilities=prob, direct=LABEL[max(prob, key=prob.get)])
        if max(prob["sag"], prob["pike"]) >= 0.80:
            result["primary"] = "fail"
        elif prob["straight"] >= 0.90 and not r["predictions"]["depth"]["cues"]:
            result["primary"] = "pass"
    return result


def kaggle():
    rev, pos, dep = (
        EVIDENCE / ("kaggle_new_" + f)
        for f in ("review.json", "poses.jsonl.gz", "depths.jsonl.gz")
    )
    zz = load_depths(dep, external_identity(rev, pos))
    scores = {
        (r["clip"], *r["frames"]): r
        for r in floor.read(EVIDENCE / "kaggle_new_scores.json")["rows"]
    }
    rules = floor.load_config(CONFIG).rules
    rows = []
    for _, k, c, frames, _ in external_inputs(rev, pos):
        r = scores.pop((k, frames[0][0], frames[-1][0]))
        rows.append(
            {
                "person": r["scene"],
                "clip": k,
                "label": r["trunk_subtype"],
                "frames": r["frames"],
                "duration_seconds": r["duration_seconds"],
                "overlap": r["prior_pilot_scene"],
                "peaks": {"depth": r["peaks"]},
                "predictions": {
                    "depth": {
                        "cues": r["sustained_cues"],
                        "decision": r["trunk_sustained"],
                    }
                },
                **features(k, c, frames, zz, rules),
            }
        )
    if scores:
        raise ValueError("Incomplete new films")
    return rows


def run(out):
    data = panels(features, "geometry")
    data["kaggle"] = kaggle()
    for rows in data.values():
        for r in rows:
            r["features"] = feature_vector(r)
    models, folds, records, tables = {}, {}, {}, {}
    for name, rows in data.items():
        observed = []
        for r in rows:
            held = r["person"] if name == "mendeley" else None
            if held not in models:
                models[held], folds[held or "all_training_people"] = fit(
                    data["mendeley"], held
                )
            observed.append(
                {
                    **{
                        k: r[k]
                        for k in (
                            "clip",
                            "frames",
                            "label",
                            "person",
                            "duration_seconds",
                        )
                    },
                    "overlap": bool(r.get("previous_ucf_scene") or r.get("overlap")),
                    **inference(r, models[held]),
                }
            )
        records[name] = observed
        tables[name] = {}
        filtered = [r for r in observed if not r["overlap"]]
        groups = {"retained": filtered}
        if name == "kaggle":
            groups["all"] = observed
        for group, chosen in groups.items():
            tab = {}
            for method in ("base", "primary", "direct"):
                obs = [
                    (LABEL[r["label"]], r[method], r["duration_seconds"], r["person"])
                    for r in chosen
                ]
                m = summarize(obs)
                if name == "mendeley" and method == "primary":
                    m["interval"] = subject_interval(obs)
                tab[method] = m
            tables[name][group] = tab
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
                    for k, t in tab.items()
                ],
                flush=True,
            )
    floor.write_json(
        out,
        {
            "plan_sha256": floor.sha256(PLAN),
            "base_sha256": floor.sha256(BASELINE),
            "folds": folds,
            "rows": records,
            "tables": tables,
        },
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    if args.out.exists():
        raise FileExistsError(args.out)
    run(args.out)
