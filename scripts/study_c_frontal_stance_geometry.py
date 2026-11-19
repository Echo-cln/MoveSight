"""Use bilateral hip/foot geometry and assess false corrections on other phones."""

import argparse
from collections import defaultdict
from pathlib import Path

import numpy as np
from capture_c_frontal_rgb import IMAGE_SIZE
from report_c_effectiveness import summarize
from study_c_continuous_leg_optics import (
    EVIDENCE,
    frontal_features,
    frontal_trials,
    ridge_fit,
    smooth_supported,
    typical_length,
)
from study_c_flip_symmetry import fuse
from study_c_frontal_knee_alignment import RULES, leg_gap, localized, summarize_local
from study_c_frontal_rgb import EVIDENCE as CAMERA
from study_c_frontal_rgb import load_capture
from study_c_grouped_symmetry import capital_trials
from study_c_side_pushups import ROOT, load_config, read, sha256, write_json
from study_c_signed_knee_gap import verdict

PLAN = ROOT / "configs/c_frontal_stance_geometry.json"


def stance_inputs(xy, valid):
    """Measure the whole pelvis and knees relative to the observed feet."""
    points = np.where(valid[:, :, None], xy, np.nan)
    n = len(points)
    edge = max(3, int(np.ceil(0.2 * n)))
    ankle_vector = points[:, 4] - points[:, 5]
    edges = [
        v[np.isfinite(v).all(axis=1)]
        for v in (ankle_vector[:edge], ankle_vector[-edge:])
    ]
    empty = np.full((n, 24), np.nan)
    if any(len(v) < max(3, 0.75 * edge) for v in edges):
        return empty
    lateral = np.median(np.concatenate(edges), axis=0)
    width = np.linalg.norm(lateral)
    if not np.isfinite(width) or width < 5 or abs(lateral[0]) < 5:
        return empty
    lateral /= width
    up = np.array([lateral[1], -lateral[0]])
    if up[1] > 0:
        up = -up
    chords = np.linalg.norm(points[:, :2] - points[:, 4:], axis=2)
    scale = np.mean([typical_length(chords[:, j]) for j in (0, 1)])
    if not np.isfinite(scale):
        return empty
    horizontal = (points @ lateral) / scale
    vertical = (points @ up) / scale
    foot_center = horizontal[:, 4:].mean(axis=1)
    signed = np.column_stack(
        (
            vertical[:, 0] - vertical[:, 1],
            vertical[:, 2] - vertical[:, 3],
            vertical[:, 4] - vertical[:, 5],
            horizontal[:, :2].mean(axis=1) - foot_center,
            horizontal[:, 2:4].mean(axis=1) - foot_center,
            (chords[:, 0] - chords[:, 1]) / scale,
        )
    )
    context = np.column_stack(
        (
            (vertical[:, :2] - vertical[:, 4:]).mean(axis=1) - 1,
            horizontal[:, 0] - horizontal[:, 1],
            horizontal[:, 4] - horizontal[:, 5],
        )
    )
    return np.column_stack(
        (signed, (signed[:, :, None] * context[:, None, :]).reshape(n, -1))
    )


def camera_inputs(xy, valid):
    return {"legs": frontal_features(xy, valid), "stance": stance_inputs(xy, valid)}


def attach_views(trials, rules):
    orig = CAMERA / "frontal_poses.jsonl.gz"
    flip = EVIDENCE / "front_mirror.jsonl.gz"
    prior = read(EVIDENCE / "mirror_results.json")
    if (sha256(orig), sha256(flip)) != (prior["original_sha"], prior["mirrored_sha"]):
        raise ValueError("Source detection stream changed")
    actual, mirrored = load_capture(orig), load_capture(flip, mirror=True)
    for r in trials:
        first, last = r["frames"]
        a, b = [
            np.stack([v[r["recording"]][i] for i in range(first, last + 1)])
            for v in (actual, mirrored)
        ]
        joined, _ = fuse(a, b)
        valid = (joined[:, :, 3] >= rules.min_visibility) & (
            joined[:, :, 4] >= rules.min_presence
        )
        valid &= ((joined[:, :, :2] >= 0) & (joined[:, :, :2] <= 1)).all(axis=2)
        r["original"] = camera_inputs(r["image"], r["image_observed"])
        r["fused"] = camera_inputs(joined[:, :, :2] * IMAGE_SIZE, valid)
    return {"original_sha256": sha256(orig), "mirror_sha256": sha256(flip)}


def train(rows, view, method):
    chunks = []
    for r in rows:
        x = r[view][method]
        if method == "stance":
            y = r["target"][:, 0] - r["target"][:, 1]
            chunks.append((r["person"], np.vstack((x, -x)), np.r_[y, -y][:, None]))
        else:
            chunks.append((r["person"], x, r["target"][:, :, None]))
    return ridge_fit(chunks, method == "legs")


def signal(model, method, features):
    if method == "legs":
        return leg_gap(model, features)
    return smooth_supported(model(features))[:, 0]


def joined_optical_windows(rows):
    """Join only already qualified intervals contiguous on the original video clock."""
    events = []
    for r in sorted(rows, key=lambda v: (v["recording"], v["frames"][0])):
        for w in r["signed_optical_runs"]:
            start, _, end = [round(t * 30 / 1000) for t in w["ms"]]
            if not r["frames"][0] <= start <= end <= r["frames"][1]:
                raise ValueError("Optical interval outside the source repetition")
            previous = events[-1] if events else None
            if previous and (
                previous["recording"],
                previous["more_flexed"],
                previous["last_frame"] + 1,
            ) == (r["recording"], w["more_flexed"], start):
                previous["last_frame"] = end
                previous["repetitions"].append(r["frames"])
            else:
                events.append(
                    {
                        "recording": r["recording"],
                        "more_flexed": w["more_flexed"],
                        "first_frame": start,
                        "last_frame": end,
                        "repetitions": [r["frames"]],
                    }
                )
    return events


def external_phone(training, rules):
    models = {m: train(training, "original", m) for m in ("legs", "stance")}
    panels = defaultdict(list)
    for person, (first, last), raw, truth, _ in capital_trials():
        t = np.rint(np.arange(first, last + 1) * 1000 / 30).astype(int)
        inputs = camera_inputs(raw[:, :, :2], raw[:, :, 2] >= rules.min_visibility)
        for name, (model, _) in models.items():
            v = verdict(signal(model, name, inputs[name]), t, rules)
            panels[name].append(
                {
                    "person": person,
                    "frames": [first, last],
                    "truth": truth,
                    "decision": v,
                }
            )
    result = {}
    for name, rows in panels.items():
        result[name] = {
            "rows": rows,
            "training_counts": models[name][1],
            "metrics": summarize(
                [
                    (
                        r["truth"],
                        r["decision"],
                        (r["frames"][1] - r["frames"][0]) / 30,
                        r["person"],
                    )
                    for r in rows
                ]
            ),
        }
    return result


def run(out):
    if out.exists():
        raise FileExistsError(out)
    rules = load_config(RULES).rules
    trials, _ = frontal_trials(rules, retain_points=True)
    rgb = [r for r in trials if "rgb" in r["sources"]]
    captures = attach_views(rgb, rules)
    panels = defaultdict(list)
    folds = defaultdict(dict)
    for person in sorted({r["person"] for r in rgb}):
        training = [r for r in rgb if r["person"] != person]
        for view in ("original", "fused"):
            for kind in ("legs", "stance"):
                name = view + "_" + kind
                model, counts = train(training, view, kind)
                if person in counts:
                    raise ValueError("Query participant present in training")
                folds[name][person] = counts
                for r in (r for r in rgb if r["person"] == person):
                    delta = signal(model, kind, r[view][kind])
                    panels[name].append(localized(r, delta, rules))
    local = {name: summarize_local(rows) for name, rows in panels.items()}
    timing = EVIDENCE / "frontal_knee_alignment.json"
    if local["original_legs"] != read(timing)["rgb"]["methods"]["image_legs"]:
        raise ValueError("Per-leg baseline or signed timing changed")
    phone = external_phone(rgb, rules)
    write_json(
        out,
        {
            "plan_sha256": sha256(PLAN),
            "timing_sha256": sha256(timing),
            "detectors": captures,
            "training_observations": folds,
            "rehab_rgb": local,
            "joined_optical_windows": joined_optical_windows(panels["original_legs"]),
            "capital_phones": phone,
        },
    )
    for name, panel in {**local, **phone}.items():
        print(
            name,
            panel["metrics"]["macro_f1"],
            panel["metrics"]["confusion"],
            panel.get("same_side_overlap_reps"),
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", required=True, type=Path)
    run(p.parse_args().out)
