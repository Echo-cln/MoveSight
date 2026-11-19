"""Estimate signed bilateral knee flexion from observable legs, shoulders and feet."""

import argparse
import gzip
import json
from collections import defaultdict
from pathlib import Path

import numpy as np
from c_squat_optical_pelvis import optical_inventory
from capture_c_frontal_context import ORIGINAL
from capture_c_frontal_rgb import CONTEXT_JOINTS, FIELDS, IMAGE_SIZE
from fetch_c_dual_prefixes import CACHE as PHONES
from report_c_effectiveness import summarize
from study_c_continuous_leg_optics import (
    EVIDENCE,
    frontal_features,
    frontal_trials,
    smooth_supported,
    typical_length,
)
from study_c_dual_squat import COCO, DIMS, camera
from study_c_frontal_knee_alignment import RULES, marked_sides, signed_runs
from study_c_frontal_rgb import OPTICAL_IDS, load_capture
from study_c_profile_knee_transfer import gap, pixel_joints, screen
from study_c_projection_knee_ambiguity import PLAN, recordings
from study_c_side_camera_squat import WINDOWS
from study_c_side_pushups import load_config, sha256, write_json, write_jsonl
from study_c_temporal_optical_knees import camera_trials, signed_comparison

CAPTURE = EVIDENCE / "frontal_context_poses.jsonl.gz"


def pose_features(xy, valid, z=None):
    """Use one shared standing scale for shoulder/foot location and keep anatomical handedness."""
    points = np.where(valid[:, :, None], xy, np.nan)
    legs = frontal_features(points[:, :6], valid[:, :6])
    hip, knee, ankle, shoulder = np.split(points[:, :8], 4, axis=1)
    lt = np.linalg.norm(hip - knee, axis=2)
    ls = np.linalg.norm(ankle - knee, axis=2)
    scale = np.mean(
        [typical_length(lt[:, s]) + typical_length(ls[:, s]) for s in (0, 1)]
    )
    horizontal = hip[:, 0, 0] - hip[:, 1, 0]
    side = np.where(abs(horizontal) >= 5, np.sign(horizontal), np.nan)
    handed = np.column_stack((side, -side))
    hip_center = hip.mean(axis=1, keepdims=True)
    foot_center = ankle.mean(axis=1, keepdims=True)

    def components(vector):
        return [handed * vector[:, :, 0] / scale, vector[:, :, 1] / scale]

    context = [
        *components(shoulder - hip),
        *components(hip - foot_center),
        *components(knee - hip_center),
        *components(ankle - hip_center),
        (shoulder[:, :, 1] - shoulder[:, ::-1, 1]) / scale,
        (hip[:, :, 1] - hip[:, ::-1, 1]) / scale,
        handed * (shoulder[:, :, 0] - shoulder[:, ::-1, 0]) / scale,
    ]
    result = {
        "legs": legs,
        "shoulders": np.concatenate((legs, np.stack(context, axis=-1)), axis=2),
    }
    if z is not None:
        heel, toe = points[:, 8:10], points[:, 10:12]
        z = np.where(valid, z, np.nan)
        zh, zk, za, zs, zheel, ztoe = np.split(z, 6, axis=1)
        root = zh.mean(axis=1, keepdims=True)
        foot_features = [
            *components(heel - ankle),
            *components(toe - ankle),
            *components(toe - heel),
            (zh - root) / scale,
            (zk - root) / scale,
            (za - root) / scale,
            (zs - root) / scale,
            (zheel - za) / scale,
            (ztoe - za) / scale,
        ]
        result["feet_depth"] = np.concatenate(
            (result["shoulders"], np.stack(foot_features, axis=-1)), axis=2
        )
    return result


def load_extra():
    records = defaultdict(dict)
    with gzip.open(CAPTURE, "rt", encoding="utf8") as stream:
        header = json.loads(next(stream))
        if (
            header["original_sha256"] != sha256(ORIGINAL)
            or header["joints"] != list(CONTEXT_JOINTS)
            or header["fields"] != list(FIELDS[:5])
        ):
            raise ValueError(
                "Context capture does not match the original coordinate system"
            )
        for line in stream:
            name, frame, t, data = json.loads(line)
            if frame in records[name] or abs(t - frame * 1000 / 30) > 1:
                raise ValueError("Duplicate or off-clock context frame")
            raw = np.full((6, 5), np.nan) if not data else np.asarray(data)
            if raw.shape != (6, 5):
                raise ValueError("Incomplete context landmark row")
            records[name][frame] = raw
    return records


def real_inputs(extension, rules):
    _, capital = optical_inventory(extension, rules)
    data = camera_trials(capital, rules)
    extra, original = load_extra(), load_capture(ORIGINAL)
    phones = {}
    for person, sec in WINDOWS.items():
        base = PHONES if sec == 30 else PHONES / f"first_{sec}s"
        phones[person] = camera(
            base / "03_markerless_data" / person / "front/Squat.csv",
            person,
            sec,
            joints=(*COCO, 5, 6),
        )
    for r in data:
        a, b = r["frames"]
        name = r["recording"]
        if r["source"] == "Capital":
            raw = phones[r["person"].split("/")[1]][a : b + 1]
            xy, valid = pixel_joints(raw, DIMS[-1], False)
            r["inputs"] = pose_features(xy, valid)
        else:
            raw = np.stack(
                [
                    np.concatenate((original[name][i][:, :5], extra[name][i]))
                    for i in range(a, b + 1)
                ]
            )
            xy = raw[:, :, :2] * IMAGE_SIZE
            valid = (
                np.isfinite(xy).all(axis=2)
                & (xy >= 0).all(axis=2)
                & (xy < IMAGE_SIZE).all(axis=2)
            )
            valid &= (raw[:, :, 3] >= 0.75) & (raw[:, :, 4] >= rules.min_presence)
            r["inputs"] = pose_features(xy, valid, raw[:, :, 2] * IMAGE_SIZE[0])
        r["observed_xy"] = np.where(valid[:, :6, None], xy[:, :6], np.nan)
        r["observed_shoulders"] = np.where(valid[:, 6:8, None], xy[:, 6:8], np.nan)
    return data


def ideal_inputs(rules):
    raw, _ = frontal_trials(rules)
    pixels = {name: uv for name, _, uv, _ in recordings()}
    rows = []
    for r in raw:
        a, b = r["frames"]
        xy = pixels[r["recording"]][a : b + 1, [*OPTICAL_IDS, 7, 12]]
        target = gap(r["target"])
        rows.append(
            {
                "source": "REHAB24_optical_projection",
                "person": "REHAB24/" + r["person"],
                "recording": r["recording"],
                "frames": [a, b],
                "time": r["t"],
                "truth": {"original": r["truth"]},
                "target": target,
                "ref_mask": marked_sides(signed_runs(target, r["t"], rules), r["t"]),
                "inputs": pose_features(xy, np.isfinite(xy).all(axis=2)),
            }
        )
    return rows


def mean_difference(features):
    return np.column_stack((features.mean(axis=1), features[:, 0] - features[:, 1]))


def exchange(x):
    half = x.shape[1] // 2
    return np.column_stack((x[:, :half], -x[:, half:]))


def fit(rows, method, rules):
    from sklearn.ensemble import ExtraTreesRegressor

    grouped = defaultdict(list)
    for row in rows:
        if method not in row["inputs"]:
            continue
        x, y = mean_difference(row["inputs"][method]), row["target"]
        valid = np.isfinite(x).all(axis=1) & np.isfinite(y)
        if valid.any():
            grouped[row["person"]].append(np.column_stack((x[valid], y[valid])))
    xrows, targets, weights, counts = [], [], [], {}
    for person, pieces in sorted(grouped.items()):
        data = np.concatenate(pieces)
        x, y = data[:, :-1], data[:, -1]
        active = abs(y) >= rules.squat_symmetry_fail_min_deg
        w = np.empty(len(y))
        for value in np.unique(active):
            mask = active == value
            w[mask] = 1 / mask.sum()
        w /= w.sum() * 2
        counts[person] = {"frames": len(x), "above_threshold": int(active.sum())}
        xrows.extend((x, exchange(x)))
        targets.extend((y, -y))
        weights.extend((w, w))
    if not xrows:
        return None, counts
    model = ExtraTreesRegressor(
        n_estimators=96,
        min_samples_leaf=20,
        max_features=1.0,
        random_state=421,
        n_jobs=1,
    )
    model.fit(
        np.concatenate(xrows),
        np.concatenate(targets),
        sample_weight=np.concatenate(weights),
    )
    return model, counts


def predict(model, features):
    x = mean_difference(features)
    y = np.full(len(x), np.nan)
    valid = np.isfinite(x).all(axis=1)
    if model is not None and valid.any():
        xx = x[valid]
        y[valid] = (model.predict(xx) - model.predict(exchange(xx))) / 2
    return smooth_supported(y[:, None])[:, 0]


def run(panel, extension, out):
    if out.exists():
        raise FileExistsError(out)
    rules = load_config(RULES).rules
    records = real_inputs(extension, rules) if panel == "real" else ideal_inputs(rules)
    rows = [
        {
            **{k: r[k] for k in ("source", "person", "recording", "frames", "truth")},
            "methods": {},
        }
        for r in records
    ]
    folds = {}
    for split in ("person", "source") if panel == "real" else ("person",):
        for held in sorted({r[split] for r in records}):
            training = [r for r in records if r[split] != held]
            for method in ("legs", "shoulders", "feet_depth"):
                queries = [
                    i
                    for i, r in enumerate(records)
                    if r[split] == held and method in r["inputs"]
                ]
                if not queries or (split == "source" and method == "feet_depth"):
                    continue
                model, counts = fit(training, method, rules)
                if any(records[i]["person"] in counts for i in queries):
                    raise ValueError("Query person included in training")
                folds[f"{split} / {held} / {method}"] = counts
                for i in queries:
                    r = records[i]
                    v = predict(model, r["inputs"][method])
                    pred = screen(v, r["time"], rules)
                    good = np.isfinite(v) & np.isfinite(r["target"])
                    rows[i]["methods"][split + "_" + method] = {
                        **pred,
                        **signed_comparison(pred, r["ref_mask"], r["time"], rules),
                        "mean_abs_gap_error_deg": round(
                            float(abs(v[good] - r["target"][good]).mean()), 3
                        )
                        if good.any()
                        else None,
                    }
            print(split, held, flush=True)
    tables = {}
    for source in sorted({r["source"] for r in rows}):
        subset = [r for r in rows if r["source"] == source]
        tables[source] = {}
        for ref in subset[0]["truth"]:
            tables[source][ref] = {}
            for method in subset[0]["methods"]:
                metrics = summarize(
                    [
                        (
                            r["truth"][ref],
                            r["methods"][method]["decision"],
                            (r["frames"][1] - r["frames"][0]) / 30,
                            r["person"],
                        )
                        for r in subset
                    ]
                )
                positive = [
                    r["methods"][method] for r in subset if r["truth"][ref] == "fail"
                ]
                tables[source][ref][method] = {
                    "metrics": metrics,
                    "same_side_frames": sum(v["same_side_frames"] for v in positive),
                    "active_frames": sum(
                        v["native_reference_active_camera_frames"] for v in positive
                    ),
                    "sustained_same_side_reps": sum(
                        v["sustained_same_side"] and v["decision"] == "fail"
                        for v in positive
                    ),
                }
                print(source, ref, method, metrics["macro_f1"], metrics["confusion"])
    out.mkdir(parents=True)
    path = out / "repetitions.jsonl"
    write_jsonl(path, rows)
    write_json(
        out / "summary.json",
        {
            "plan_sha256": sha256(PLAN),
            "context_capture_sha256": sha256(CAPTURE) if panel == "real" else None,
            "rows_sha256": sha256(path),
            "training_counts": folds,
            "tables": tables,
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--panel", choices=["real", "ideal"], required=True)
    parser.add_argument("--capital-extension", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.panel == "real" and not args.capital_extension:
        parser.error(
            "The real panel needs --capital-extension with the existing optical prefixes"
        )
    run(args.panel, args.capital_extension, args.out)
