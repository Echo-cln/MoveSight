"""Test visible head, hip and knee bends on native frames of person-held-out push-ups."""

import argparse
from pathlib import Path

import numpy as np
from capture_c_ear_heel_chain import EXTERNAL, HOME, PLAN, load
from capture_c_floor_contours import all_segments
from capture_c_floor_relative_depth import (
    external_identity,
    external_inputs,
    load_depths,
)
from report_c_effectiveness import subject_interval, summarize
from study_c_external_floor_panels import EVIDENCE, LABEL, floor
from study_c_floor_contour_transfer import classify, fit, samples
from study_c_floor_relative_depth import geometry
from study_c_floor_support_line_range import INDEX as GAP_INDEX
from study_c_floor_support_line_range import REVIEW as GAP_REVIEW
from study_c_floor_view_offset import BASELINE
from study_c_upper_arm import CONFIG


def projected_chain(ear, shoulder, hip, knee, ankle, heel):
    """Return angles and relative bends in the vertical plane through the shoulder and ankle."""
    horizontal = (ankle - shoulder)[[0, 2]]
    span = float(np.linalg.norm(horizontal))
    if span < 40:
        return None
    axis = horizontal / span
    xyz = np.asarray([ear, shoulder, hip, knee, ankle, heel]) - shoulder
    p = np.column_stack((xyz[:, [0, 2]] @ axis, xyz[:, 1]))
    ear, shoulder, hip, knee, ankle, heel = p
    vector = []
    for a, b in (
        (ear, shoulder),
        (shoulder, hip),
        (hip, knee),
        (knee, heel),
        (heel, ankle),
    ):
        delta = b - a
        length = np.linalg.norm(delta)
        if length < 3:
            return None
        vector.extend(delta / length)
    for a, m, b in (
        (ear, shoulder, hip),
        (shoulder, hip, knee),
        (shoulder, hip, heel),
        (hip, knee, heel),
    ):
        if abs(b[0] - a[0]) < 10:
            return None
        fraction = (m[0] - a[0]) / (b[0] - a[0])
        vector.append((m[1] - a[1] - fraction * (b[1] - a[1])) / span)
    return vector


def image_point(values, w, h):
    if values is None:
        return None
    x, y, z, visibility, presence = values
    if (
        presence is None
        or not np.isfinite([x, y, z, visibility, presence]).all()
        or not (0 <= x <= 1 and 0 <= y <= 1 and visibility >= 0.6 and presence >= 0.5)
    ):
        return None
    return np.array([x * w, y * h, z])


def measure(key, clip, frames, extra, zs, rules):
    side, _, points = floor.side_and_turn(frames, clip, rules)
    basic = np.full((len(frames), 4), np.nan)
    chain = np.full((len(frames), 18), np.nan)
    for j, (frame, pts) in enumerate(zip(frames, points, strict=True)):
        i, t, w, h, _ = frame
        new_t, new = extra[key, i]
        old_t, depth = zs[key, i]
        if t != new_t or t != old_t:
            raise ValueError("New joints and original tracks differ in time")
        if not pts:
            continue
        old = []
        for ix in (11 + side, 23 + side, 27 + side):
            v = pts.get(ix)
            old.append(
                image_point((*v[:2], depth[ix], *v[2:]), w, h)
                if v is not None and ix in depth
                else None
            )
        if any(p is None for p in old):
            continue
        g = geometry(np.asarray(old))
        if g is None:
            continue
        basic[j] = g
        ear, knee, heel = (image_point(new.get(ix + side), w, h) for ix in (7, 25, 29))
        if any(p is None for p in (ear, knee, heel)):
            continue
        expanded = projected_chain(ear, old[0], old[1], knee, old[2], heel)
        if expanded is not None:
            chain[j] = np.r_[g, expanded]
    return basic, chain


def native_data():
    old = floor.read(BASELINE)["rows"]
    aliases = {r["alias"]: r["clip"] for r in floor.read(GAP_INDEX)["rows"]}
    unseen = {
        (aliases[r["alias"]], r["first"], r["last"]): r
        for r in floor.read(GAP_REVIEW)["rows"]
        if r["first"] is not None
    }
    rules = floor.load_config(CONFIG).rules
    all_rows = {}
    for name in ("mendeley", *EXTERNAL):
        extra = load(name)
        if name == "mendeley":
            tracks = all_segments()
            zz = load_depths(EVIDENCE / "floor_relative_depths.jsonl.gz")
        else:
            review, poses, _ = EXTERNAL[name]
            tracks = external_inputs(EVIDENCE / review, EVIDENCE / poses)
            depth_file = {
                "ucf_target": "ucf_hip_group_depths",
                "kaggle": "kaggle_new_depths",
            }.get(name, name + "_relative_depths")
            zz = load_depths(
                EVIDENCE / (depth_file + ".jsonl.gz"),
                external_identity(EVIDENCE / review, EVIDENCE / poses),
            )
        if name == "kaggle":
            prior = {
                (r["clip"], *r["frames"]): {
                    "label": r["trunk_subtype"],
                    "person": r["scene"],
                    "duration_seconds": r["duration_seconds"],
                    "base": r["trunk_sustained"],
                    "overlap": r["prior_pilot_scene"],
                }
                for r in floor.read(EVIDENCE / "kaggle_new_scores.json")["rows"]
            }
        else:
            prior = {
                (r["clip"], *r["frames"]): {
                    "label": r["label"],
                    "person": r["person"],
                    "duration_seconds": r["duration_seconds"],
                    "base": r["predictions"]["depth"]["decision"],
                    "overlap": bool(r.get("overlap") or r.get("previous_ucf_scene")),
                }
                for r in old[name]
            }
        found = []
        for panel, key, c, frames, who in tracks:
            first, last = frames[0][0], frames[-1][0]
            r = prior.pop((key, first, last))
            times = np.array([f[1] for f in frames])
            if name == "mendeley":
                if who != r["person"]:
                    raise ValueError("Original held identity differs")
                if panel == "unused":
                    ref = unseen.pop((key, first, last))
                else:
                    (ref,) = [
                        v for v in c["reps"] if (v["first"], v["last"]) == (first, last)
                    ]
                if ref["trunk"] != r["label"]:
                    raise ValueError("Visual subtype changed")
                marked = times[[i - first for i in ref["trunk_frames"]]]
                use = (
                    np.ones(len(times), bool)
                    if r["label"] == "straight"
                    else np.min(abs(times[:, None] - marked), axis=1) <= 100
                )
            else:
                use = None
            control, chain = measure(key, c, frames, extra, zz, rules)
            found.append(
                {
                    **r,
                    "clip": key,
                    "frames": [first, last],
                    "times": times,
                    "control": control,
                    "chain": chain,
                    "use_for_label": use,
                }
            )
        if prior:
            raise ValueError("Incomplete registered cohort")
        all_rows[name] = found
    if unseen:
        raise ValueError("Missing donor evidence")
    return all_rows


def run(out):
    rows = native_data()
    cache, folds, tables, records = {}, {}, {}, {}
    for name, data in rows.items():
        evaluated = []
        for r in data:
            held = r["person"] if name == "mendeley" else None
            group = held or "all_training_people"
            if group not in cache:
                cache[group], folds[group] = {}, {}
                donors = [s for s in rows["mendeley"] if s["person"] != held]
                for method in ("control", "chain"):
                    x, y, w, meta = samples(donors, method)
                    cache[group][method] = fit(x, y, w)
                    folds[group][method] = meta
            pred = {}
            for method, (scaler, model) in cache[group].items():
                x = r[method]
                good = np.isfinite(x).all(axis=1)
                probs = np.full((len(x), 3), np.nan)
                if good.any():
                    probs[good] = model.predict_proba(scaler.transform(x[good]))
                state, cue, reason = classify(
                    probs, model.classes_, r["times"], r["frames"][0], 0.80
                )
                pred[method] = {
                    "observed_frames": int(good.sum()),
                    "total_frames": len(good),
                    "state": state,
                    "cue": cue,
                    "decision": "fail" if cue else r["base"],
                    "reason": reason,
                }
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
                    "predictions": pred,
                }
            )
        records[name] = evaluated
        groups = {"retained": [r for r in evaluated if not r["overlap"]]}
        if name == "kaggle":
            groups["all"] = evaluated
        tables[name] = {}
        for group, subset in groups.items():
            report = {}
            for method in ("base", "control", "chain"):
                obs = [
                    (
                        LABEL[r["label"]],
                        r["base"]
                        if method == "base"
                        else r["predictions"][method]["decision"],
                        r["duration_seconds"],
                        r["person"],
                    )
                    for r in subset
                ]
                m = summarize(obs)
                if name == "mendeley" and method == "chain":
                    m["interval"] = subject_interval(obs)
                report[method] = m
            tables[name][group] = report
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
                    for k, t in report.items()
                ],
                flush=True,
            )
    floor.write_json(
        out,
        {
            "plan_sha256": floor.sha256(PLAN),
            "baseline_sha256": floor.sha256(BASELINE),
            "captures": {
                name: floor.sha256(HOME / (name + ".jsonl.gz")) for name in rows
            },
            "folds": folds,
            "tables": tables,
            "rows": records,
        },
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    if a.out.exists():
        raise FileExistsError(a.out)
    run(a.out)
