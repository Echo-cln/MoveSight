"""Evaluate frozen front-camera classifiers when the same depth-camera subject switches optical side."""

import argparse
import json
from collections import Counter
from pathlib import Path

import numpy as np
from c_squat_optical_pelvis import capture_reference, pelvis_gaps
from compare_c_optical_knees import SIDES
from fetch_c_external_motion import EVIDENCE
from study_c_expanded_camera_knees import additional
from study_c_frontal_knee_alignment import RULES
from study_c_frontal_rgb import EVIDENCE as CAMERA
from study_c_knee_cycle_limits import limits, peak, predict
from study_c_knee_matched_controls import (
    fit_excluding,
    scores_for,
    source_id,
    training_matches,
)
from study_c_paired_leg_training import score
from study_c_profile_knee_transfer import NATIVE, clock, screen
from study_c_projected_knee_motion import design
from study_c_rotation_order import knee_gap, legs, sources
from study_c_side_pushups import ROOT, load_config, read, sha256, write_json
from study_c_signed_knee_state import decide, observations
from study_c_temporal_optical_knees import signed_comparison

PLAN = ROOT / "configs/c_knee_opposite_sides_transfer.json"
REFERENCE = EVIDENCE / "pelvis_knee_transfer/optical.jsonl"
RGB_SCORES = EVIDENCE / "knee_prior_score_limits.json"


def align_heights(camera_height, optical_height):
    # Pick the clock using only gross vertical motion, before examining knee states.
    camera_at = np.floor(np.arange(len(camera_height)) * (100 / 30) + 0.5).astype(int)
    scores, counts = {}, []
    for lag in range(-50, 51):
        index = camera_at + lag
        valid = np.flatnonzero(
            (index >= 0) & (index < len(optical_height)) & np.isfinite(camera_height)
        )
        valid = valid[np.isfinite(optical_height[index[valid]])]
        counts.append(len(valid))
        if (
            len(valid) < 12
            or len(valid) < 0.75 * len(camera_height)
            or len(valid) / 30 < 0.75 * len(optical_height) / 100
        ):
            continue
        a, b = camera_height[valid], optical_height[index[valid]]
        if min(np.std(a), np.std(b)) <= 1e-9:
            continue
        scores[lag] = float(np.corrcoef(a, b)[0, 1])
    best = max(scores, key=scores.get) if scores else None
    maximum = scores.get(best)
    possible = [
        k
        for k, v in scores.items()
        if maximum >= 0.90 and v >= max(0.90, maximum - 0.01)
    ]
    accepted = bool(possible and min(possible) > -50 and max(possible) < 50)
    return camera_at, {
        "accepted": accepted,
        "best_lag_100hz": best,
        "best_correlation": maximum,
        "candidate_lags_100hz": possible,
        "coverage_eligible_lags": len(scores),
        "coverage_at_all_lags": {
            "first_lag_100hz": -50,
            "last_lag_100hz": 50,
            "camera_total_at_30hz": len(camera_height),
            "optical_total_at_100hz": len(optical_height),
            "paired_samples": counts,
            "camera_fraction": [n / len(camera_height) for n in counts],
            "optical_duration_fraction": [
                n * 100 / (30 * len(optical_height)) for n in counts
            ],
        },
    }


def consistent_mask(camera_at, qa, native_mask):
    if not qa["accepted"]:
        return np.zeros(len(camera_at), dtype=int)
    index = camera_at[None, :] + np.array(qa["candidate_lags_100hz"])[:, None]
    common = np.all((index >= 0) & (index < len(native_mask)), axis=0)
    annotations = native_mask[np.clip(index, 0, len(native_mask) - 1)]
    return np.where(
        common & (annotations == annotations[0]).all(axis=0), annotations[0], 0
    )


def ui_trials(rules):
    native = {(r["form"], r["person"], r["rep"]): r for r in read(NATIVE)["rows"]}
    optical_rows = [
        json.loads(line) for line in REFERENCE.read_text(encoding="utf8").splitlines()
    ]
    previous = {tuple(r["trial"]): r for r in optical_rows if r["source"] == "UI-PRMD"}
    for panel in ("reviewed", "confirmation"):
        order = read(CAMERA / f"ui_{panel}.json")["selection"]["chosen"]
        for key, files in sorted(sources(panel, False, False).items()):
            meta, old = native.pop(key), previous.pop(key)
            if (
                meta["source_sha256"] != [sha256(f) for f in files]
                or meta["panel"] != panel
                or old["sha256"] != meta["source_sha256"][2]
            ):
                raise ValueError("Paired Kinect/Vicon source changed")
            pos, rot = (np.loadtxt(f, delimiter=",") for f in files[:2])
            kin = legs(pos, rot, order)
            xy = kin[:, :, :2] * [10, -10]
            t = clock(0, len(kin) - 1)
            x = design(xy)
            markers = np.loadtxt(files[2], delimiter=",").reshape(-1, 39, 3)
            markers[(markers == 0).all(axis=2)] = np.nan
            indices = np.asarray(SIDES).T - 1
            pelvis = markers[:, indices[:2].ravel()]
            ankle = markers[:, indices[3]]
            signals, _ = pelvis_gaps(pelvis, markers[:, indices[2]], ankle, 2)
            ref, mask, _ = capture_reference(signals, 0, len(markers) - 1, 100, rules)
            if ref["anatomical"] != old["anatomical"]:
                raise ValueError(
                    "Previously published signed optical references changed"
                )
            cam_height = (kin[:, :2, 1] - kin[:, 4:, 1]).mean(axis=1)
            opt_height = pelvis[:, :, 2].mean(axis=1) - ankle[:, :, 2].mean(axis=1)
            idx, qa = align_heights(cam_height, opt_height)
            robust = consistent_mask(idx, qa, mask)
            normal_native = (
                np.maximum(abs(signals["bell"]), abs(signals["harrington"]))
                <= rules.squat_symmetry_pass_max_deg
            )
            low = consistent_mask(idx, qa, normal_native.astype(int))
            target = np.where(robust != 0, robust, np.where(low == 1, 0.0, np.nan))
            optics = ref["anatomical"]["agreement"]
            if optics["verdict"] == "unknown":
                target[:] = np.nan
            meta_row = {
                "trial": list(key),
                "person": "UI-PRMD/" + key[1],
                "reference": optics["verdict"],
                "source_sha256": meta["source_sha256"],
                "frames": [0, len(kin) - 1],
                "vicon_frames": len(markers),
                "vicon_windows": optics["windows"],
                "clock": qa,
            }
            yield (
                meta_row,
                {
                    "x": x,
                    "time": t,
                    "ref_mask": robust,
                    "y": target,
                    "depth_gap": knee_gap(kin),
                },
            )
    if previous or native:
        raise ValueError("Unscored paired trial")


def run(cache, optical, phones, out):
    rules = load_config(RULES).rules
    training = observations(optical, phones, rules) + additional(cache, rules)
    features = {source_id(r): r for r in training}
    people = sorted({r["person"] for r in training})
    if len(features) != len(training) or any(p.startswith("UI-PRMD/") for p in people):
        raise ValueError("Transfer people leaked into the RGB training panel")
    pairs, _ = training_matches(training)
    models = fit_excluding((), training, pairs, features, ("matched", "mixed"))
    held = read(RGB_SCORES)["rows"]
    if {source_id(r) for r in held} != features.keys():
        raise ValueError("Previously scored camera panel changed")
    calib = limits(
        [
            {"person": r["person"], "peak": r["peaks"]["mixed"]["value"]}
            for r in held
            if r["reference"] == "pass" and r["peaks"]["mixed"]["value"] is not None
        ]
    )
    data = []
    for row, observation in ui_trials(rules):
        estimated = {}
        t = observation["time"]
        for name, model in models.items():
            probs = scores_for(model, observation)
            estimated[name] = decide(probs, t, 0.60, rules)
            if name == "mixed":
                estimated["mixed_calibrated"] = predict(
                    probs, t, peak(probs, t), calib, rules
                )
        estimated["native_depth_3d"] = screen(observation["depth_gap"], t, rules)
        methods = {
            k: {**v, **signed_comparison(v, observation["ref_mask"], t, rules)}
            for k, v in estimated.items()
        }
        data.append({**row, "methods": methods})
    groups = {"all": data}
    for p in sorted({r["person"] for r in data}):
        groups[p] = [r for r in data if r["person"] == p]
    tables = {}
    for g, rows in groups.items():
        merged = [{**r, **r["methods"]} for r in rows]
        tables[g] = {m: score(merged, m) for m in data[0]["methods"]}
    cases = []
    for r in data:
        if r["person"] == "UI-PRMD/s04" and r["reference"] == "fail":
            direction = {v["side"] for v in r["vicon_windows"]}
            if len(direction) != 1:
                raise ValueError("Target is not unidirectional")
            side = direction.pop()
            cases.append(
                {
                    "trial": r["trial"],
                    "vicon_side": side,
                    "clock": r["clock"],
                    "methods": {
                        m: {
                            "verdict": v["decision"],
                            "claimed_sides": sorted(
                                {w["more_flexed"] for w in v["windows_ms"]}
                            ),
                            "sustained_at_every_allowed_offset": v[
                                "sustained_same_side"
                            ],
                        }
                        for m, v in r["methods"].items()
                    },
                }
            )
    if {r["vicon_side"] for r in cases} != {"left", "right"}:
        raise ValueError("Targeted opposite-side subgroup changed")
    print(
        "clock",
        Counter(r["clock"]["accepted"] for r in data),
        "all",
        {
            m: (v["macro_f1"], v["confusion"], v["sustained_same_side"])
            for m, v in tables["all"].items()
        },
    )
    print("s04", [(r["vicon_side"], r["methods"]) for r in cases])
    write_json(
        out,
        {
            "plan_sha256": sha256(PLAN),
            "source_bytes_added": 0,
            "rgb_training_people": people,
            "clock_contract": "Independent Kinect 30 Hz and Vicon 100 Hz. Trial pairing uses original source IDs. Robust localization requires the same side at every plausible gross-height clock.",
            "references_sha256": sha256(REFERENCE),
            "rgb_scores_sha256": sha256(RGB_SCORES),
            "mixed_calibration": calib,
            "target_opposite_side_repetitions": cases,
            "tables": tables,
            "rows": data,
        },
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for k in ("cache", "previous-optical", "previous-phones", "out"):
        p.add_argument("--" + k, type=Path, required=True)
    a = p.parse_args()
    if a.out.exists():
        raise FileExistsError(a.out)
    run(a.cache, a.previous_optical, a.previous_phones, a.out)
