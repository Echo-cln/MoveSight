"""Learn detector-to-human spatial residuals on Penn and transfer them to unseen floor movies."""

import argparse
from collections import Counter
from functools import partial
from pathlib import Path

import numpy as np
from capture_c_penn_posture_calibration import PLAN, load_capture
from report_c_effectiveness import subject_interval, summarize
from study_c_external_floor_panels import EVIDENCE, LABEL, floor
from study_c_floor_bilateral_depth import PRIOR
from study_c_floor_causal_posture import joints
from study_c_floor_matched_depth import dataset
from study_c_floor_relative_depth import aggregate, fit, geometry, predict

SOURCES = EVIDENCE / "penn_calibration_sources.json"
POSES = EVIDENCE / "penn_calibration_joints.jsonl.gz"


def camera_input(xyz):
    plane, space = geometry(xyz[:, :2]), geometry(xyz)
    return np.r_[plane, space] if plane is not None and space is not None else None


def marked_samples(poses, source):
    samples = []
    totals = Counter()
    for key, i, w, h, _, detected, human in load_capture(poses, source):
        totals[key] += 1
        if not detected:
            continue
        for side in (0, 1):
            ids = [j + side for j in (0, 2, 4)]
            d = np.array([detected[j] for j in ids])
            marked = [human[j] for j in ids]
            if (
                any(p is None for p in marked)
                or np.any(d[:, :2] < 0)
                or np.any(d[:, :2] > [w - 1, h - 1])
                or np.any(d[:, 3:] < [0.6, 0.5])
            ):
                continue
            truth = geometry(np.array(marked))
            feature = camera_input(d[:, :3])
            if truth is not None and feature is not None:
                samples.append(
                    {
                        "clip": key,
                        "frame": i,
                        "side": side,
                        "feature": feature,
                        "truth": np.array(truth),
                    }
                )
    return samples, totals


def train(samples):
    from sklearn.ensemble import ExtraTreesRegressor

    if not samples:
        raise ValueError("No independent jointly visible annotations")
    counts = Counter(r["clip"] for r in samples)
    weights = [len(samples) / (len(counts) * counts[r["clip"]]) for r in samples]
    x = np.array([r["feature"] for r in samples])
    y = np.array([r["truth"] for r in samples]) - x[:, :4]
    return ExtraTreesRegressor(
        n_estimators=200,
        min_samples_leaf=8,
        max_features=1.0,
        random_state=73,
        n_jobs=1,
    ).fit(x, y, sample_weight=weights)


def localization(samples, counts):
    rows = []
    for key in sorted(counts):
        test = [r for r in samples if r["clip"] == key]
        if not test:
            continue
        training = [r for r in samples if r["clip"] != key]
        correction = train(training)
        x = np.array([r["feature"] for r in test])
        delta = correction.predict(x)
        for r, d in zip(test, delta, strict=True):
            raw = r["feature"][:4]
            rows.append(
                {
                    "clip": key,
                    "frame": r["frame"],
                    "side": r["side"],
                    "measured": raw.tolist(),
                    "corrected": (raw + d).tolist(),
                    "marked": r["truth"].tolist(),
                }
            )
    tables = {}
    for key in ["all", *sorted(counts)]:
        group = [r for r in rows if key == "all" or key == r["clip"]]
        table = {
            "source_frames": sum(counts.values()) if key == "all" else counts[key],
            "paired_limb_frames": len(group),
        }
        for kind in ("measured", "corrected"):
            error = [np.abs(np.array(r[kind]) - r["marked"]) for r in group]
            table[kind + "_median_absolute_error"] = (
                np.median(error, axis=0).tolist() if error else None
            )
        tables[key] = table
    return rows, tables


def corrected_features(key, clip, frames, depths, rules, *, calibrator):
    side, _, observed = floor.side_and_turn(frames, clip, rules)
    ids = [j + side for j in (11, 23, 27)]
    vectors = []
    ix = []
    for i, (f, pts) in enumerate(zip(frames, observed, strict=True)):
        stamp, z = depths[key, f[0]]
        if stamp != f[1]:
            raise ValueError("Different native clocks")
        xy = joints(f, pts, side)
        if xy is None or not all(j in z for j in ids):
            continue
        vec = camera_input(np.column_stack((xy, [z[j] for j in ids])))
        if vec is not None:
            vectors.append(vec)
            ix.append(i)
    if not vectors:
        return {"calibrated": None, "usable_frames": 0}
    x = np.array(vectors)
    corrected = x[:, :4] + calibrator.predict(x)
    estimates = [None] * len(frames)
    spatial = [None] * len(frames)
    for j, p, s in zip(ix, corrected, x[:, 4:], strict=True):
        estimates[j], spatial[j] = p, s
    t = np.array([f[1] for f in frames])
    image = aggregate(estimates, t)
    xyz = aggregate(spatial, t)
    feat = np.r_[image, xyz] if image is not None and xyz is not None else None
    return {"calibrated": feat, "usable_frames": len(ix)}


def run(source, poses, out):
    samples, counts = marked_samples(poses, source)
    local_rows, local_tables = localization(samples, counts)
    print("spatial verification", local_tables["all"], flush=True)
    calibration = train(samples)
    measure = partial(corrected_features, calibrator=calibration)
    previous = floor.read(PRIOR)["rows"]
    training = dataset("mendeley", previous["mendeley"], measure)
    folds, fitted, panels, tables = {}, {}, {}, {}
    for name in ("mendeley", "ucf", "hmdb"):
        rows = (
            training if name == "mendeley" else dataset(name, previous[name], measure)
        )
        output = []
        for r in rows:
            held = r["person"] if name == "mendeley" else None
            if held not in fitted:
                fitted[held] = fit(
                    [v for v in training if v["person"] != held], "calibrated"
                )
                folds[held or "all_training_people"] = fitted[held][2]
            pred = predict(r, "calibrated", fitted[held])
            p = pred["probabilities"]
            alert = p["sag"] is not None and max(p["sag"], p["pike"]) >= 0.80
            output.append(
                {
                    **{k: v for k, v in r.items() if k != "calibrated"},
                    "corrected_on_18": pred["decisions"]["add/0.80"],
                    "added_to_single": "fail" if alert else r["single"],
                    "probabilities": p,
                }
            )
        panels[name] = output
        kept = [r for r in output if not r["previous_ucf_scene"]]
        tables[name] = {}
        for k in ("single", "corrected_on_18", "added_to_single"):
            measures = [
                (LABEL[r["label"]], r[k], r["duration_seconds"], r["person"])
                for r in kept
            ]
            tables[name][k] = summarize(measures)
            if name == "mendeley" and k == "added_to_single":
                tables[name][k]["interval"] = subject_interval(measures)
        print(
            name,
            [
                (
                    k,
                    v["macro_f1"],
                    v["false_positive"],
                    v["wrong_pass"],
                    v["rejected_known"],
                )
                for k, v in tables[name].items()
            ],
            flush=True,
        )
    floor.write_json(
        out,
        {
            "plan_sha256": floor.sha256(PLAN),
            "source_sha256": floor.sha256(source),
            "poses_sha256": floor.sha256(poses),
            "prior_sha256": floor.sha256(PRIOR),
            "localization": {"rows": local_rows, "tables": local_tables},
            "folds": folds,
            "rows": panels,
            "tables": tables,
        },
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", type=Path, default=SOURCES)
    p.add_argument("--poses", type=Path, default=POSES)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    if a.out.exists():
        raise FileExistsError(a.out)
    run(a.source, a.poses, a.out)
