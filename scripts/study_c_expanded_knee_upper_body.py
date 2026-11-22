"""Measure whether upper-body shift helps localize signed knee errors across real phone users."""

import argparse
from pathlib import Path
import numpy as np

from fetch_c_external_motion import EVIDENCE
from study_c_capital_cross_ankle import recordings
from study_c_dual_squat import DIMS, camera
from study_c_expanded_camera_knees import additional
from study_c_frontal_knee_alignment import RULES
from study_c_paired_leg_training import score
from study_c_profile_knee_transfer import pixel_joints
from study_c_side_pushups import ROOT, load_config, read, sha256, write_json
from study_c_signed_knee_state import (
    balanced_samples,
    decide,
    fit_classifiers,
    observations,
    probabilities,
    reflect,
)
from study_c_temporal_optical_knees import signed_comparison

PLAN = ROOT / "configs/c_expanded_knee_upper_body.json"
JOINTS = (5, 6, 11, 12, 13, 14, 15, 16)


def reflect_extended(values):
    if values.ndim != 2 or values.shape[1] != 60:
        raise ValueError("Expected fifty signed and ten invariant observations")
    return np.column_stack((-values[:, :50], values[:, 50:]))


def contextual(x, points):
    xy, good = pixel_joints(points, DIMS[-1], False)
    xy = np.where(good[:, :, None], xy, np.nan)
    left, right = xy[:, ::2], xy[:, 1::2]
    widths = left - right
    scale = np.linalg.norm(widths[:, 0], axis=1)
    scale = np.where(scale >= 8, scale, np.nan)
    axis = widths[:, 0] / scale[:, None]
    middle = (left + right) / 2
    shoulder = axis[:, 1]

    def residual(j):
        return (
            widths[:, j, 1] - np.sum(widths[:, j] * axis, axis=1) * axis[:, 1]
        ) / scale

    def shift(a, b):
        return np.sum((middle[:, a] - middle[:, b]) * axis, axis=1) / scale

    signals = np.column_stack(
        (shoulder, residual(1), residual(2), shift(0, 1), shift(1, 3))
    )
    n = max(1, int(np.ceil(len(x) / 8)))
    first, last = signals[:n], signals[-n:]
    first = first[np.isfinite(first).all(axis=1)]
    last = last[np.isfinite(last).all(axis=1)]
    if not len(first) or not len(last) or len(first) + len(last) < n:
        return np.full((len(x), 60), np.nan)
    center = np.median(np.vstack((first, last)), axis=0)
    return np.column_stack((x[:, :40], signals, signals - center, x[:, 40:]))


def run(cache, extension, phones, out):
    rules = load_config(RULES).rules
    views = {}
    for who, sec, _, cameras, _ in recordings(extension, phones):
        views["earlier", who] = camera(cameras["front"][0], who, sec, joints=JOINTS)
    old = [
        r for r in observations(extension, phones, rules) if r["source"] == "Capital"
    ]
    for r in old:
        r["cohort"] = "Capital/earlier"
    for name, suffix in (
        ("new", "phone_sources"),
        ("late", "phones"),
        ("additional", "phones"),
    ):
        manifest = read(EVIDENCE / f"capital_{name}_{suffix}.json")
        for who, meta in manifest["members"].items():
            path = cache / meta["member"]
            if sha256(path) != meta["sha256"]:
                raise ValueError("Front phone content changed")
            views[name, who] = camera(
                path, who, manifest.get("seconds", 30), joints=JOINTS
            )
    rows = old + additional(cache, rules)
    original = read(EVIDENCE / "expanded_camera_knees.json")
    locked = {
        (r["person"], *r["frames"]): r["reference"]
        for r in original["rows"]
        if r["source"] == "Capital"
    }
    for r in rows:
        a, b = r["frames"]
        if locked.pop((r["person"], a, b)) != r["reference"]:
            raise ValueError("Optical case changed")
        who = r["person"].split("/")[1]
        raw = views[r["cohort"].split("/")[1], who][a : b + 1]
        r["upper"] = contextual(r["x"], raw)
    if locked:
        raise ValueError("Missing registered front phones")
    output, folds = [], {}
    for who in sorted({r["person"] for r in rows}):
        training = [r for r in rows if r["person"] != who]
        folds[who], models = {}, {}
        for method, mirror in (("x", reflect), ("upper", reflect_extended)):
            x, y, w, folds[who][method] = balanced_samples(
                [{**r, "x": r[method]} for r in training], mirror
            )
            models[method] = fit_classifiers(x, y, w, ("fourier",))["fourier"]
        for r in (v for v in rows if v["person"] == who):
            row = {k: r[k] for k in ("person", "cohort", "reference", "frames")}
            row["methods"] = {}
            for method, mirror in (("x", reflect), ("upper", reflect_extended)):
                probs = probabilities(models[method], r[method], mirror)
                for cutoff in (0.60, 0.80):
                    decision = decide(probs, r["time"], cutoff, rules)
                    row["methods"][f"{method}/{cutoff:.2f}"] = {
                        **decision,
                        **signed_comparison(decision, r["ref_mask"], r["time"], rules),
                    }
            output.append(row)
    groups = {"all": output}
    for name in ("cohort", "person"):
        for k in {r[name] for r in output}:
            groups[k] = [r for r in output if r[name] == k]
    tables = {}
    for k, g in groups.items():
        measured = [{**r, **r["methods"]} for r in g]
        tables[k] = {method: score(measured, method) for method in g[0]["methods"]}
        for method, t in tables[k].items():
            t["confirmed_sustained_errors"] = sum(
                r["reference"] == "fail"
                and r[method]["decision"] == "fail"
                and r[method]["sustained_same_side"]
                for r in measured
            )
    write_json(
        out, dict(plan_sha256=sha256(PLAN), folds=folds, rows=output, tables=tables)
    )
    for k, t in tables["all"].items():
        print(
            k,
            t["macro_f1"],
            t["false_positive"],
            t["wrong_pass"],
            t["rejected_known"],
            t["same_side_frames"],
            t["native_reference_active_camera_frames"],
            t["confirmed_sustained_errors"],
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("cache", "previous-optical", "previous-phones", "out"):
        p.add_argument("--" + name, type=Path, required=True)
    a = p.parse_args()
    if a.out.exists():
        raise FileExistsError(a.out)
    run(a.cache, a.previous_optical, a.previous_phones, a.out)
