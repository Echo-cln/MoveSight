"""Compare posture at the same shoulder elevations in descent and ascent, with relative depth."""

import argparse
from collections import Counter
from itertools import pairwise
from pathlib import Path

import numpy as np
from capture_c_floor_contours import all_segments
from capture_c_floor_relative_depth import (
    external_identity,
    external_inputs,
    load_depths,
)
from report_c_effectiveness import subject_interval, summarize
from study_c_external_floor_panels import EVIDENCE, LABEL, floor
from study_c_floor_bilateral_depth import PRIOR
from study_c_floor_relative_depth import SUBTYPES, fit, geometry, predict
from study_c_upper_arm import CONFIG

PLAN = floor.ROOT / "configs/c_floor_matched_depth.json"
METHODS = {
    "dynamic": ("dynamic", False),
    "static": ("static", False),
    "dynamic_fourier": ("dynamic", True),
}


def support_coordinates(xyz):
    """Express posture in a vertical plane through wrist and ankle in camera coordinates."""
    wrist, _shoulder, _hip, ankle = xyz
    axis = ankle - wrist
    horizontal = axis[[0, 2]]
    length = np.linalg.norm(axis)
    span = np.linalg.norm(horizontal)
    trunk = geometry(xyz[1:])
    if span < 40 or span <= abs(axis[1]) or trunk is None:
        return None
    # Image y is downward. These two orthogonal axes follow the supports and point up.
    direction = horizontal / span
    progression = (xyz[1:3] - wrist)[:, [0, 2]] @ direction
    vertical = (xyz[1:3] - wrist)[:, 1]
    heights = (progression * axis[1] - vertical * span) / length**2
    positions = (progression * span + vertical * axis[1]) / length**2
    return np.r_[heights, positions, trunk]


def at_height(indices, times, values, level):
    for i, j in pairwise(indices):
        lo, hi = values[i, 0], values[j, 0]
        if abs(times[j] - times[i]) <= 135 and lo <= level <= hi and hi > lo:
            f = (level - lo) / (hi - lo)
            return values[i, 1:] + f * (values[j, 1:] - values[i, 1:])
    return None


def paired(times, values, turn):
    times = np.asarray(times)
    if len(times) != len(values) or not len(times) or (np.diff(times) <= 0).any():
        raise ValueError("Native frame times must increase")
    ids = np.array([i for i, v in enumerate(values) if v is not None], dtype=int)
    detail = {"observed": len(ids), "total": len(times), "matched_levels": 0}
    if (
        turn is None
        or len(ids) < 0.75 * len(times)
        or np.diff(np.r_[times[0], times[ids], times[-1]]).max() > 200
    ):
        return None, None, {**detail, "reason": "temporal_support"}
    y = np.array([v if v is not None else [np.nan] * 8 for v in values])
    groups = (
        ids[abs(times[ids] - turn) <= 100],
        ids[times[ids] <= times[0] + 150],
        ids[times[ids] >= times[-1] - 150],
    )
    if any(not len(group) for group in groups):
        return None, None, {**detail, "reason": "endpoint_or_turn"}
    low, first, last = [float(np.median(y[g, 0])) for g in groups]
    high = min(first, last)
    detail["shoulder_heights"] = [first, low, last]
    if high - low < 0.04:
        return None, None, {**detail, "reason": "excursion"}
    down = ids[times[ids] <= turn][::-1]
    up = ids[times[ids] >= turn]
    means, changes = [], []
    for fraction in (0.25, 0.5, 0.75):
        level = low + fraction * (high - low)
        a, b = (at_height(phase, times, y, level) for phase in (down, up))
        if a is None or b is None:
            return None, None, {**detail, "reason": "unpaired_crossing"}
        detail["matched_levels"] += 1
        means.extend((a + b) / 2)
        changes.extend(b - a)
    static = np.r_[means, low, high]
    return static, np.r_[static, changes], {**detail, "reason": None}


def extract(key, clip, frames, depths, rules):
    side, turning, tracks = floor.side_and_turn(frames, clip, rules)
    ids = [j + side for j in (15, 11, 23, 27)]
    turn = None
    values = []
    for f, points in zip(frames, tracks, strict=True):
        timestamp, z = depths[key, f[0]]
        if timestamp != f[1]:
            raise ValueError("Depth/frame clock differs")
        if f[0] == turning:
            turn = timestamp
        if not all(
            j in points
            and j in z
            and 0 <= points[j][0] <= 1
            and 0 <= points[j][1] <= 1
            and points[j][2] >= 0.60
            and points[j][3] >= 0.50
            for j in ids
        ):
            values.append(None)
            continue
        xyz = np.array([[points[j][0] * f[2], points[j][1] * f[3], z[j]] for j in ids])
        values.append(support_coordinates(xyz))
    a, b, info = paired([f[1] for f in frames], values, turn)
    return {"static": a, "dynamic": b, "measurement": {**info, "turn_frame": turning}}


def dataset(name, previous, measure=extract):
    if name == "mendeley":
        tracks = all_segments()
        depths = load_depths(EVIDENCE / "floor_relative_depths.jsonl.gz")
    else:
        review, pose = (
            EVIDENCE / (name + s)
            for s in ("_blind_review.json", "_external_poses.jsonl.gz")
        )
        tracks = external_inputs(review, pose)
        depths = load_depths(
            EVIDENCE / (name + "_relative_depths.jsonl.gz"),
            external_identity(review, pose),
        )
    frozen = {(r["clip"], *r["frames"]): r for r in previous}
    if len(frozen) != len(previous):
        raise ValueError("Duplicate registered repetition")
    rules = floor.load_config(CONFIG).rules
    rows = []
    for _, key, clip, frames, person in tracks:
        ref = frozen.pop((key, frames[0][0], frames[-1][0]))
        if person != ref["person"]:
            raise ValueError("Subject differs from frozen fold")
        rows.append(
            {
                **{
                    k: ref[k]
                    for k in (
                        "clip",
                        "frames",
                        "person",
                        "label",
                        "duration_seconds",
                        "held_18",
                    )
                },
                "previous_ucf_scene": ref.get("previous_ucf_scene"),
                "single": ref["xyz"]["decisions"]["add/0.80"],
                **measure(key, clip, frames, depths, rules),
            }
        )
    if frozen:
        raise ValueError("Missing registered repetitions")
    return rows


def run(out):
    old = floor.read(PRIOR)["rows"]
    training = dataset("mendeley", old["mendeley"])
    models, folds, tables, records = {}, {}, {}, {}
    for name in ("mendeley", "ucf", "hmdb"):
        rows = training if name == "mendeley" else dataset(name, old[name])
        found = []
        for r in rows:
            held = r["person"] if name == "mendeley" else None
            if held not in models:
                donors = [d for d in training if d["person"] != held]
                groups = {
                    c: sorted(
                        {
                            d["person"]
                            for d in donors
                            if d["label"] == c and d["dynamic"] is not None
                        }
                    )
                    for c in sorted(SUBTYPES)
                }
                folds[held or "all_training_people"] = groups
                models[held] = (
                    {
                        k: fit(donors, field, fourier=kernel)
                        for k, (field, kernel) in METHODS.items()
                    }
                    if all(groups.values())
                    else {}
                )
            rec = {k: v for k, v in r.items() if k not in ("static", "dynamic")}
            rec["probabilities"] = {}
            for k, (field, _) in METHODS.items():
                prob = (
                    predict(r, field, models[held][k])["probabilities"]
                    if k in models[held]
                    else dict.fromkeys(sorted(SUBTYPES))
                )
                rec["probabilities"][k] = prob
                alert = (
                    prob["sag"] is not None and max(prob["sag"], prob["pike"]) >= 0.80
                )
                rec[k] = "fail" if alert else r["single"]
            found.append(rec)
        records[name] = found
        kept = [r for r in found if not r["previous_ucf_scene"]]
        tables[name] = {}
        for k in ("single", *METHODS):
            measures = [
                (LABEL[r["label"]], r[k], r["duration_seconds"], r["person"])
                for r in kept
            ]
            t = summarize(measures)
            tables[name][k] = {
                **t,
                "interval": subject_interval(measures) if name == "mendeley" else None,
            }
        print(
            name,
            Counter(r["measurement"]["reason"] for r in kept),
            {
                k: (
                    v["macro_f1"],
                    v["false_positive"],
                    v["wrong_pass"],
                    v["rejected_known"],
                )
                for k, v in tables[name].items()
            },
            flush=True,
        )
    floor.write_json(
        out,
        {
            "plan_sha256": floor.sha256(PLAN),
            "prior_sha256": floor.sha256(PRIOR),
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
