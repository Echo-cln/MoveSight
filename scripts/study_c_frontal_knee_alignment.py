"""Audit sided timing and train a camera landmark correction on other participants."""

import argparse
from collections import defaultdict
from pathlib import Path

import numpy as np
from capture_c_frontal_rgb import IMAGE_SIZE
from fetch_c_camera_evidence import DIRECTORY
from screen_c_fms_bilateral_knees import knee
from study_c_continuous_leg_optics import (
    EVIDENCE,
    frontal_features,
    frontal_trials,
    ridge_fit,
    smooth_supported,
    typical_length,
)
from study_c_fms_timed_depth import SOURCES, native_data
from study_c_frontal_rgb import media_lock
from study_c_side_pushups import (
    ROOT,
    decoded_frames,
    load_config,
    read,
    sha256,
    write_json,
)
from study_c_signed_knee_gap import fit_legs, runs, summary, timed_row, verdict

PLAN = ROOT / "configs/c_frontal_knee_alignment_audit.json"
PRIOR = EVIDENCE / "signed_gap_timing.json"
RULES = ROOT / "configs/experimental_shoulder_travel.json"


def signed_runs(delta, t, rules):
    """Keep the anatomical side constant throughout a supported run."""
    intervals = []
    for sign, side in ((1, "right"), (-1, "left")):
        signal = np.where(np.sign(delta) == sign, delta, np.nan)
        for first, confirmed, last in runs(signal, t, rules):
            intervals.append({"ms": [first, confirmed, last], "more_flexed": side})
    return sorted(intervals, key=lambda w: w["ms"][0])


def marked_sides(windows, t):
    side = np.zeros(len(t), int)
    for w in windows:
        a, _, b = w["ms"]
        side[(t >= a) & (t <= b)] = 1 if w["more_flexed"] == "right" else -1
    return side


def localized(r, delta, rules):
    row = timed_row(r, delta, rules)
    t = r["t"]
    opt = signed_runs(r["target"][:, 0] - r["target"][:, 1], t, rules)
    pred = signed_runs(delta, t, rules)
    a, b = marked_sides(opt, t), marked_sides(pred, t)
    same = (a != 0) & (b == a)
    matched = np.where(same, delta, np.nan)
    return {
        **row,
        "signed_optical_runs": opt,
        "signed_image_runs": pred,
        "optical_active_frames": int((a != 0).sum()),
        "camera_active_frames": int((b != 0).sum()),
        "same_side_shared_frames": int(same.sum()),
        "opposite_side_shared_frames": int((a * b < 0).sum()),
        "sustained_same_side_overlap": signed_runs(matched, t, rules),
    }


def camera_basis(r):
    """Detector-only standing length and outward reflection for each anatomical leg."""
    xy = np.where(r["image_observed"][:, :, None], r["image"], np.nan)
    hip_x = xy[:, 0, 0] - xy[:, 1, 0]
    outward = np.where(abs(hip_x) >= 5, np.sign(hip_x), np.nan)
    basis = np.empty((len(xy), 2, 2), float)
    for side in (0, 1):
        thigh = xy[:, side + 2] - xy[:, side]
        shank = xy[:, side + 4] - xy[:, side + 2]
        scale = typical_length(np.linalg.norm(thigh, axis=1)) + typical_length(
            np.linalg.norm(shank, axis=1)
        )
        basis[:, side, 0] = scale * outward * (1 if side == 0 else -1)
        basis[:, side, 1] = scale
    return basis


def fit_offsets(training):
    chunks = []
    grouped = defaultdict(list)
    for r in training:
        x = r["sources"]["rgb"]
        image = np.where(r["image_observed"][:, :, None], r["image"], np.nan)
        change = (r["optical_pixels"] - image).reshape(-1, 3, 2, 2).swapaxes(1, 2)
        y = (change / r["basis"][:, :, None, :]).reshape(len(x), 2, 6)
        chunks.append((r["person"], x, y))
        valid = np.isfinite(x).all(axis=-1) & np.isfinite(y).all(axis=-1)
        if valid.any():
            grouped[r["person"]].append(y[valid])
    means = [np.concatenate(group).mean(axis=0) for group in grouped.values()]
    linear, counts = ridge_fit(chunks, False)
    return np.mean(means, axis=0).reshape(3, 2), linear, counts


def correct_points(r, offsets):
    shift = offsets * r["basis"][:, :, None, :]
    return r["image"] + shift.swapaxes(1, 2).reshape(-1, 6, 2)


def leg_gap(predict, features):
    estimates = smooth_supported(predict(features)[:, :, 0])
    return estimates[:, 0] - estimates[:, 1]


def stance_bias(delta):
    n = max(3, int(np.ceil(0.2 * len(delta))))
    edges = [v[np.isfinite(v)] for v in (delta[:n], delta[-n:])]
    if any(len(v) < max(3, 0.75 * n) for v in edges):
        return np.nan
    return float(np.median(np.concatenate(edges)))


def position_errors(r, coordinates):
    """Compare all three input variants only on their common observed joints."""
    optical = r["optical_pixels"]
    common = r["image_observed"] & np.isfinite(optical).all(axis=2)
    for xy in coordinates.values():
        common &= np.isfinite(xy).all(axis=2)
    results = {}
    for name, xy in coordinates.items():
        d = np.linalg.norm(xy - optical, axis=2)
        stats = []
        for j in (0, 2, 4):
            samples = d[:, j : j + 2][common[:, j : j + 2]]
            stats.append(
                {
                    "count": len(samples),
                    "sum_pixel_error": float(samples.sum()),
                }
            )
        results[name] = stats
    return results


def review_case(r, delta, row):
    if row["truth"] not in ("pass", "fail") or (
        row["truth"] == "pass" and row["decision"] != "fail"
    ):
        return None
    means = np.mean(r["target"], axis=1)
    t = r["t"]
    anchors = {}
    if row["predicted_runs_ms"]:
        anchors["camera_confirmation"] = int(
            np.searchsorted(t, row["predicted_runs_ms"][0][1])
        )
    if row["optical_runs_ms"]:
        anchors["optical_confirmation"] = int(
            np.searchsorted(t, row["optical_runs_ms"][0][1])
        )
    else:
        anchors["deepest_control"] = int(np.nanargmin(means))
    shots = []
    for key, i in anchors.items():
        ref = r["target"][i]
        shots.append(
            {
                "anchor": key,
                "frame": r["frames"][0] + i,
                "ms": int(t[i]),
                "camera_gap_deg": float(delta[i]) if np.isfinite(delta[i]) else None,
                "optical_legs_deg": ref.tolist(),
                "optical_gap_deg": float(ref[0] - ref[1]),
                "image_xy": [
                    xy.round(2).tolist() if k else None
                    for xy, k in zip(r["image"][i], r["image_observed"][i])
                ],
                "optical_xy": [
                    xy.round(2).tolist() if np.isfinite(xy).all() else None
                    for xy in r["optical_pixels"][i]
                ],
            }
        )
    return {
        **{k: r[k] for k in ("person", "recording", "frames", "truth")},
        "shots": shots,
    }


def summarize_local(rows):
    result = summary(rows)
    errors = [r for r in rows if r["truth"] == "fail"]
    detected = [r for r in errors if r["decision"] == "fail"]
    result["known_errors"] = len(errors)
    result["same_side_overlap_reps"] = sum(
        r["same_side_shared_frames"] > 0 for r in detected
    )
    result["sustained_same_side_reps"] = sum(
        bool(r["sustained_same_side_overlap"]) for r in detected
    )
    result["same_side_frames_on_reference_errors"] = sum(
        r["same_side_shared_frames"] for r in detected
    )
    result["total_active_optical_frames_on_reference_errors"] = sum(
        r["optical_active_frames"] for r in errors
    )
    result["opposite_side_frames_on_detected_errors"] = sum(
        r["opposite_side_shared_frames"] for r in detected
    )
    return result


def audit_rgb():
    rules = load_config(RULES).rules
    trials, digests = frontal_trials(rules, retain_points=True)
    rgb = [r for r in trials if "rgb" in r["sources"]]
    for r in rgb:
        r["basis"] = camera_basis(r)
    panels = defaultdict(list)
    folds, distances, reviews = {}, [], []
    for person in sorted({r["person"] for r in rgb}):
        direct, rgb_counts = fit_legs(trials, person, "rgb")
        ideal, projected_counts = fit_legs(trials, person, "projected")
        offset, regress, offset_counts = fit_offsets(
            [r for r in rgb if r["person"] != person]
        )
        folds[person] = {
            "rgb_legs": rgb_counts,
            "projected_legs": projected_counts,
            "offsets": offset_counts,
        }
        if any(person in counts for counts in folds[person].values()):
            raise ValueError(
                "Held participant leaked into landmark or angle estimation"
            )
        for r in (r for r in rgb if r["person"] == person):
            features = r["sources"]["rgb"]
            direct_gap = leg_gap(direct, features)
            signals = {
                "image_legs": direct_gap,
                "image_legs_stance": direct_gap - stance_bias(direct_gap),
                "projected_legs": leg_gap(ideal, features),
            }
            coords = {
                "unaltered": r["image"],
                "offset_mean": correct_points(r, offset),
                "offset_ridge": correct_points(
                    r, regress(features).reshape(-1, 2, 3, 2)
                ),
            }
            for name in ("offset_mean", "offset_ridge"):
                xy = coords[name]
                valid = r["image_observed"] & ((xy >= 0) & (xy < IMAGE_SIZE)).all(
                    axis=2
                )
                signals[name] = leg_gap(ideal, frontal_features(xy, valid))
            for name, delta in signals.items():
                panels[name].append(localized(r, delta, rules))
            distances.append(
                {
                    "person": person,
                    "frames": r["frames"],
                    "coordinates": position_errors(r, coords),
                }
            )
            case = review_case(r, direct_gap, panels["image_legs"][-1])
            if case is not None:
                reviews.append(case)
    models = {name: summarize_local(rows) for name, rows in panels.items()}
    prior = read(PRIOR)["methods"]
    for name, source in (
        ("image_legs", "per_leg_rgb_to_rgb"),
        ("projected_legs", "per_leg_projected_to_rgb"),
    ):
        old = prior[source]["panels"]["unaltered"]
        if old["metrics"] != models[name]["metrics"] or any(
            not all(b[k] == v for k, v in a.items())
            for a, b in zip(old["rows"], models[name]["rows"], strict=True)
        ):
            raise ValueError("Published baseline decisions or timing changed")
    return {
        "folds": folds,
        "source_digests": digests,
        "methods": models,
        "joint_pixel_errors": distances,
        "image_review": reviews,
    }


def audit_fms(cache):
    rules = load_config(RULES).rules
    screen = EVIDENCE / "fms_knee_screen.json"
    prior = {r["person"]: r for r in read(screen)["rows"]}
    rows = []
    for item in read(SOURCES)["rows"]:
        if item["task"] != "squat_expert":
            continue
        fs, ids, us, identity = native_data(item, cache)
        angles = np.asarray(
            [[knee(f, (18, 19, 20)), knee(f, (22, 23, 24))] for f in fs]
        )
        if not identity:
            angles[:] = np.nan
        delta = angles[:, 0] - angles[:, 1]
        t = np.rint(np.asarray(us) / 1000).astype(int)
        flexion = 180 - angles.mean(axis=1)
        idx, take_frame = item["source_frame_indices"]
        idx -= 1
        old = prior.pop(item["person"])
        if (
            ids[idx] != take_frame
            or verdict(delta, t, rules) != old["native_sensor_band"]
            or runs(delta, t, rules) != old["supported_error_windows_ms"]
        ):
            raise ValueError("FMS source clock or side-sensor baseline changed")
        windows = signed_runs(delta, t, rules)
        for w in windows:
            a, b, c = (int(np.searchsorted(t, v)) for v in w["ms"])
            w.update(
                {
                    "frames": [ids[a], ids[b], ids[c]],
                    "ms_before_after_expert": [int(t[a] - t[idx]), int(t[c] - t[idx])],
                    "mean_bilateral_flexion_deg_at_confirmation": float(flexion[b]),
                    "signed_gap_deg_at_confirmation": float(delta[b]),
                    "contains_expert_frame": a <= idx <= c,
                }
            )
        rows.append(
            {
                "person": item["person"],
                "episode": item["episode"],
                "frame_bounds": [ids[0], ids[-1]],
                "expert_frame": ids[idx],
                "expert_ms": int(t[idx]),
                "native_band": old["native_sensor_band"],
                "expert_depth_label": item["expert_hip_height"],
                "mean_flexion_deg_at_expert": float(flexion[idx])
                if np.isfinite(flexion[idx])
                else None,
                "max_observed_mean_flexion_deg": float(np.nanmax(flexion))
                if np.isfinite(flexion).any()
                else None,
                "signed_windows": windows,
            }
        )
    if prior:
        raise ValueError("Missing registered FMS participant")
    return {
        "native_screen_sha256": sha256(screen),
        "source_sha256": sha256(SOURCES),
        "rows": rows,
    }


def render(cases, out):
    """Make lossless local side-by-side raw frames and overlays; do not publish footage."""
    from PIL import Image, ImageDraw

    out.mkdir(parents=True, exist_ok=False)
    media = media_lock()
    grouped = defaultdict(set)
    for r in cases:
        grouped[r["recording"]].update(s["frame"] for s in r["shots"])
    shots = {}
    for clip, frames in grouped.items():
        filename = f"{clip}-Camera17-30fps.mp4"
        (member,) = [k for k in media if Path(k).name == filename]
        path = DIRECTORY / "camera" / filename
        if sha256(path) != media[member]:
            raise ValueError("RGB source changed")
        for i, pts, photo in decoded_frames(path, min(frames), max(frames)):
            if i in frames:
                if pts != round(i * 1000 / 30) or photo.size != IMAGE_SIZE:
                    raise ValueError("Photo PTS or dimensions differ")
                shots[clip, i] = pts, photo
    for case_num, r in enumerate(cases, 1):
        sheet = Image.new("RGB", (660, len(r["shots"]) * 315), "white")
        draw = ImageDraw.Draw(sheet)
        for line, shot in enumerate(r["shots"]):
            pts, photo = shots[r["recording"], shot["frame"]]
            if pts != shot["ms"]:
                raise ValueError("Selected frame and event time differ")
            points = [
                p for k in ("image_xy", "optical_xy") for p in shot[k] if p is not None
            ]
            xy = np.array(points)
            center = (xy.max(axis=0) + xy.min(axis=0)) / 2
            half = max(125, (xy.max(axis=0) - xy.min(axis=0)).max() * 0.73)
            box = tuple(
                round(float(v)) for v in (*list(center - half), *list(center + half))
            )
            overlay = photo.copy()
            pen = ImageDraw.Draw(overlay)
            for key, color in (("optical_xy", "#26e5ff"), ("image_xy", "#fe9b18")):
                data = shot[key]
                for side in (0, 1):
                    line_pts = [data[j + side] for j in (0, 2, 4)]
                    if all(p is not None for p in line_pts):
                        pen.line([tuple(p) for p in line_pts], fill=color, width=2)
                    for p in filter(None, line_pts):
                        x, y = p
                        pen.ellipse(
                            (x - 3, y - 3, x + 3, y + 3), outline=color, width=2
                        )
            y = line * 315
            for x, view in ((15, photo), (345, overlay)):
                sheet.paste(
                    view.crop(box).resize((280, 280), Image.Resampling.LANCZOS),
                    (x, y + 28),
                )
            draw.text(
                (15, y + 5),
                f"{r['recording']}  frame {shot['frame']}  {shot['anchor']}",
                fill="black",
            )
            draw.text(
                (345, y + 5),
                "orange: detector   cyan: optical projection",
                fill="black",
            )
        sheet.save(out / f"case_{case_num:02d}.png")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="task", required=True)
    audit = sub.add_parser("audit")
    audit.add_argument("--cache", type=Path, required=True)
    audit.add_argument("--out", type=Path, required=True)
    images = sub.add_parser("images")
    images.add_argument("--input", type=Path, required=True)
    images.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.task == "images":
        render(read(args.input)["rgb"]["image_review"], args.out)
    else:
        if args.out.exists():
            raise FileExistsError(args.out)
        rgb = audit_rgb()
        write_json(
            args.out,
            {
                "plan_sha256": sha256(PLAN),
                "baseline_sha256": sha256(PRIOR),
                "rules_digest": load_config(RULES).digest(),
                "rgb": rgb,
                "fms": audit_fms(args.cache),
            },
        )
        for name, panel in rgb["methods"].items():
            m = panel["metrics"]
            print(
                name,
                round(m["macro_f1"], 4),
                m["confusion"],
                panel["sustained_same_side_reps"],
            )
