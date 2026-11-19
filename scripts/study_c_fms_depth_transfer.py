"""Apply an offset learned only from FMS expert keyframes to complete Capital phone repetitions."""

import argparse
from pathlib import Path

import numpy as np
from report_c_effectiveness import summarize
from study_c_continuous_leg_optics import (
    EVIDENCE,
    depth_trials,
    smooth_supported,
    temporal_support,
)
from study_c_side_camera_squat import WINDOWS, camera, source_files, supported_sizes
from study_c_side_pushups import ROOT, load_config, read, sha256, write_json
from study_c_thigh_transfer import consensus

PLAN = ROOT / "configs/c_fms_to_capital.json"


def heights(frames, side, size, rules):
    if side not in ("left_side", "right_side"):
        return np.full(len(frames), np.nan)
    near = int(side == "right_side")
    points = frames[:, [11 + near, 13 + near]]
    valid = np.isfinite(points).all(axis=(1, 2)) & (
        points[:, :, 2] >= rules.min_visibility
    ).all(axis=1)
    valid &= (points[:, :, :2] >= 0).all(axis=(1, 2)) & (points[:, :, :2] < size).all(
        axis=(1, 2)
    )
    delta = points[:, 1, :2] - points[:, 0, :2]
    length = np.linalg.norm(delta, axis=1)
    v = np.divide(
        delta[:, 1],
        length,
        out=np.full(len(frames), np.nan),
        where=valid & (length >= 5),
    )
    return smooth_supported(v[:, None])[:, 0]


def decide(v, t, offset):
    good, coverage, gap = temporal_support(v[:, None], t)
    if offset is None or coverage < 0.75 or gap is None or gap > 100:
        return "unknown"
    ids = np.flatnonzero(good & (v <= offset))
    runs = np.split(ids, np.flatnonzero(np.diff(ids) > 1) + 1)
    if any(len(r) and t[r[-1]] - t[r[0]] >= 100 for r in runs):
        return "pass"
    return "fail" if good.all() and (v > offset + 0.075).all() else "unknown"


def run(fit, out):
    if out.exists():
        raise FileExistsError(out)
    expert = read(fit)
    if set(expert["development_people"]) & set(expert["held_people"]) or any(
        p > "s10" for p in expert["development_people"]
    ):
        raise ValueError("Incorrect external development group")
    rules = load_config(ROOT / "configs/experimental_shoulder_travel.json").rules
    trials, sources = depth_trials(rules)
    rows = []
    for person, meta in sources.items():
        source, _ = source_files(person, False)
        raw = camera(source, person, WINDOWS[person])
        sizes, _ = supported_sizes(raw, rules)
        for r in (r for r in trials if r["person"] == person):
            a, b = r["frames"]
            predictions = {}
            for mode, side in (
                ("per_rep", r["per_rep_side"]),
                ("fixed_setup", meta["setup_side"]),
            ):
                features = [
                    heights(raw[a : b + 1], side, np.asarray(size), rules)
                    for size in sizes
                ]
                for method, offset in (
                    ("unchanged", 0.0),
                    ("external_offset", expert["calibrated_offset"]),
                ):
                    votes = [decide(v, r["t"], offset) for v in features]
                    predictions[mode + "_" + method] = (
                        consensus(votes) if votes else "unknown"
                    )
            rows.append(
                {
                    **{
                        k: r[k]
                        for k in (
                            "person",
                            "frames",
                            "optical_frames",
                            "truth",
                            "per_rep_side",
                            "fixed_setup_side",
                        )
                    },
                    "predictions": predictions,
                }
            )
    keys = rows[0]["predictions"]
    totals = {
        k: summarize(
            [
                (
                    r["truth"],
                    r["predictions"][k],
                    (r["frames"][1] - r["frames"][0]) / 30,
                    r["person"],
                )
                for r in rows
            ]
        )
        for k in keys
    }
    write_json(
        out,
        {
            "plan_sha256": sha256(PLAN),
            "expert_fit_sha256": sha256(fit),
            "offset": expert["calibrated_offset"],
            "training_people": expert["development_people"],
            "capital_inputs": sources,
            "metrics": totals,
            "rows": rows,
        },
    )
    for k, v in totals.items():
        print(k, v["macro_f1"], v["confusion"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fit", type=Path, default=EVIDENCE / "fms_expert_depth.json")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    run(args.fit, args.out)
