"""Extract independent real-photo knee observations and test the registered frozen frontal models."""

import argparse
from contextlib import ExitStack
from pathlib import Path

import numpy as np
from capture_c_frontal_rgb import JOINTS
from fetch_c_sumedipose_frontal import EVIDENCE, TIMING
from report_c_effectiveness import summarize
from study_c_expanded_camera_knees import additional
from study_c_frontal_knee_alignment import RULES, marked_sides, signed_runs
from study_c_knee_frontal_motion_gate import analyze
from study_c_knee_matched_controls import fit_excluding, source_id, training_matches
from study_c_projected_knee_motion import design
from study_c_side_pushups import MODEL_SHA, ROOT, load_config, read, sha256, write_json
from study_c_signed_knee_state import observations

SOURCES = EVIDENCE / "sumedipose_frontal_sources.json"
POSES = EVIDENCE / "sumedipose_frontal_poses.json"
GATE = EVIDENCE / "knee_frontal_motion_gate.json"
CALIB = EVIDENCE / "knee_opposite_sides.json"


def capture(model, folder, out):
    import mediapipe as mp
    from PIL import Image

    if sha256(model) != MODEL_SHA:
        raise ValueError("Unexpected MediaPipe model")
    data = read(SOURCES)
    options = mp.tasks.vision.PoseLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=str(model)),
        running_mode=mp.tasks.vision.RunningMode.VIDEO,
        num_poses=1,
    )
    captures = []
    for entry in data["grids"]:
        with ExitStack() as stack:
            previous = None
            frames = []
            for s in entry["samples"]:
                raw = s["actual"]
                observed = []
                tick = raw if raw is not None else s["target"]
                t = round(tick * 1000 / 60)
                size = None
                if raw is not None:
                    if previous is None or t - previous > 100:
                        stack.close()
                        det = stack.enter_context(
                            mp.tasks.vision.PoseLandmarker.create_from_options(options)
                        )
                    path = folder / s["name"]
                    if sha256(path) != data["original_sha256"][s["name"]]:
                        raise ValueError("Original image changed")
                    with Image.open(path) as source:
                        rgb = source.convert("RGB")
                        size = rgb.size
                        rgb.thumbnail((960, 960), Image.Resampling.LANCZOS)
                        arr = np.ascontiguousarray(rgb)
                    result = det.detect_for_video(
                        mp.Image(image_format=mp.ImageFormat.SRGB, data=arr), t
                    )
                    if result.pose_landmarks:
                        for j in JOINTS:
                            p = result.pose_landmarks[0][j]
                            observed.append(
                                [
                                    round(v, 7)
                                    for v in (
                                        p.x * size[0],
                                        p.y * size[1],
                                        p.visibility,
                                        p.presence,
                                    )
                                ]
                            )
                    previous = t
                frames.append(
                    {
                        "target": s["target"],
                        "actual": raw,
                        "time_ms": t,
                        "size": size,
                        "pose": observed,
                    }
                )
            captures.append(
                {k: entry[k] for k in ("person", "speed", "cycle_index", "grid")}
                | {"frames": frames}
            )
    write_json(
        out,
        {
            "sources_sha256": sha256(SOURCES),
            "model_sha256": MODEL_SHA,
            "timing_plan_sha256": sha256(TIMING),
            "mediapipe": mp.__version__,
            "joints": JOINTS,
            "fields": ["x_px", "y_px", "visibility", "presence"],
            "records": captures,
        },
    )


def image_observations(estimate, group):
    frames = estimate["frames"]
    t = np.array([s["time_ms"] for s in frames])
    if np.any(np.diff(t) <= 0):
        raise ValueError("Aligned timestamps must increase")
    xy = np.full((len(t), 6, 2), np.nan)
    ticks = np.array(
        [p["actual"] if p["actual"] is not None else p["target"] for p in frames]
    )
    for j, (s, m) in enumerate(zip(frames, group["samples"], strict=True)):
        if (
            s["actual"] != m["actual"]
            or s["target"] != m["target"]
            or s["time_ms"] != round(ticks[j] * 1000 / 60)
        ):
            raise ValueError("Source clock disagreement")
        if s["pose"]:
            if s["actual"] is None:
                raise ValueError("Dropped photo has a detector observation")
            raw = np.asarray(s["pose"])
            good = (
                (raw[:, 2:] >= 0.75).all(axis=1)
                & (raw[:, :2] >= 0).all(axis=1)
                & (raw[:, :2] < s["size"]).all(axis=1)
            )
            xy[j] = np.where(good[:, None], raw[:, :2], np.nan)
    return xy, t, ticks


def score(cache, old_optical, old_phones, poses, out):
    rules = load_config(RULES).rules
    data = observations(old_optical, old_phones, rules) + additional(cache, rules)
    who = sorted({r["person"] for r in data})
    pairs, _ = training_matches(data)
    fits = fit_excluding(
        (), data, pairs, {source_id(r): r for r in data}, ("mixed", "matched")
    )
    whole_cut = read(CALIB)["mixed_calibration"]
    phase_cut = read(GATE)["external_phase_cut"]
    source, obs = read(SOURCES), read(poses)
    if obs["sources_sha256"] != sha256(SOURCES) or obs["model_sha256"] != MODEL_SHA:
        raise ValueError("Photo observations differ from registered selection")
    rows = []
    for group, estimate in zip(source["grids"], obs["records"], strict=True):
        if any(
            group[k] != estimate[k] for k in ("person", "speed", "cycle_index", "grid")
        ):
            raise ValueError("Missing or mismatched observation")
        ref = group["reference"]
        frames = estimate["frames"]
        xy, t, ticks = image_observations(estimate, group)
        truth = np.zeros(len(t), int)
        phase = np.logical_and(
            ticks >= ref["phase_frames"][0], ticks <= ref["phase_frames"][1]
        )
        for window in ref["whole_windows"]:
            first, _, last = window["frames"]
            truth[(ticks >= first) & (ticks <= last)] = (
                1 if window["side"] == "right" else -1
            )
        result = analyze(
            {"x": design(xy), "time": t, "ref_mask": truth},
            fits,
            whole_cut,
            phase_cut,
            rules,
        )
        details = {}
        for name, m in result["methods"].items():
            side = marked_sides(m["windows_ms"], t)
            during = signed_runs(
                np.where(
                    phase & (side != 0),
                    side * rules.squat_symmetry_fail_min_deg,
                    np.nan,
                ),
                t,
                rules,
            )
            # Whole-cycle passes/abstentions remain as such; a whole-cycle fail is an in-phase warning
            # only when its signed alarm persists for 100 ms inside the independently marked phase.
            details[name] = {**m, "warnings_overlapping_loaded_phase": during}
        rows.append(
            {k: group[k] for k in ("person", "speed", "cycle_index", "grid")}
            | {
                "whole_reference": ref["whole_reference"],
                "phase_reference": ref["phase_reference"],
                "full_cycle_frames": ref["frames"],
                "phase_frames": ref["phase_frames"],
                "setup_windows": ref["whole_windows"],
                "camera_phase_ms": result["camera_phase_ms"],
                "scheduled_ticks": len(t),
                "actual_photos": sum(p["actual"] is not None for p in frames),
                "all_six_joints_observed": int(np.isfinite(xy).all(axis=(1, 2)).sum()),
                "methods": details,
            }
        )
    tables = {}
    for grid in sorted({r["grid"] for r in rows}):
        cases = [r for r in rows if r["grid"] == grid]
        tables[grid] = {}
        for m in cases[0]["methods"]:
            table = summarize(
                [
                    (
                        r["whole_reference"],
                        r["methods"][m]["decision"],
                        (r["full_cycle_frames"][-1] - r["full_cycle_frames"][0]) / 60,
                        r["person"],
                    )
                    for r in cases
                ]
            )
            table["correctly_localized_whole_errors"] = sum(
                r["whole_reference"] == "fail"
                and r["methods"][m]["sustained_same_side"]
                for r in cases
            )
            table["normal_phases_with_sustained_warning"] = sum(
                r["phase_reference"] == "pass"
                and bool(r["methods"][m]["warnings_overlapping_loaded_phase"])
                for r in cases
            )
            tables[grid][m] = table
        print(
            grid,
            [(r["actual_photos"], r["all_six_joints_observed"]) for r in cases],
            {
                m: (
                    v["confusion"],
                    v["correctly_localized_whole_errors"],
                    v["normal_phases_with_sustained_warning"],
                )
                for m, v in tables[grid].items()
            },
        )
    write_json(
        out,
        {
            "pose_sha256": sha256(poses),
            "sources_sha256": sha256(SOURCES),
            "frozen_full_cut_sha256": sha256(CALIB),
            "frozen_phase_cut_sha256": sha256(GATE),
            "training_people": who,
            "source_bytes_added": 0,
            "tables": tables,
            "rows": rows,
        },
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    mode = p.add_subparsers(dest="mode", required=True)
    cap = mode.add_parser("capture")
    cap.add_argument(
        "--model",
        type=Path,
        default=ROOT / "outputs/c_20261118_floor/pose_landmarker_lite.task",
    )
    cap.add_argument(
        "--images", type=Path, default=ROOT / "outputs/c_sumedipose_200m/images"
    )
    run = mode.add_parser("score")
    run.add_argument("--poses", type=Path, default=POSES)
    for k, v in (
        ("cache", "outputs/c_external_200m/capital"),
        ("previous-optical", "outputs/c_effectiveness_1119/capital_four"),
        ("previous-phones", "outputs/c_effectiveness_1119/capital10_phones"),
    ):
        run.add_argument("--" + k, type=Path, default=ROOT / v)
    for m in (run, cap):
        m.add_argument("--out", required=True, type=Path)
    a = p.parse_args()
    if a.out.exists():
        raise FileExistsError(a.out)
    if a.mode == "capture":
        capture(a.model, a.images, a.out)
    else:
        score(a.cache, a.previous_optical, a.previous_phones, a.poses, a.out)
