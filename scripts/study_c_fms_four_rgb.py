"""Score real front color frames independently of the two Kinect depth estimates."""

import argparse
from contextlib import ExitStack
from pathlib import Path

import numpy as np
from capture_c_frontal_rgb import IMAGE_SIZE, JOINTS, ROI
from report_c_effectiveness import summarize
from study_c_continuous_leg_optics import frontal_trials, temporal_support
from study_c_fms_timed_depth import native_data
from study_c_frontal_knee_alignment import RULES, marked_sides, signed_runs
from study_c_frontal_stance_geometry import camera_inputs, signal, train
from study_c_side_pushups import MODEL_SHA, load_config, read, sha256, write_json
from study_c_signed_knee_gap import verdict


def capture(cache, index, paired, model, out):
    import mediapipe as mp
    from PIL import Image

    if sha256(model) != MODEL_SHA:
        raise ValueError("Unregistered detector")
    images, subjects = read(index), read(paired)["people"]
    if images["native_sha256"] != sha256(paired):
        raise ValueError("Pairing changed after image selection")
    options = mp.tasks.vision.PoseLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=str(model)),
        running_mode=mp.tasks.vision.RunningMode.VIDEO,
        num_poses=1,
    )
    rows = []
    for r in subjects:
        with ExitStack() as stack:
            previous = None
            for item in (i for i in images["selected"] if i["person"] == r["person"]):
                ordinal = item["ordinal"]
                j = ordinal - 1
                original = item["original_frame"]
                if r["front_ids"][j] != original:
                    raise ValueError(
                        "Source photograph disagrees with native front timestamp"
                    )
                timestamp = round(r["front_times_usec"][j] / 1000)
                reset = (
                    previous is None
                    or previous[0] + 1 != ordinal
                    or previous[1] + 1 != original
                    or timestamp - previous[2] > 50
                )
                if reset:
                    stack.close()
                    detector = stack.enter_context(
                        mp.tasks.vision.PoseLandmarker.create_from_options(options)
                    )
                previous = (ordinal, original, timestamp)
                dest = cache / "four" / "images" / Path(item["name"]).name
                if sha256(dest) != item["unpacked_sha256"]:
                    raise ValueError("Source RGB file changed")
                with Image.open(dest) as photo:
                    if photo.size != IMAGE_SIZE:
                        raise ValueError("Unexpected original image dimensions")
                    rgb = np.ascontiguousarray(
                        photo.convert("RGB").crop(ROI).resize((540, 540))
                    )
                result = detector.detect_for_video(
                    mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), timestamp
                )
                pts = []
                if result.pose_landmarks:
                    for idx in JOINTS:
                        q = result.pose_landmarks[0][idx]
                        pts.append(
                            [
                                (ROI[0] + 1080 * q.x) / 1920,
                                q.y,
                                q.z * 1080 / 1920,
                                q.visibility,
                                q.presence,
                            ]
                        )
                rows.append(
                    {
                        "person": r["person"],
                        "ordinal": ordinal,
                        "front_frame": original,
                        "timestamp_ms": timestamp,
                        "reset": reset,
                        "points": pts,
                    }
                )
    write_json(
        out,
        {
            "image_index_sha256": sha256(index),
            "native_sha256": sha256(paired),
            "model_sha256": MODEL_SHA,
            "mediapipe": mp.__version__,
            "size": IMAGE_SIZE,
            "roi": ROI,
            "joints": JOINTS,
            "fields": ["x", "y", "z", "visibility", "presence"],
            "rows": rows,
        },
    )


def evaluate(cache, clock_file, paired, poses, out):
    rules = load_config(RULES).rules
    data = read(paired)
    clocks = read(clock_file)
    observed = read(poses)
    if (
        data["clock_index_sha256"] != sha256(clock_file)
        or observed["native_sha256"] != sha256(paired)
        or observed["model_sha256"] != MODEL_SHA
    ):
        raise ValueError("Different camera or detector acquisition")
    trials, _ = frontal_trials(rules, retain_points=True)
    training = [r for r in trials if "rgb" in r["sources"]]
    for r in training:
        r["original"] = camera_inputs(r["image"], r["image_observed"])
    models = {m: train(training, "original", m) for m in ("legs", "stance")}
    clocks = {r["person"]: r["front_skeleton"] for r in clocks["people"]}
    rows = []
    for r in data["people"]:
        p = r["person"]
        n = r["front_count"]
        frame_ids = r["front_ids"]
        times = np.rint(np.array(r["front_times_usec"]) / 1000).astype(int)
        raw = np.full((n, 6, 5), np.nan)
        retrieved = np.zeros(n, bool)
        for entry in (e for e in observed["rows"] if e["person"] == p):
            j = entry["ordinal"] - 1
            if (
                retrieved[j]
                or entry["timestamp_ms"] != times[j]
                or entry["front_frame"] != frame_ids[j]
            ):
                raise ValueError("RGB frame identity mismatch")
            retrieved[j] = True
            if entry["points"]:
                raw[j] = entry["points"]
        valid = (raw[:, :, 3] >= rules.min_visibility) & (
            raw[:, :, 4] >= rules.min_presence
        )
        valid &= ((raw[:, :, :2] >= 0) & (raw[:, :, :2] <= 1)).all(axis=2)
        pixels = raw[:, :, :2] * IMAGE_SIZE
        X = camera_inputs(pixels, valid)
        # Association check only. Depth-device observations never enter RGB predictors.
        rec = clocks[p]
        fs, ids, us, single = native_data(
            {
                "member": {"name": Path(rec["name"]).name},
                "json_sha256": rec["unpacked_sha256"],
            },
            cache / "four",
        )
        if ids != frame_ids or us != r["front_times_usec"]:
            raise ValueError("Front device rows changed")
        residual = []
        for i, f in enumerate(fs):
            if single and len(f["bodies"]) == 1:
                body = f["bodies"][0]
                for k, idx in enumerate((18, 22, 19, 23, 20, 24)):
                    q = body["joint_position_2d_color"][idx]
                    if (
                        valid[i, k]
                        and body["confidence_level"][idx] >= 2
                        and all(0 <= c < d for c, d in zip(q, IMAGE_SIZE))
                    ):
                        residual.append(float(np.linalg.norm(pixels[i, k] - q)))
        outputs = {}
        for kind, (model, _) in models.items():
            delta = signal(model, kind, X[kind])
            v = verdict(delta, times, rules)
            windows = signed_runs(delta, times, rules)
            act = marked_sides(windows, times)
            _, coverage, outage = temporal_support(delta[:, None], times)
            win = []
            for w in r["tested_side_windows"]:
                ordinals = np.asarray(w["front_ordinals"], int) - 1
                sign = 1 if w["more_flexed"] == "right" else -1
                match = np.zeros(n, bool)
                match[ordinals] = act[ordinals] == sign
                win.append(
                    {
                        "side_frames": w["side_frames"],
                        "front_ordinals": w["front_ordinals"],
                        "visible_gap_frames": int(np.isfinite(delta[ordinals]).sum()),
                        "same_side_frames": int(match.sum()),
                        "opposite_side_frames": int((act[ordinals] == -sign).sum()),
                        "sustained_same_side": signed_runs(
                            np.where(match, delta, np.nan), times, rules
                        ),
                    }
                )
            outputs[kind] = {
                "decision": v,
                "windows": windows,
                "side_window_results": win,
                "coverage": coverage,
                "max_outage_ms": outage,
                "signed_deg": [float(x) if np.isfinite(x) else None for x in delta],
            }
        rows.append(
            {
                "person": p,
                "front_count": n,
                "images": int(retrieved.sum()),
                "six_observed": int(valid.all(axis=1).sum()),
                "both_device_known": r["side_band"]
                if r["side_band"] == r["front_band"]
                else "unknown",
                "side_band": r["side_band"],
                "front_band": r["front_band"],
                "duration_seconds": (
                    r["front_times_usec"][-1] - r["front_times_usec"][0]
                )
                / 1e6,
                "matched_joint_count": len(residual),
                "joint_pixel_error_p50_p90": np.percentile(residual, [50, 90]).tolist()
                if residual
                else None,
                "models": outputs,
            }
        )
    scores = {
        ref: {
            kind: summarize(
                [
                    (
                        r[ref],
                        r["models"][kind]["decision"],
                        r["duration_seconds"],
                        r["person"],
                    )
                    for r in rows
                ]
            )
            for kind in models
        }
        for ref in ("side_band", "front_band", "both_device_known")
    }
    write_json(
        out,
        {
            "native_sha256": sha256(paired),
            "pose_sha256": sha256(poses),
            "clock_index_sha256": sha256(clock_file),
            "scope": "Four side-device-positive episodes; reference columns are separate. Two disagreeing instruments yield unknown.",
            "training_counts": {m: count for m, (_, count) in models.items()},
            "rows": rows,
            "metrics": scores,
        },
    )
    for r in rows:
        print(
            r["person"],
            r["images"],
            r["six_observed"],
            r["joint_pixel_error_p50_p90"],
            r["side_band"],
            r["front_band"],
            [
                (
                    m,
                    v["decision"],
                    sum(
                        len(w["sustained_same_side"]) for w in v["side_window_results"]
                    ),
                )
                for m, v in r["models"].items()
            ],
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("task", choices=("capture", "evaluate"))
    p.add_argument("--cache", type=Path, required=True)
    p.add_argument("--paired", type=Path, required=True)
    p.add_argument("--index", type=Path)
    p.add_argument("--model", type=Path)
    p.add_argument("--clock", type=Path)
    p.add_argument("--poses", type=Path)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    if a.out.exists():
        raise FileExistsError(a.out)
    if a.task == "capture":
        if a.index is None or a.model is None:
            p.error("capture needs --index and --model")
        capture(a.cache, a.index, a.paired, a.model, a.out)
    else:
        if a.clock is None or a.poses is None:
            p.error("evaluate needs --clock and --poses")
        evaluate(a.cache, a.clock, a.paired, a.poses, a.out)
