"""Compare each squat with one earlier verified normal repetition in the same view."""

import argparse
from collections import defaultdict
from pathlib import Path

import numpy as np
from c_squat_optical_pelvis import optical_inventory
from study_c_frontal_knee_alignment import RULES
from study_c_side_pushups import ROOT, load_config, sha256, write_json, write_jsonl
from study_c_temporal_optical_knees import camera_trials, score_trials

PLAN = ROOT / "configs/c_matched_reference_symmetry.json"


def motion_match(query, support):
    """Global path using symmetric motion only; preserve the original frame coordinates."""
    nq, ns = len(query), len(support)
    if min(nq, ns) < 2:
        raise ValueError("A complete motion window needs at least two samples")
    distance = ((query[:, None] - support[None, :]) ** 2).sum(axis=2)
    distance[~np.isfinite(distance)] = 1.0
    allowed = abs(np.linspace(0, 1, nq)[:, None] - np.linspace(0, 1, ns)) <= 0.25
    cost = np.full((nq + 1, ns + 1), np.inf)
    parent = np.full((nq + 1, ns + 1), -1, np.int8)
    cost[0, 0] = 0
    for i in range(1, nq + 1):
        for j0 in np.flatnonzero(allowed[i - 1]):
            j = j0 + 1
            values = (cost[i - 1, j - 1], cost[i - 1, j], cost[i, j - 1])
            step = int(np.argmin(values))
            cost[i, j] = values[step] + distance[i - 1, j - 1]
            parent[i, j] = step
    if not np.isfinite(cost[-1, -1]):
        return None
    indices = [[] for _ in range(nq)]
    i, j = nq, ns
    while i and j:
        indices[i - 1].append(j - 1)
        step = parent[i, j]
        i, j = i - int(step != 2), j - int(step != 1)
    if i or j or not all(indices):
        raise ValueError("Motion alignment skipped an endpoint")
    return indices


def aligned_difference(query, support, indices):
    data = np.full_like(query, np.nan)
    if indices is None:
        return data
    for i, matched in enumerate(indices):
        values = support[matched]
        good = np.isfinite(values).all(axis=1)
        if good.any():
            data[i] = query[i] - np.median(values[good], axis=0)
    return data


def prepare(records):
    groups = defaultdict(list)
    for r in records:
        groups[r["person"], r["recording"]].append(r)
    trials, supports = [], []
    for (person, recording), group in sorted(groups.items()):
        anchor = None
        for r in sorted(group, key=lambda v: v["frames"][0]):
            truth = r["truth"].get("anatomical", r["truth"]["original"])
            if anchor is None and truth == "pass":
                anchor = r
                supports.append(
                    {
                        "person": person,
                        "recording": recording,
                        "frames": r["frames"],
                        "truth": r["truth"],
                    }
                )
                continue
            calibrated = {k: np.full_like(v, np.nan) for k, v in r["features"].items()}
            frame_pair = None
            if anchor is not None:
                if anchor["frames"][1] >= r["frames"][0]:
                    raise ValueError("Support and query intervals overlap")
                frame_pair = anchor["frames"]
                indices = motion_match(r["motion"], anchor["motion"])
                calibrated = {
                    k: aligned_difference(v, anchor["features"][k], indices)
                    for k, v in r["features"].items()
                }
            trials.append({**r, "features": calibrated, "calibration": frame_pair})
    return trials, supports


def run(extension, out):
    if out.exists():
        raise FileExistsError(out)
    rules = load_config(RULES).rules
    _, capital = optical_inventory(extension, rules)
    queries, supports = prepare(camera_trials(capital, rules))
    rows, tables, fitted = score_trials(queries, rules)
    out.mkdir(parents=True)
    detail = out / "repetitions.jsonl"
    write_jsonl(detail, rows)
    write_json(
        out / "summary.json",
        {
            "plan_sha256": sha256(PLAN),
            "queries_sha256": sha256(detail),
            "supports": supports,
            "queries_without_prior_reference": sum(
                r["calibration"] is None for r in rows
            ),
            "fitted_samples": fitted,
            "tables": tables,
        },
    )
    for source, refs in tables.items():
        ref = "anatomical" if source == "Capital" else "original"
        for method, m in refs[ref].items():
            print(source, method, m["macro_f1"], m["confusion"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capital-extension", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    run(args.capital_extension, args.out)
