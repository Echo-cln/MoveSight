"""Fit camera-to-optical leg measurements without any frames from the query person."""

import argparse
from collections import Counter
from itertools import groupby
from pathlib import Path

import numpy as np
from capture_c_frontal_rgb import IMAGE_SIZE, SEG_SHA, segments
from compare_c_trunk_views import angles_3d, verify
from fetch_c_symmetry_floor import CACHE
from report_c_effectiveness import summarize
from screen_c_rehab_squat_references import load_recording
from study_c_frontal_rgb import EVIDENCE as CAM
from study_c_frontal_rgb import OPTICAL_IDS, load_capture
from study_c_rotation_order import band
from study_c_side_camera_squat import (
    WINDOWS,
    camera,
    facing,
    optical,
    source_files,
    supported_sizes,
)
from study_c_side_pushups import ROOT, load_config, read, sha256, write_json
from study_c_thigh_transfer import ANCHORS, consensus, optical_parallel

EVIDENCE = ROOT / "docs/C/evidence/effectiveness"
PLAN = ROOT / "configs/c_continuous_leg_optics.json"


def typical_length(lengths):
    """Use observed segment lengths from both ends of one repetition."""
    edge = max(3, int(np.ceil(0.2 * len(lengths))))
    parts = [v[np.isfinite(v)] for v in (lengths[:edge], lengths[-edge:])]
    if any(len(v) < max(3, 0.75 * edge) for v in parts):
        return np.nan
    values = np.concatenate(parts)
    reference = float(np.median(values))
    return reference if reference >= 5 else np.nan


def smooth_supported(values):
    """Median-filter each uninterrupted supported run, retaining every missing sample."""
    values = np.asarray(values, float)
    out = np.full_like(values, np.nan)
    good = np.isfinite(values).all(axis=1)
    for supported, rows in groupby(range(len(values)), key=lambda i: bool(good[i])):
        ids = list(rows)
        if supported:
            start, end = ids[0], ids[-1] + 1
            for i in ids:
                out[i] = np.median(values[max(start, i - 2) : min(end, i + 3)], axis=0)
    return out


def temporal_support(values, times):
    good = np.isfinite(values).all(axis=1)
    if not good.any():
        return good, 0.0, None
    longest = float(np.diff(np.r_[times[0], times[good], times[-1]]).max())
    return good, float(good.mean()), longest


def ridge_fit(training, quadratic):
    from sklearn.linear_model import Ridge
    from sklearn.preprocessing import PolynomialFeatures, StandardScaler

    chunks = []
    for person, x, y in training:
        xx = x.reshape(-1, x.shape[-1])
        yy = y.reshape(len(xx), -1)
        valid = np.isfinite(xx).all(axis=1) & np.isfinite(yy).all(axis=1)
        if valid.any():
            chunks.append((person, xx[valid], yy[valid]))
    counts = Counter()
    for g, x, _ in chunks:
        counts[g] += len(x)
    if not counts:
        raise ValueError("No paired measurements in a training fold")
    x = np.concatenate([c[1] for c in chunks])
    y = np.concatenate([c[2] for c in chunks])
    weights = np.concatenate([np.full(len(x), 1 / counts[g]) for g, x, _ in chunks])
    poly = PolynomialFeatures(2, include_bias=False) if quadratic else None
    if poly is not None:
        x = poly.fit_transform(x)
    scaler = StandardScaler().fit(x, sample_weight=weights)
    model = Ridge(alpha=0.01, solver="svd").fit(
        scaler.transform(x), y, sample_weight=weights
    )

    def predict(features):
        shape = features.shape
        x = features.reshape(-1, shape[-1])
        valid = np.isfinite(x).all(axis=1)
        pred = np.full((len(x), y.shape[1]), np.nan)
        if valid.any():
            data = x[valid] if poly is None else poly.transform(x[valid])
            pred[valid] = model.predict(scaler.transform(data)).reshape(valid.sum(), -1)
        return pred.reshape(*shape[:-1], y.shape[1])

    return predict, dict(sorted(counts.items()))


def frontal_features(xy, valid):
    data = np.where(valid[:, :, None], xy, np.nan)
    side_sign = np.sign(data[:, 0, 0] - data[:, 1, 0])
    side_sign[np.abs(data[:, 0, 0] - data[:, 1, 0]) < 5] = np.nan
    leg_inputs = []
    for side in (0, 1):
        hip, knee, ankle = (data[:, j + side] for j in (0, 2, 4))
        thigh = knee - hip
        shank = ankle - knee
        lt = np.linalg.norm(thigh, axis=1)
        ls = np.linalg.norm(shank, axis=1)
        t, s = typical_length(lt), typical_length(ls)
        handed = side_sign * (1 if side == 0 else -1)
        tx, ty = handed * thigh[:, 0] / t, thigh[:, 1] / t
        sx, sy = handed * shank[:, 0] / s, shank[:, 1] / s
        den = np.where((lt >= 5) & (ls >= 5), lt * ls, np.nan)
        bend = np.arccos(np.clip((thigh * shank).sum(axis=1) / den, -1, 1))
        f = np.stack(
            (
                tx,
                ty,
                sx,
                sy,
                lt / t,
                ls / s,
                np.arctan2(abs(tx), ty),
                np.arctan2(abs(sx), sy),
                bend,
                (ankle[:, 1] - hip[:, 1]) / (s + t),
            ),
            axis=1,
        )
        leg_inputs.append(f)
    return np.stack(leg_inputs, axis=1)


def frontal_trials(rules, *, retain_points=False):
    manifest = read(ROOT / "docs/C/evidence/v080/symmetry_sources.json")
    old = read(CAM / "frontal_results.json")
    rgb_path = CAM / "frontal_poses.jsonl.gz"
    if sha256(rgb_path) != old["detector_sha"]:
        raise ValueError("Published RGB pose fixture changed")
    captures = load_capture(rgb_path)
    initial = {
        (r["clip"], r["first"], r["last"]): r["reference"]["verdict"]
        for r in old["rows"]
    }
    inv = read(EVIDENCE / "rehab_optical_inventory.json")
    frozen = {
        (r["recording"], *r["frames"]): r["symmetry"]["verdict"]
        for r in inv["rows"]
        if r["cam17"] == "front" and not r["mocap_erroneous"]
    }
    intervals = segments()
    recordings = {}
    trials = []
    for name in sorted({r["video_id"] for r in intervals}):
        xyz, source = load_recording(name, manifest)
        member = f"Ex6/{name}-c17-30fps.npy"
        path = CACHE / "squat2d" / member
        if not path.is_file():
            path = ROOT / "data/public/rehab24_target_3d" / Path(member).name
        uv = np.load(verify(path, manifest[member]["sha256"]), allow_pickle=False)
        if uv.shape != (len(xyz), 26, 2):
            raise ValueError("Projected and reference recordings differ")
        recordings[name] = {
            "optical_sha256": source["sha256"],
            "projected_sha256": manifest[member]["sha256"],
        }
        for rec in (r for r in intervals if r["video_id"] == name):
            first, last = int(rec["first_frame"]), int(rec["last_frame"])
            key = name, first, last
            times = np.rint(np.arange(first, last + 1) * 1000 / 30).astype(int)
            opt = xyz[first : last + 1, OPTICAL_IDS]
            target = np.column_stack(
                (angles_3d(opt, (0, 2, 4)), angles_3d(opt, (1, 3, 5)))
            )
            truth = band(target[:, 0] - target[:, 1], times, rules)["verdict"]
            if truth != frozen.pop(key):
                raise ValueError("Independent optical label changed")
            screen = uv[first : last + 1, OPTICAL_IDS]
            valid = (
                np.isfinite(screen).all(axis=2)
                & np.all(screen >= 0, axis=2)
                & np.all(screen < IMAGE_SIZE, axis=2)
            )
            projected = np.where(valid[:, :, None], screen, np.nan)
            trial = {
                "person": rec["person_id"],
                "recording": name,
                "frames": [first, last],
                "truth": truth,
                "t": times,
                "sources": {"projected": frontal_features(screen, valid)},
                "target": target,
            }
            if name in captures:
                if truth != initial.pop(key):
                    raise ValueError("Original RGB trial reference changed")
                raw = np.stack([captures[name][i] for i in range(first, last + 1)])
                valid = (raw[:, :, 3] >= rules.min_visibility) & (
                    raw[:, :, 4] >= rules.min_presence
                )
                valid &= (raw[:, :, :2] >= 0).all(axis=2) & (raw[:, :, :2] <= 1).all(
                    axis=2
                )
                image = raw[:, :, :2] * IMAGE_SIZE
                trial["sources"]["rgb"] = frontal_features(image, valid)
                if retain_points:
                    trial["image"] = image
                    trial["image_depth"] = raw[:, :, 2] * IMAGE_SIZE[0]
                    trial["image_observed"] = valid
                    trial["optical_pixels"] = projected
            trials.append(trial)
    if initial or frozen:
        raise ValueError("The registered frontal population was not covered")
    return trials, recordings


def error_mean(pred, ref):
    values = abs(pred - ref)
    good = np.isfinite(values)
    return round(float(np.mean(values[good])), 5) if good.any() else None


def symmetry(rules):
    trials, sources = frontal_trials(rules)
    outcomes = {}
    for train_source, test_source in (
        ("projected", "projected"),
        ("projected", "rgb"),
        ("rgb", "rgb"),
    ):
        name = f"{train_source}_to_{test_source}"
        eligible = [r for r in trials if test_source in r["sources"]]
        rows = []
        folds = {}
        person_errors = {}
        for group in sorted({r["person"] for r in eligible}):
            training = [
                (r["person"], r["sources"][train_source], r["target"][:, :, None])
                for r in trials
                if r["person"] != group and train_source in r["sources"]
            ]
            predict, folds[group] = ridge_fit(training, True)
            if group in folds[group]:
                raise ValueError("Query participant in calibration")
            observed_errors = []
            for r in (r for r in eligible if r["person"] == group):
                pred = smooth_supported(predict(r["sources"][test_source])[:, :, 0])
                delta = pred[:, 0] - pred[:, 1]
                ref = r["target"]
                good, cov, gap = temporal_support(pred, r["t"])
                observed_errors.append(
                    np.column_stack((pred - ref, delta - (ref[:, 0] - ref[:, 1])))
                )
                measured = band(delta, r["t"], rules)
                result = (
                    measured["verdict"]
                    if cov >= 0.75 and gap is not None and gap <= 100
                    else "unknown"
                )
                rows.append(
                    {
                        **{k: r[k] for k in ("person", "recording", "frames", "truth")},
                        "decision": result,
                        "coverage": round(cov, 5),
                        "longest_gap_ms": gap,
                        "supported_frames": int(good.sum()),
                        "sustained_ms": measured["sustained_ms"],
                        "maximum_predicted_gap_deg": measured["max_gap_deg"],
                        "leg_mae_deg": [
                            error_mean(pred[:, j], ref[:, j]) for j in (0, 1)
                        ],
                        "gap_mae_deg": error_mean(delta, ref[:, 0] - ref[:, 1]),
                    }
                )
            errors = np.concatenate(observed_errors)
            person_errors[group] = {
                k: error_mean(v, 0.0)
                for k, v in zip(
                    ("left_knee_mae_deg", "right_knee_mae_deg", "signed_gap_mae_deg"),
                    errors.T,
                    strict=True,
                )
            }
        series = [
            (
                r["truth"],
                r["decision"],
                (r["frames"][1] - r["frames"][0]) / 30,
                r["person"],
            )
            for r in rows
        ]
        outcomes[name] = {
            "fold_training_leg_observations": folds,
            "person_errors": person_errors,
            "metrics": summarize(series),
            "rows": rows,
        }
    return {"inputs": sources, "methods": outcomes}


def side_features(cam, side, rules):
    n = len(cam)
    if side not in ("left_side", "right_side"):
        return np.full((n, 6), np.nan)
    s = int(side == "right_side")
    sh, hip, knee = (cam[:, j + s].copy() for j in (5, 11, 13))
    for joint in (sh, hip, knee):
        joint[
            (joint[:, 2] < rules.min_visibility)
            | ~np.isfinite(joint).all(axis=1)
            | (joint[:, :2] < 0).any(axis=1)
        ] = np.nan
    sign = 1 if s else -1
    thigh = knee[:, :2] - hip[:, :2]
    torso = hip[:, :2] - sh[:, :2]
    t = typical_length(np.linalg.norm(thigh, axis=1))
    h = typical_length(np.linalg.norm(torso, axis=1))
    tx, ty = sign * thigh[:, 0] / t, thigh[:, 1] / t
    sx, sy = sign * torso[:, 0] / h, torso[:, 1] / h
    return np.stack((tx, ty, sx, sy, np.arctan2(tx, ty), np.arctan2(sx, sy)), axis=1)


def depth_trials(rules):
    timing = read(EVIDENCE / "side_final.json")
    old = read(EVIDENCE / "thigh_transfer.json")["capital_phone"]["rows"]
    prior = {(r["group"], *r["frames"]): r["truth"] for r in old}
    trials = []
    sources = {}
    for metadata in timing["people"]:
        person = metadata["person"]
        seconds = WINDOWS[person]
        camera_file, optical_file = source_files(person, False)
        cam, marks = (
            camera(camera_file, person, seconds),
            optical(optical_file, seconds),
        )
        sizes, _ = supported_sizes(cam, rules)
        setup_side = facing(cam, rules) if sizes else None
        lag = metadata["clock"]["lag_frames"]
        sources[person] = {
            "camera_sha256": sha256(camera_file),
            "optical_sha256": sha256(optical_file),
            "setup_side": setup_side,
            "lag_frames": lag,
        }
        for r in (r for r in timing["repetitions"] if r["group"] == person):
            first, last = r["first"], r["last"]
            a, b = r["optical_frames"]
            if [a, b] != [(first + lag) * 4, (last + lag + 1) * 4 - 1]:
                raise ValueError("The registered camera/optical lag changed")
            front, rear, knees = [
                np.stack([marks[s + k][a : b + 1] for s in "LR"], axis=1)
                for k in ("ASI", "PSI", "KNE")
            ]
            ref = optical_parallel(front, rear, knees, 1, 120)
            truth = consensus(v["verdict"] for v in ref.values())
            if truth != prior.pop((person, first, last)):
                raise ValueError("Parallel reference changed")
            features = {}
            for k, side in (("per_rep", r["side"]), ("fixed_setup", setup_side)):
                features[k] = side_features(cam[first : last + 1], side, rules)
            values = []
            native_height = []
            for pelvis in ((front + rear) / 2, front, rear):
                vector = pelvis - knees
                lengths = np.median(np.linalg.norm(vector, axis=2), axis=0)
                if np.any(lengths <= 0):
                    raise ValueError("Degenerate optical thigh")
                y = vector[:, :, 1] / lengths
                native_height.append(y)
                values.append(np.median(y.reshape(-1, 4, 2), axis=1))
            native_clock = np.arange(a, b + 1, dtype=float) * 1000 / 120
            native_decision = height_decision(
                np.column_stack(native_height), native_clock
            )[0]
            if native_decision != truth:
                raise ValueError(
                    "Height decision must recreate the original three-anchor optical truth"
                )
            trials.append(
                {
                    "person": person,
                    "frames": [first, last],
                    "optical_frames": [a, b],
                    "truth": truth,
                    "per_rep_side": r["side"],
                    "fixed_setup_side": setup_side,
                    "features": features,
                    "t": np.rint(np.arange(first, last + 1) * 1000 / 30).astype(int),
                    "target": np.column_stack(values),
                }
            )
    if prior:
        raise ValueError("Incomplete phone query population")
    return trials, sources


def height_decision(values, t):
    valid, coverage, gap = temporal_support(values, t)
    if coverage < 0.75 or gap is None or gap > 100:
        return "unknown", coverage, gap, [0.0] * 3
    # Anatomical conventions vote separately, as in the native 120 Hz reference.
    votes = []
    spans = []
    for bilateral in np.hsplit(values, 3):
        ids = np.flatnonzero(valid & (bilateral <= 0).all(axis=1))
        blocks = np.split(ids, np.where(np.diff(ids) > 1)[0] + 1)
        duration = max(
            (float(t[b[-1]] - t[b[0]]) for b in blocks if len(b)), default=0.0
        )
        spans.append(round(duration, 4))
        if duration + 1e-7 >= 100:
            votes.append("pass")
        elif valid.all() and (bilateral > 0.075).all():
            votes.append("fail")
        else:
            votes.append("unknown")
    return consensus(votes), coverage, gap, spans


def depth(rules):
    trials, sources = depth_trials(rules)
    outcomes = {}
    for mode in ("per_rep", "fixed_setup"):
        for method in ("identity", "ridge"):
            name = mode + "_" + method
            rows = []
            folds = {}
            for group in sorted(sources):
                training = [
                    (r["person"], r["features"][mode], r["target"])
                    for r in trials
                    if r["person"] != group
                ]
                predict = None
                if method == "ridge":
                    predict, folds[group] = ridge_fit(training, False)
                for r in (r for r in trials if r["person"] == group):
                    x = r["features"][mode]
                    pred = (
                        predict(x)
                        if predict is not None
                        else np.tile(x[:, 1, None], (1, 6))
                    )
                    pred = smooth_supported(pred)
                    result, cov, gap, duration = height_decision(pred, r["t"])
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
                            "decision": result,
                            "coverage": round(cov, 5),
                            "longest_gap_ms": gap,
                            "bilateral_ms_by_anchor": duration,
                            "anchor_leg_mae": [
                                error_mean(pred[:, j], r["target"][:, j])
                                for j in range(6)
                            ],
                        }
                    )
            series = [
                (
                    r["truth"],
                    r["decision"],
                    (r["frames"][1] - r["frames"][0]) / 30,
                    r["person"],
                )
                for r in rows
            ]
            outcomes[name] = {
                "fold_training_frames": folds,
                "metrics": summarize(series),
                "rows": rows,
            }
    return {"inputs": sources, "anchors": ANCHORS, "methods": outcomes}


def run(task, out):
    if out.exists():
        raise FileExistsError(out)
    rules = load_config(ROOT / "configs/experimental_shoulder_travel.json").rules
    data = (symmetry if task == "symmetry" else depth)(rules)
    write_json(
        out,
        {
            "plan_sha256": sha256(PLAN),
            "segmentation_sha256": SEG_SHA
            if task == "symmetry"
            else sha256(EVIDENCE / "side_final.json"),
            **data,
        },
    )
    for name, series in data["methods"].items():
        s = series["metrics"]
        print(name, s["all_repetitions"], s["macro_f1"], s["confusion"], flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("task", choices=("symmetry", "depth"))
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    run(args.task, args.out)
