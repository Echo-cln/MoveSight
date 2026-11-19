"""Separate hip and knee deviations in the original, person-grouped floor recordings."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from itertools import groupby
from pathlib import Path

import numpy as np
from c_floor_group_features import supported
from study_c_floor_supplement import select, supplement
from study_c_grouped_floor import grouped, score, truth_binary
from study_c_upper_arm import CONFIG, clips, floor, landmarks_valid

from movesight.coaching._core.geometry import pixel_point, projected_hip_drop
from movesight.coaching._core.rules.side_view import _observe

ROOT = floor.ROOT
EVIDENCE = ROOT / "docs/C/evidence/effectiveness"
PLAN = ROOT / "configs/c_floor_knee_axis_plan.json"
ANCHORS = (11, 12, 23, 24, 27, 28)


def panels():
    return [block for block in clips() if block[0] != "mmfit"]


def extract(model_path, cache, workers, all_joints=False):
    import mediapipe as mp

    if workers < 1 or floor.sha256(model_path) != floor.MODEL_SHA:
        raise ValueError("Invalid worker count or landmark model")
    profiles = {}
    for _, key, _, clip, frames, reps, _ in panels():
        descriptor = (clip["source_sha256"], tuple(clip["roi"]))
        if key in profiles and descriptor != profiles[key][0]:
            raise ValueError("Source or ROI changes between repetitions")
        _, observations = profiles.setdefault(key, (descriptor, {}))
        for r in reps:
            for i in range(r["first"], r["last"] + 1):
                if i in observations:
                    raise ValueError("Overlapping source frame")
                observations[i] = frames[i]
    sources = floor.inventory()
    options = mp.tasks.vision.PoseLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=str(model_path)),
        running_mode=mp.tasks.vision.RunningMode.VIDEO,
        num_poses=1,
    )
    cache.mkdir(parents=True, exist_ok=True)

    def capture(key):
        (digest, roi), expected = profiles[key]
        source = sources[key][0]
        if floor.sha256(source) != digest:
            raise ValueError("Changed floor recording")
        target = cache / (key + ".json")
        header = {
            "model": floor.MODEL_SHA,
            "mediapipe": mp.__version__,
            "source": digest,
            "roi": roi,
        }
        if all_joints:
            header["format"] = "image_xy_z_visibility_presence"
        if target.exists():
            saved = floor.read(target)
            if saved.get("format") != header.get("format"):
                raise ValueError(
                    "Use a separate extraction cache for the requested joint set"
                )
            if (
                saved["model"],
                saved["source"],
                tuple(saved["roi"]),
                saved["mediapipe"],
            ) != (floor.MODEL_SHA, digest, roi, mp.__version__) or {
                int(i) for i in saved["frames"]
            } != set(expected):
                raise ValueError("Stale clip extraction")
            return
        x0, y0, x1, y1 = roi
        measured = {}
        with mp.tasks.vision.PoseLandmarker.create_from_options(options) as detector:
            for i, pts, rgb in floor.decoded_frames(source, 0, max(expected)):
                w, h = rgb.size
                pixels = np.ascontiguousarray(rgb.crop(roi).convert("RGB"))
                result = detector.detect_for_video(
                    mp.Image(image_format=mp.ImageFormat.SRGB, data=pixels), pts
                )
                if i not in expected:
                    continue
                oi, old_time, ow, oh, old = expected[i]
                if (oi, old_time, ow, oh) != (i, pts, w, h):
                    raise ValueError("Decoded source differs from frozen pose clock")
                points = {}
                if result.pose_landmarks:
                    for j in (*ANCHORS, 25, 26):
                        lm = result.pose_landmarks[0][j]
                        points[j] = [
                            round((x0 + lm.x * (x1 - x0)) / w, 7),
                            round((y0 + lm.y * (y1 - y0)) / h, 7),
                            round(lm.visibility, 7),
                            round(lm.presence, 7),
                        ]
                xy_error = None
                if points and old:
                    xy_error = max(
                        float(
                            np.linalg.norm(
                                (np.array(points[j][:2]) - old[j][:2]) * [w, h]
                            )
                        )
                        for j in ANCHORS
                    )
                same = xy_error is not None and xy_error <= 2
                measured[i] = {
                    "t_ms": pts,
                    "anchor_max_px": xy_error,
                    "knees": [points[25], points[26]] if same else None,
                }
                if all_joints:
                    measured[i]["pose"] = (
                        [
                            [
                                round((x0 + lm.x * (x1 - x0)) / w, 7),
                                round((y0 + lm.y * (y1 - y0)) / h, 7),
                                round(lm.z * (x1 - x0) / w, 7),
                                round(lm.visibility, 7),
                                round(lm.presence, 7),
                            ]
                            for lm in result.pose_landmarks[0]
                        ]
                        if same
                        else []
                    )
        if measured.keys() != expected.keys():
            raise ValueError("Incomplete RGB extraction")
        floor.write_json(target, {**header, "frames": measured})
        print(key, len(measured), flush=True)

    with ThreadPoolExecutor(workers) as pool:
        list(pool.map(capture, sorted(profiles)))


def angles(i, pose, motion, knees, rules):
    if (
        knees is None
        or _observe(i, pose, motion, "pushup_trunk_control", rules).hip_drop is None
    ):
        return None
    side = floor.SIDES.index(pose.view)
    x, y, visibility, presence = knees[side]
    knee = floor.Landmark(x, y, 0.0, visibility, presence)
    joints = [pose.landmarks[j + side] for j in (11, 23)] + [
        knee,
        pose.landmarks[27 + side],
    ]
    if not landmarks_valid(joints, rules):
        return None
    sh, hip, kn, an = [
        pixel_point(j, pose.meta.width, pose.meta.height) for j in joints
    ]
    hip_offset = projected_hip_drop(sh, hip, kn, rules.min_reference_length_px)
    knee_offset = projected_hip_drop(hip, kn, an, rules.min_reference_length_px)
    return (
        [hip_offset, knee_offset]
        if hip_offset is not None and knee_offset is not None
        else None
    )


def descriptors(pairs, rows, rules):
    phases = [
        (phase, list(ids))
        for phase, ids in groupby(range(len(pairs)), key=lambda i: pairs[i][1].phase)
    ]
    if [p for p, _ in phases] != ["lowering", "turning", "rising"]:
        return None
    measurements = []
    for i, (pose, motion) in enumerate(pairs):
        mark = rows[str(pose.meta.frame_id)]
        if mark["t_ms"] != pose.meta.t_ms:
            raise ValueError("Knee and torso refer to different source times")
        measurements.append(angles(i, pose, motion, mark["knees"], rules))
    by_phase = [
        supported(
            [measurements[i] for i in ids], [pairs[i][0].meta.t_ms for i in ids], rules
        )
        for _, ids in phases
    ]
    if any(rows is None for rows in by_phase):
        return None
    whole = np.concatenate(by_phase)
    return (
        np.concatenate(
            [
                *(np.median(x, axis=0) for x in by_phase),
                np.quantile(whole, 0.1, axis=0),
                np.quantile(whole, 0.9, axis=0),
            ]
        )
        .round(8)
        .tolist()
    )


def study(cache, out):
    if out.exists():
        raise FileExistsError(out)
    old_path = EVIDENCE / "floor_predictions.json"
    original = {
        (r["clip"], r["first"], r["last"]): r
        for r in floor.read(old_path)
        if r["cohort"] == "mendeley"
    }
    cfg = floor.load_config(CONFIG)
    new = []
    capture_stats = {}
    for _, key, _, clip, frames, reps, offset in panels():
        if offset:
            raise ValueError("Unexpected cropped timeline")
        source = cache / (key + ".json")
        recorded = floor.read(source)
        if (
            recorded["source"] != clip["source_sha256"]
            or recorded["model"] != floor.MODEL_SHA
            or recorded["roi"] != clip["roi"]
        ):
            raise ValueError("Knee extract provenance mismatch")
        marks = recorded["frames"]
        differences = [
            m["anchor_max_px"] for m in marks.values() if m["anchor_max_px"] is not None
        ]
        capture_stats[key] = {
            "source": recorded["source"],
            "reduced_sha256": floor.sha256(source),
            "mediapipe": recorded["mediapipe"],
            "frames": len(marks),
            "matched": sum(m["knees"] is not None for m in marks.values()),
            "max_compared_anchor_px": max(differences, default=None),
        }
        ctx = floor.SetContext(
            key,
            "set",
            1,
            "pushup",
            "manual",
            "pushup_side_v1",
            floor.CHECKS,
            cfg.digest(),
            "offline",
        )
        for n, r in enumerate(reps, 1):
            row = original.pop((key, r["first"], r["last"]))
            _, pairs, rep = floor.rep_inputs(
                frames, clip, r["first"], r["last"], ctx, cfg, n
            )
            _, base = floor.evaluate_checks(pairs, rep, ctx, cfg.rules)
            if row["baseline_trunk"] != base.verdict:
                raise ValueError("Original geometric decision changed")
            a = row["features"]["trunk"]
            b = descriptors(pairs, marks, cfg.rules)
            observed = a + b if a is not None and b is not None else None
            new.append(
                {
                    **{
                        k: row[k]
                        for k in (
                            "clip",
                            "first",
                            "last",
                            "group",
                            "cohort",
                            "trunk",
                            "baseline_trunk",
                        )
                    },
                    "features": {"trunk": observed},
                }
            )
    if original:
        raise ValueError("Unmatched original repetitions")
    outputs, folds, model = grouped(new, "trunk", select)
    for r in new:
        label, prob = outputs[(r["group"], r["clip"], r["first"])]
        r.update(
            prediction=supplement(r, "trunk", label), subtype=label, probability=prob
        )
    truth = truth_binary([r["trunk"] for r in new], "straight")
    stats = score(truth, [r["prediction"] for r in new], ("pass", "fail"))
    floor.write_json(
        out,
        {
            "plan_sha256": floor.sha256(PLAN),
            "input_sha256": floor.sha256(old_path),
            "captures": capture_stats,
            "folds": folds,
            "full_fit": model,
            "metrics": stats,
            "rows": new,
        },
    )
    print(stats["macro_f1"], stats["confusion"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    capture_parser = subs.add_parser("capture")
    capture_parser.add_argument("--cache", type=Path, required=True)
    capture_parser.add_argument("--model", type=Path, required=True)
    capture_parser.add_argument("--workers", type=int, default=2)
    capture_parser.add_argument("--all-joints", action="store_true")
    study_parser = subs.add_parser("study")
    study_parser.add_argument("--cache", type=Path, required=True)
    study_parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "capture":
        extract(args.model, args.cache, args.workers, args.all_joints)
    else:
        study(args.cache, args.out)
