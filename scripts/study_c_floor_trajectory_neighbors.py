"""Compare complete phase-aligned push-up trajectories across distinct donor people."""

import argparse
from collections import Counter
from pathlib import Path

import numpy as np
from report_c_effectiveness import subject_interval, summarize
from study_c_external_floor_panels import LABEL, floor
from study_c_floor_causal_posture import joints
from study_c_floor_relative_depth import SUBTYPES, geometry
from study_c_floor_view_offset import BASELINE, panels

PLAN = floor.ROOT / "configs/c_floor_trajectory_neighbors.json"


def align(times, values, turn):
    t = np.asarray(times)
    if len(t) < 3 or turn is None or not t[0] < turn < t[-1]:
        return None
    if len(t) != len(values) or np.any(np.diff(t) <= 0):
        raise ValueError("Trajectory requires strictly ordered native frames")
    sampled = []
    for when in np.r_[np.linspace(t[0], turn, 5), np.linspace(turn, t[-1], 5)[1:]]:
        j = int(np.searchsorted(t, when))
        if j < len(t) and t[j] == when:
            point = values[j]
        elif (
            j == 0
            or j == len(t)
            or values[j] is None
            or values[j - 1] is None
            or t[j] - t[j - 1] > 100
        ):
            point = None
        else:
            a, b = np.array(values[j - 1]), np.array(values[j])
            point = a + ((when - t[j - 1]) / (t[j] - t[j - 1])) * (b - a)
        if point is None:
            return None
        sampled.append(point)
    return np.asarray(sampled)


def trajectory(k, clip, frames, depths, rules):
    side, turn_frame, points = floor.side_and_turn(frames, clip, rules)
    indices = [j + side for j in (11, 23, 27)]
    times, signal, turn = [], [], None
    for f, pts in zip(frames, points, strict=True):
        timestamp, z = depths[k, f[0]]
        if timestamp != f[1]:
            raise ValueError("Depth and camera clock differ")
        if f[0] == turn_frame:
            turn = timestamp
        times.append(timestamp)
        xy = joints(f, pts, side)
        g = None
        if xy is not None and all(i in z for i in indices):
            g = geometry(np.column_stack((xy, [z[i] for i in indices])))
        signal.append([g[0], g[2], g[3]] if g is not None else None)
    return {"trajectory": align(times, signal, turn)}


def train(training, held):
    pool = sorted(
        (
            r
            for r in training
            if r["person"] != held
            and r["label"] in SUBTYPES
            and r["trajectory"] is not None
        ),
        key=lambda r: (r["clip"], *r["frames"], r["person"]),
    )
    counts = Counter(r["person"] for r in pool)
    if len(counts) < 3:
        return None
    x = np.stack([r["trajectory"] for r in pool])
    pooled = x.reshape(-1, x.shape[-1])
    weights = np.repeat(
        [1 / (len(counts) * counts[r["person"]] * x.shape[1]) for r in pool], x.shape[1]
    )
    scales = []
    for channel in pooled.T:
        order = np.argsort(channel, kind="stable")
        lo, hi = np.searchsorted(np.cumsum(weights[order]), [0.25, 0.75])
        width = channel[order[hi]] - channel[order[lo]]
        if width <= 1e-12:
            return None
        scales.append(float(width))
    return {
        "donors": pool,
        "people": dict(sorted(counts.items())),
        "x": x,
        "scale": scales,
    }


def query(row, model):
    if row["trajectory"] is None or model is None:
        return "unknown", []
    diff = (row["trajectory"] - model["x"]) / model["scale"]
    distance = np.sqrt(np.mean(diff**2, axis=(1, 2)))
    neighbors, seen = [], set()
    for index in np.argsort(distance, kind="stable"):
        rep = model["donors"][index]
        if rep["person"] in seen:
            continue
        seen.add(rep["person"])
        neighbors.append(
            {
                "person": rep["person"],
                "clip": rep["clip"],
                "frames": rep["frames"],
                "state": rep["label"],
                "distance": float(distance[index]),
            }
        )
        if len(neighbors) == 3:
            break
    states = {n["state"] for n in neighbors}
    return neighbors[0]["state"] if len(states) == 1 else "unknown", neighbors


def run(out):
    data = panels(trajectory, "trajectory")
    fits, report, scores = {}, {}, {}
    for name, rows in data.items():
        results = []
        for r in rows:
            held = r["person"] if name == "mendeley" else None
            if held not in fits:
                fits[held] = train(data["mendeley"], held)
            state, neighbors = query(r, fits[held])
            base = r["predictions"]["depth"]["decision"]
            results.append(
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
                    "base": base,
                    "state": state,
                    "neighbors": neighbors,
                    "augmented": "fail" if state in ("pike", "sag") else base,
                }
            )
        report[name], scores[name] = results, {}
        for k in ("base", "state", "augmented"):
            obs = [
                (
                    LABEL[r["label"]],
                    LABEL[r[k]] if k == "state" else r[k],
                    r["duration_seconds"],
                    r["person"],
                )
                for r in results
                if not r["overlap"]
            ]
            table = summarize(obs)
            if name == "mendeley" and k == "augmented":
                table["interval"] = subject_interval(obs)
            scores[name][k] = table
        print(
            name,
            [
                (
                    k,
                    t["macro_f1"],
                    t["false_positive"],
                    t["wrong_pass"],
                    t["rejected_known"],
                )
                for k, t in scores[name].items()
            ],
            flush=True,
        )
    folds = {
        k or "all_training_people": {f: v[f] for f in ("people", "scale")} if v else {}
        for k, v in fits.items()
    }
    floor.write_json(
        out,
        {
            "plan_sha256": floor.sha256(PLAN),
            "baseline_sha256": floor.sha256(BASELINE),
            "folds": folds,
            "rows": report,
            "tables": scores,
        },
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    if args.out.exists():
        raise FileExistsError(args.out)
    run(args.out)
