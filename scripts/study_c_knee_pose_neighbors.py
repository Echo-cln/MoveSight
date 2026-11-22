"""Retrieve same-state frontal leg trajectories from other people and verify native optical timing."""

import argparse
from collections import defaultdict
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree
from sklearn.preprocessing import StandardScaler
from study_c_expanded_camera_knees import additional
from study_c_frontal_knee_alignment import RULES
from study_c_knee_phase_progress import PRIOR
from study_c_paired_leg_training import score
from study_c_side_pushups import ROOT, load_config, read, sha256, write_json
from study_c_signed_knee_state import balanced_samples, decide, observations, reflect
from study_c_temporal_optical_knees import signed_comparison

PLAN = ROOT / "configs/c_knee_pose_neighbors.json"
STATES = (-1, 0, 1)


def train(donors):
    x, _, weights, meta = balanced_samples(donors)
    scale = StandardScaler().fit(x, sample_weight=weights).scale_
    by_state = defaultdict(list)
    for r in donors:
        x, y = r["x"], r["y"]
        ok = np.isfinite(x).all(axis=1) & np.isfinite(y)
        x = np.vstack((x[ok], reflect(x[ok]))) / scale
        y = np.r_[y[ok], -y[ok]]
        for c in STATES:
            if (y == c).any():
                by_state[c, r["person"]].append(x[y == c])
    trees = defaultdict(dict)
    for (c, p), sequences in by_state.items():
        points = np.vstack(sequences)
        if len(points) >= 3:
            trees[c][p] = cKDTree(points)
    if set(trees) != set(STATES):
        raise ValueError("Incomplete other-person optical state library")
    return scale, trees, meta


def distances(x, scale, trees):
    good = np.isfinite(x).all(axis=1)
    result = {method: np.full((len(x), 3), np.nan) for method in ("median", "nearest")}
    if good.any():
        for j, c in enumerate(STATES):
            by_person = []
            for tree in trees[c].values():
                d, _ = tree.query(x[good] / scale, k=3, workers=1)
                by_person.append(np.sqrt(np.mean(d**2, axis=1)))
            result["median"][good, j] = np.median(by_person, axis=0)
            result["nearest"][good, j] = np.min(by_person, axis=0)
    return result


def classified(d, margin):
    values = np.full_like(d, np.nan)
    good = np.isfinite(d).all(axis=1)
    bounds = np.sort(d[good], axis=1)
    winner = np.argmin(d[good], axis=1)
    separated = (bounds[:, 0] <= margin * bounds[:, 1]) & (bounds[:, 0] < bounds[:, 1])
    values[good] = (winner[:, None] == np.arange(3)) & separated[:, None]
    return values


def run(cache, extension, phones, out):
    rules = load_config(RULES).rules
    data = observations(extension, phones, rules) + additional(cache, rules)
    previous = {(r["person"], *r["frames"]): r for r in read(PRIOR)["rows"]}
    folds, records = {}, []
    for p in sorted({r["person"] for r in data}):
        scale, trees, meta = train([r for r in data if r["person"] != p])
        folds[p] = meta
        if any(p in v for v in trees.values()):
            raise ValueError("Test person's frames entered the library")
        for r in (r for r in data if r["person"] == p):
            ref = previous.pop((p, *r["frames"]))
            if ref["reference"] != r["reference"]:
                raise ValueError("Independent reference changed")
            d = distances(r["x"], scale, trees)
            t, mask = r["time"], r["ref_mask"]
            row = {k: r[k] for k in ("source", "person", "frames", "reference")}
            row["methods"] = {}
            for mode, distance, margin in (
                ("median", d["median"], 0.8),
                ("nearest", d["nearest"], 0.8),
                ("closest_no_margin", d["median"], 1.0),
            ):
                codes = classified(distance, margin)
                outcome = decide(codes, t, 1.0, rules)
                outcome.update(signed_comparison(outcome, mask, t, rules))
                row["methods"][mode] = outcome
                if mode == "median":
                    relaxed = dict(outcome)
                    if relaxed["decision"] == "unknown" and np.isfinite(codes).all():
                        relaxed["decision"] = "pass"
                    row["methods"]["observed_no_error_pass"] = relaxed
            row["independent_event_distances"] = [
                {
                    "ms": int(t[i]),
                    "optical_sign": int(mask[i]),
                    "median_left_normal_right": d["median"][i].tolist()
                    if np.isfinite(d["median"][i]).all()
                    else None,
                }
                for i in np.flatnonzero(mask)
            ]
            records.append(row)
    if previous:
        raise ValueError("Missing registered query")
    tables = {}
    for g in ("all", *sorted({r["source"] for r in records}), *sorted(folds)):
        rows = [
            {**r, **r["methods"]}
            for r in records
            if g == "all" or g in (r["person"], r["source"])
        ]
        tables[g] = {m: score(rows, m) for m in rows[0]["methods"]}
    print(
        {
            k: (
                v["macro_f1"],
                v["false_positive"],
                v["wrong_pass"],
                v["rejected_known"],
                v["sustained_same_side"],
            )
            for k, v in tables["all"].items()
        }
    )
    write_json(
        out,
        {
            "plan_sha256": sha256(PLAN),
            "membership_sha256": sha256(PRIOR),
            "folds": folds,
            "rows": records,
            "tables": tables,
        },
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ("cache", "previous-optical", "previous-phones", "out"):
        p.add_argument("--" + arg, type=Path, required=True)
    a = p.parse_args()
    if a.out.exists():
        raise FileExistsError(a.out)
    run(a.cache, a.previous_optical, a.previous_phones, a.out)
