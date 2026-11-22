"""Estimate sustained directional hip-offset cutoffs exclusively from other subjects' normal reps."""

import argparse
from collections import Counter
from pathlib import Path

import numpy as np
from capture_c_floor_relative_depth import (
    external_identity,
    external_inputs,
    load_depths,
)
from diagnose_c_external_hip_offset import sustained_peak
from report_c_effectiveness import subject_interval, summarize
from study_c_external_floor_panels import EVIDENCE, LABEL, floor
from study_c_floor_bilateral_depth import PRIOR
from study_c_floor_causal_posture import joints
from study_c_floor_matched_depth import dataset
from study_c_floor_relative_depth import geometry
from study_c_ucf_hip_groups import DEPTHS, POSES, REVIEW
from study_c_upper_arm import CONFIG

PLAN = floor.ROOT / "configs/c_floor_sustained_hip_offset.json"


def extract(k, clip, frames, depths, rules):
    side, _, points = floor.side_and_turn(frames, clip, rules)
    ids = [j + side for j in (11, 23, 27)]
    series = {"image": [], "depth": []}
    t = np.array([f[1] for f in frames])
    phase = (t - t[0]) / max(1, t[-1] - t[0])
    for f, pts in zip(frames, points, strict=True):
        xy = joints(f, pts, side)
        stamp, z = depths[k, f[0]]
        if stamp != f[1]:
            raise ValueError("Source clocks differ")
        xyz = (
            np.column_stack((xy, [z[j] for j in ids]))
            if xy is not None and all(j in z for j in ids)
            else None
        )
        for key, values in (("image", xy), ("depth", xyz)):
            g = geometry(values) if values is not None else None
            series[key].append(float(g[0]) if g is not None else None)
    result = {}
    for key, values in series.items():
        ok = np.array([v is not None for v in values])
        mid = (phase >= 0.25) & (phase <= 0.75)
        can_score = (
            ok.mean() >= 0.60
            and (ok & (phase < 0.25)).any()
            and (ok & (phase > 0.75)).any()
            and (ok & mid).any()
        )
        observations = {}
        for form, sign in (("sag", 1), ("pike", -1)):
            m = (
                sustained_peak(t, [sign * v if v is not None else None for v in values])
                if can_score
                else None
            )
            observations[form] = (
                {"value": m[0], "frames": [frames[m[1]][0], frames[m[2]][0]]}
                if m
                else None
            )
        result[key] = observations
    return {"peaks": result}


def limits(training, held):
    result = {}
    for key in ("depth", "image"):
        result[key] = {}
        for sign in ("sag", "pike"):
            normal = [
                (r["person"], r["peaks"][key][sign]["value"])
                for r in training
                if r["person"] != held
                and r["label"] == "straight"
                and r["peaks"][key][sign] is not None
            ]
            counts = Counter(who for who, _ in normal)
            if not counts:
                raise ValueError("No held-out normal controls")
            ordered = sorted(normal, key=lambda pair: pair[1])
            w = np.array([1 / (len(counts) * counts[who]) for who, _ in ordered])
            pos = int(np.searchsorted(np.cumsum(w), 0.975, side="left"))
            result[key][sign] = {
                "threshold": ordered[pos][1],
                "normal_people": dict(sorted(counts.items())),
            }
    return result


def target_rows(measure=extract):
    old = floor.read(EVIDENCE / "ucf_hip_group_scores.json")["rows"]
    refs = {(r["clip"], *r["frames"]): r for r in old}
    zz = load_depths(DEPTHS, external_identity(REVIEW, POSES))
    rules = floor.load_config(CONFIG).rules
    rows = []
    for _, k, c, frames, _ in external_inputs(REVIEW, POSES):
        r = refs.pop((k, frames[0][0], frames[-1][0]))
        rows.append(
            {
                "clip": k,
                "frames": r["frames"],
                "label": r["trunk_label"],
                "person": r["group"],
                "single": r["trunk_candidate"],
                "duration_seconds": r["duration_seconds"],
                "overlap": r["overlap"],
                **measure(k, c, frames, zz, rules),
            }
        )
    if refs:
        raise ValueError("Missing targeted movie")
    return rows


def run(out):
    previous = floor.read(PRIOR)["rows"]
    training = dataset("mendeley", previous["mendeley"], extract)
    rows_by_panel = {
        "mendeley": training,
        "ucf": dataset("ucf", previous["ucf"], extract),
        "hmdb": dataset("hmdb", previous["hmdb"], extract),
        "ucf_target": target_rows(),
    }
    folds, records, tables = {}, {}, {}
    for name, rows in rows_by_panel.items():
        found = []
        for r in rows:
            held = r["person"] if name == "mendeley" else None
            who = held or "all_training_people"
            if who not in folds:
                folds[who] = limits(training, held)
            predictions = {}
            for method in ("depth", "image"):
                cues = [
                    sign
                    for sign, p in r["peaks"][method].items()
                    if p is not None
                    and p["value"] > folds[who][method][sign]["threshold"]
                ]
                predictions[method] = {
                    "cues": cues,
                    "decision": "fail" if cues else r["single"],
                }
            found.append({**r, "predictions": predictions})
        records[name] = found
        valid = [
            r for r in found if not r.get("previous_ucf_scene") and not r.get("overlap")
        ]
        tables[name] = {}
        for k in ("single", "image", "depth"):
            obs = [
                (
                    LABEL[r["label"]],
                    r["single"] if k == "single" else r["predictions"][k]["decision"],
                    r["duration_seconds"],
                    r["person"],
                )
                for r in valid
            ]
            tables[name][k] = summarize(obs)
            if name == "mendeley" and k == "depth":
                tables[name][k]["interval"] = subject_interval(obs)
        print(
            name,
            [
                (
                    k,
                    v["macro_f1"],
                    v["false_positive"],
                    v["wrong_pass"],
                    v["rejected_known"],
                    v["confusion"]["fail"],
                )
                for k, v in tables[name].items()
            ],
            flush=True,
        )
    floor.write_json(
        out,
        {
            "plan_sha256": floor.sha256(PLAN),
            "single_sha256": floor.sha256(PRIOR),
            "rows": records,
            "tables": tables,
            "folds": folds,
        },
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    if args.out.exists():
        raise FileExistsError(args.out)
    run(args.out)
