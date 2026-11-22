"""Test a bilaterally observed trunk midpoint on the frozen single-camera relative-depth study."""

import argparse
from collections import defaultdict
from pathlib import Path
import numpy as np

from capture_c_floor_contours import all_segments
from capture_c_floor_relative_depth import (
    external_identity,
    external_inputs,
    load_depths,
)
from diagnose_c_held_cues import cutoff_ceiling
from report_c_effectiveness import summarize
from study_c_external_floor_panels import EVIDENCE, LABEL, floor
from study_c_floor_causal_posture import joints
from study_c_floor_relative_depth import aggregate, fit, geometry, predict, predictors

PLAN = floor.ROOT / "configs/c_floor_bilateral_depth.json"
PRIOR = EVIDENCE / "floor_relative_depth_results.json"


def bilateral(left, right):
    """Use midpoint posture and disagreement that is invariant to swapping anatomical sides."""
    mid = (left + right) / 2
    xy, xyz = geometry(mid[:, :2]), geometry(mid)
    projected = [geometry(side[:, :2]) for side in (left, right)]
    in_depth = [geometry(side) for side in (left, right)]
    if any(v is None for v in (xy, xyz, *projected, *in_depth)):
        return None
    scale = np.linalg.norm((mid[2] - mid[0])[[0, 2]])
    transverse = (right[1] - left[1]) - (right[0] - left[0])
    delta = [
        abs(projected[0][0] - projected[1][0]),
        abs(in_depth[0][0] - in_depth[1][0]),
        abs(transverse[1]) / scale,
        abs(transverse[2]) / scale,
    ]
    return xy, xyz, delta


def feature(frames, clip, depths, key):
    sequences = [[], [], []]
    for f in frames:
        points = floor.foreground(f, clip)
        t, zz = depths[key, f[0]]
        if f[1] != t:
            raise ValueError("Bilateral capture clock differs from native track")
        sides = []
        for side in (0, 1):
            xy = joints(f, points, side)
            ids = [j + side for j in (11, 23, 27)]
            if xy is not None and all(j in zz for j in ids):
                sides.append(np.column_stack((xy, [zz[j] for j in ids])))
        measures = bilateral(*sides) if len(sides) == 2 else None
        for j, seq in enumerate(sequences):
            seq.append(measures[j] if measures is not None else None)
    times = np.array([f[1] for f in frames])
    vectors = [aggregate(v, times) for v in sequences]
    return np.concatenate(vectors) if all(v is not None for v in vectors) else None


def dataset(name, old):
    if name == "mendeley":
        zz = load_depths(EVIDENCE / "floor_relative_depths.jsonl.gz")
        segments = list(all_segments())
    else:
        review = EVIDENCE / (name + "_blind_review.json")
        poses = EVIDENCE / (name + "_external_poses.jsonl.gz")
        zz = load_depths(
            EVIDENCE / (name + "_relative_depths.jsonl.gz"),
            external_identity(review, poses),
        )
        segments = list(external_inputs(review, poses))
    frozen = {(r["clip"], *r["frames"]): r for r in old}
    refs = {
        k: {p: r[p] for p in ("person", "label", "held_18", "duration_seconds")}
        for k, r in frozen.items()
    }
    rows = predictors(segments, zz, refs)
    for r, (_, key, clip, frames, _) in zip(rows, segments, strict=True):
        prev = frozen.pop((r["clip"], *r["frames"]))
        vec = feature(frames, clip, zz, key)
        r["both"] = (
            np.r_[r["xyz"], vec] if vec is not None and r["xyz"] is not None else None
        )
        r["reference_single"] = prev["xyz"]["decisions"]["add/0.80"]
        r["previous_ucf_scene"] = prev.get("previous_ucf_scene")
    if frozen:
        raise ValueError("Incomplete original comparison")
    return rows


def run(out):
    old = floor.read(PRIOR)["rows"]
    pool = dataset("mendeley", old["mendeley"])
    models, folds, records, tables = {}, {}, {}, {}
    for name in ("mendeley", "hmdb", "ucf"):
        rows = pool if name == "mendeley" else dataset(name, old[name])
        found = []
        for r in rows:
            held = r["person"] if name == "mendeley" else None
            if held not in models:
                training = [v for v in pool if v["person"] != held]
                eligible = defaultdict(set)
                for v in training:
                    if v["both"] is not None and v["label"] in (
                        "sag",
                        "pike",
                        "straight",
                    ):
                        eligible[v["label"]].add(v["person"])
                models[held] = fit(training, "both") if len(eligible) == 3 else None
                folds[held or "all_training_people"] = {
                    "people_by_subtype": {k: sorted(v) for k, v in eligible.items()},
                    "fitted": models[held] is not None,
                }
            pred = (
                predict(r, "both", models[held])["probabilities"]
                if models[held] is not None
                else dict.fromkeys(("sag", "pike", "straight"))
            )
            normal = r["reference_single"]
            result = {
                k: r[k]
                for k in (
                    "person",
                    "panel",
                    "clip",
                    "frames",
                    "label",
                    "duration_seconds",
                    "previous_ucf_scene",
                )
            }
            result.update(
                measured=r["both"] is not None, probabilities=pred, single=normal
            )
            for cutoff in (0.80, 0.90):
                extra = (
                    pred["sag"] is not None and max(pred["sag"], pred["pike"]) >= cutoff
                )
                result[f"both/{cutoff:.2f}"] = "fail" if extra else normal
            found.append(result)
        records[name] = found
        distinct = [r for r in found if not r["previous_ucf_scene"]]
        table = {
            k: summarize(
                [
                    (LABEL[r["label"]], r[k], r["duration_seconds"], r["person"])
                    for r in distinct
                ]
            )
            for k in ("single", "both/0.80", "both/0.90")
        }
        tables[name] = {
            "measured": sum(r["measured"] for r in distinct),
            "scores": table,
        }
        print(
            name,
            tables[name]["measured"],
            [
                (
                    k,
                    t["macro_f1"],
                    t["wrong_pass"],
                    t["false_positive"],
                    t["rejected_known"],
                )
                for k, t in table.items()
            ],
        )
    bounds = {
        k: cutoff_ceiling(
            [{**r, "candidate": r[k]["probabilities"]} for r in old["mendeley"]],
            "candidate",
        )
        for k in ("xy", "xyz")
    }
    floor.write_json(
        out,
        dict(
            plan_sha256=floor.sha256(PLAN),
            prior_sha256=floor.sha256(PRIOR),
            folds=folds,
            tables=tables,
            rows=records,
            single_side_retrospective_bounds=bounds,
        ),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    if a.out.exists():
        raise FileExistsError(a.out)
    run(a.out)
