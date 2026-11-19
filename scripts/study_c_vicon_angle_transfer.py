"""Calibrate per-leg angles on additional measured bodies and evaluate the original real RGB windows."""

import argparse
from pathlib import Path

import numpy as np
from compare_c_optical_knees import SIDES, knee_flexion
from study_c_continuous_leg_optics import (
    error_mean,
    frontal_features,
    frontal_trials,
    ridge_fit,
    smooth_supported,
)
from study_c_rotation_order import sources
from study_c_side_pushups import ROOT, load_config, sha256, write_json
from study_c_signed_knee_gap import summary, timed_row

PLAN = ROOT / "configs/c_vicon_angle_transfer.json"


def projected_input(path):
    original = np.loadtxt(path, delimiter=",").reshape(-1, 39, 3)
    target = np.column_stack([180 - knee_flexion(original, ids) for ids in SIDES])
    marks = np.where(np.any(original != 0, axis=2)[:, :, None], original, np.nan)
    front, back, knee, ankle = (marks[:, [s[j] - 1 for s in SIDES]] for j in range(4))
    hip = (front + back) / 2
    xyz = np.concatenate((hip, knee, ankle), axis=1)
    edge = max(3, int(np.ceil(0.2 * len(xyz))))
    standing = np.concatenate((xyz[:edge], xyz[-edge:]))
    usable = np.isfinite(standing).all(axis=(1, 2))
    empty = np.full((len(xyz), 2, 10), np.nan)
    if usable.sum() < edge:
        return empty, target, "missing_bilateral_stance"
    standing = standing[usable]
    lateral = np.mean(standing[:, 0, :2] - standing[:, 1, :2], axis=0)
    height = float(np.median(standing[:, :2, 2] - standing[:, 4:, 2]))
    length = np.linalg.norm(lateral)
    if height <= 0 or length <= 0.02 * height:
        return empty, target, "unresolved_frontal_calibration"
    unit = lateral / length
    xy = np.stack((xyz[:, :, :2] @ unit, -xyz[:, :, 2]), axis=2) * 450 / height
    valid = np.isfinite(xy).all(axis=2)
    return frontal_features(xy, valid), target, None


def run(out):
    if out.exists():
        raise FileExistsError(out)
    rules = load_config(ROOT / "configs/experimental_shoulder_travel.json").rules
    tests, _ = frontal_trials(rules)
    camera = [r for r in tests if "rgb" in r["sources"]]
    ui = []
    ledger = []
    seen = set()
    for panel in ("reviewed", "confirmation"):
        for (form, person, rep), paths in sorted(sources(panel, False, False).items()):
            key = (form, person, rep)
            if key in seen:
                raise ValueError("Repeated optical training episode")
            seen.add(key)
            x, y, reason = projected_input(paths[2])
            ui.append(("ui/" + person, x, y[:, :, None]))
            ok = np.isfinite(x).all(axis=2) & np.isfinite(y)
            ledger.append(
                {
                    "panel": panel,
                    "person": person,
                    "form": form,
                    "rep": rep,
                    "sha256": sha256(paths[2]),
                    "native_frames": len(x),
                    "usable_leg_observations": int(ok.sum()),
                    "reason": reason,
                }
            )
    if len(ledger) != 76:
        raise ValueError("The registered 76 Vicon trials were required")
    results = {}
    for combined in (False, True):
        folds = {}
        rows = []
        for g in sorted({r["person"] for r in camera}):
            own = [
                ("rgb/" + r["person"], r["sources"]["rgb"], r["target"][:, :, None])
                for r in camera
                if r["person"] != g
            ]
            predict, folds[g] = ridge_fit(ui + own if combined else ui, True)
            if "rgb/" + g in folds[g]:
                raise ValueError("Held RGB identity in training")
            for r in (r for r in camera if r["person"] == g):
                pred = smooth_supported(predict(r["sources"]["rgb"])[:, :, 0])
                gap = pred[:, 0] - pred[:, 1]
                row = timed_row(r, gap, rules)
                row["leg_mae_deg"] = [
                    error_mean(pred[:, j], r["target"][:, j]) for j in (0, 1)
                ]
                row["signed_gap_mae_deg"] = error_mean(
                    gap, r["target"][:, 0] - r["target"][:, 1]
                )
                rows.append(row)
        name = "vicon_and_other_rgb" if combined else "vicon_only"
        scored = summary(rows)
        results[name] = {"training_leg_observations": folds, **scored}
        print(
            name,
            scored["metrics"]["macro_f1"],
            scored["metrics"]["confusion"],
            scored["localized_error_reps"],
        )
    write_json(
        out,
        {"plan_sha256": sha256(PLAN), "training_episodes": ledger, "methods": results},
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    run(p.parse_args().out)
