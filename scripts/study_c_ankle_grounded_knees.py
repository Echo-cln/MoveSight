"""Infer frontal knee angles with known or image-estimated ankle positions and limb lengths."""

import argparse
from collections import defaultdict
from pathlib import Path

import numpy as np
from c_squat_optical_pelvis import capture_reference, pelvis_centres, pelvis_gaps
from capture_c_frontal_context import ORIGINAL
from capture_c_frontal_rgb import IMAGE_SIZE
from fetch_c_dual_prefixes import CACHE as PHONES
from report_c_effectiveness import summarize
from study_c_continuous_leg_optics import EVIDENCE, frontal_trials, smooth_supported
from study_c_dual_squat import DIMS, camera, optical_markers
from study_c_frontal_knee_alignment import RULES, marked_sides, signed_runs
from study_c_frontal_rgb import OPTICAL_IDS, load_capture
from study_c_grouped_symmetry import capital_trials
from study_c_profile_knee_transfer import clock, gap, pixel_joints, screen
from study_c_projection_knee_ambiguity import (
    angle,
    intersections,
    quantiles,
    recordings,
    unit,
)
from study_c_side_camera_squat import WINDOWS, source_files, supported_sizes
from study_c_side_pushups import (
    ROOT,
    load_config,
    read,
    sha256,
    write_json,
    write_jsonl,
)
from study_c_temporal_optical_knees import phone_matches, signed_comparison

CALIBRATION = EVIDENCE / "frontal_ray_ambiguity/summary.json"
PLAN = ROOT / "configs/c_ankle_grounded_inverse.json"


def camera_rays(p, xy):
    center = np.linalg.solve(p[:, :3], -p[:, 3])
    pixels = np.concatenate((xy, np.ones((*xy.shape[:-1], 1))), axis=-1)
    return center, unit(pixels @ np.linalg.inv(p[:, :3]).T)


def inverse(center, ray, ankle, thigh, shin):
    estimates = []
    for side in (0, 1):
        k = intersections(center, ray[:, 2 + side], ankle[:, side], shin[:, side])[:, 0]
        h = intersections(center, ray[:, side], k, thigh[:, side])[:, 1]
        estimates.append(angle(h, k, ankle[:, side]))
    return np.column_stack(estimates)


def image_lengths(projected, focal):
    lengths = np.linalg.norm(projected, axis=2) / focal
    ans = []
    for x in lengths.T:
        good = x[np.isfinite(x)]
        ans.append(
            1.02 * np.quantile(good, 0.95) if len(good) >= 0.75 * len(x) else np.nan
        )
    return np.broadcast_to(ans, lengths.shape)


def image_inverse(xy, size):
    fx = 1.2 * max(size)
    k = np.array([[fx, 0, size[0] / 2, 0], [0, fx, size[1] / 2, 0], [0, 0, 1, 0]])
    center, rays = camera_rays(k, xy)
    ankle = rays[:, 4:] / rays[:, 4:, 2:]
    return inverse(
        center,
        rays,
        ankle,
        image_lengths(xy[:, :2] - xy[:, 2:4], fx),
        image_lengths(xy[:, 2:4] - xy[:, 4:], fx),
    )


def body_lengths(xyz):
    return np.linalg.norm(xyz[:, :2] - xyz[:, 2:4], axis=2), np.linalg.norm(
        xyz[:, 2:4] - xyz[:, 4:], axis=2
    )


def fixed_setup(xyz):
    edge = max(1, int(np.ceil(0.2 * len(xyz))))
    support = np.concatenate((xyz[:edge], xyz[-edge:]))
    t, s = body_lengths(support)
    return tuple(np.nanmedian(x, axis=0) for x in (t, s, support[:, 4:, 1]))


def plane_ankles(center, rays, height):
    y = rays[:, 4:, 1]
    with np.errstate(divide="ignore", invalid="ignore"):
        dist = (height - center[1]) / y
    return (
        center
        + rays[:, 4:]
        * np.where((dist > 0) & np.isfinite(dist), dist, np.nan)[:, :, None]
    )


def chord_changes(xyz_mm, active, pass_gap):
    h, k, a = np.split(xyz_mm, 3, axis=1)
    angles = angle(h, k, a)
    lt, ls = body_lengths(xyz_mm)
    signed = angles[:, 0] - angles[:, 1]
    target = np.column_stack(
        (
            angles[:, 1] + np.sign(signed) * pass_gap,
            angles[:, 0] - np.sign(signed) * pass_gap,
        )
    )

    def chord(theta):
        return np.sqrt(
            np.maximum(0, lt**2 + ls**2 - 2 * lt * ls * np.cos(np.deg2rad(theta)))
        )

    change = abs(chord(target) - chord(angles))
    return change[(active != 0) & np.isfinite(change).all(axis=1)]


def chord_summary(changes):
    return {
        k: quantiles(v)
        for k, v in (
            ("move_left_only_mm", changes[:, 0]),
            ("move_right_only_mm", changes[:, 1]),
            ("smaller_single_side_mm", np.min(changes, axis=1)),
        )
    }


def camera_decision(angles, t, ref, rules):
    estimates = smooth_supported(angles)
    pred = screen(gap(estimates), t, rules)
    return {
        **pred,
        **signed_comparison(pred, ref, t, rules),
        "observed_legs": np.isfinite(angles).sum(axis=0).tolist(),
    }


def compatible_decision(decisions, t, ref, rules):
    """Keep the decision and signed time windows shared by compatible phone canvases."""
    votes = {d["decision"] for d in decisions}
    decision = votes.pop() if len(votes) == 1 else "unknown"
    common = np.zeros(len(t), int)
    if decisions:
        masks = np.stack([marked_sides(d["windows_ms"], t) for d in decisions])
        common = np.where((masks == masks[0]).all(axis=0), masks[0], 0)
    windows = signed_runs(
        np.where(common, common * rules.squat_symmetry_fail_min_deg, np.nan), t, rules
    )
    pred = {"decision": decision, "windows_ms": windows}
    return {**pred, **signed_comparison(pred, ref, t, rules)}


def rehab_rows(rules):
    trials, _ = frontal_trials(rules, retain_points=True)
    original = load_capture(ORIGINAL)
    calibrated = read(CALIBRATION)["cameras"]
    rows, changes = [], []
    for name, world, uv, _ in recordings():
        legs = world[:, OPTICAL_IDS]
        group = [r for r in trials if r["recording"] == name]
        for r in group:
            a, b = r["frames"]
            tt = r["t"]
            active = marked_sides(signed_runs(gap(r["target"]), tt, rules), tt)
            others = [s for s in group if s["frames"] != [a, b]]
            support = (
                min(
                    others,
                    key=lambda s: (abs(sum(s["frames"]) - a - b), s["frames"][0]),
                )["frames"]
                if others
                else None
            )
            fixed = fixed_setup(legs[support[0] : support[1] + 1]) if support else None
            images = {"ideal": uv[a : b + 1, OPTICAL_IDS]}
            if "rgb" in r["sources"]:
                conf = np.stack([original[name][i][:, 3] for i in range(a, b + 1)])
                images["rgb"] = np.where(
                    (r["image_observed"] & (conf >= 0.75))[:, :, None],
                    r["image"],
                    np.nan,
                )
            series = chord_changes(
                legs[a : b + 1] * 1000, active, rules.squat_symmetry_pass_max_deg
            )
            if r["truth"] == "fail":
                changes.append(series)
            for method, xy in images.items():
                values = {
                    k: np.full((len(xy), 2), np.nan)
                    for k in ("exact_ankles_and_lengths", "setup_plane")
                }
                for half in calibrated[name]:
                    lo, hi = (
                        max(a, half["test_frames"][0]),
                        min(b, half["test_frames"][1]),
                    )
                    if (
                        hi < lo
                        or half["leg_px"]["p95"] is None
                        or half["leg_px"]["p95"] > 2
                    ):
                        continue
                    sl = slice(lo - a, hi - a + 1)
                    p = np.array(half["camera"])
                    center, rays = camera_rays(p, xy[sl])
                    source = legs[lo : hi + 1]
                    t, s = body_lengths(source)
                    v = inverse(center, rays, source[:, 4:], t, s)
                    v[~np.isfinite(xy[sl, 4:]).all(axis=2)] = np.nan
                    values["exact_ankles_and_lengths"][sl] = v
                    if fixed:
                        t, s, height = fixed
                        ankle = plane_ankles(center, rays, height)
                        values["setup_plane"][sl] = inverse(
                            center,
                            rays,
                            ankle,
                            np.broadcast_to(t, ankle.shape[:2]),
                            np.broadcast_to(s, ankle.shape[:2]),
                        )
                values["image_only"] = image_inverse(xy, IMAGE_SIZE)
                rows.append(
                    {
                        "panel": "REHAB24_" + method,
                        "person": r["person"],
                        "recording": name,
                        "frames": [a, b],
                        "truth": r["truth"],
                        "setup_frames": support,
                        "optical_active_frames": int((active != 0).sum()),
                        "chord_sensitivity": chord_summary(series)
                        if len(series)
                        else None,
                        "methods": {
                            k: camera_decision(v, tt, active, rules)
                            for k, v in values.items()
                        },
                    }
                )
    return rows, {"REHAB24": chord_summary(np.concatenate(changes))}


def capital_rows(rules):
    available, optical = {}, {}
    matches = phone_matches()
    for person, sec in WINDOWS.items():
        directory = PHONES if sec == 30 else PHONES / f"first_{sec}s"
        raw = camera(
            directory / "03_markerless_data" / person / "front/Squat.csv", person, sec
        )
        available[person], _ = supported_sizes(raw, rules)
        pelvis, knees, ankles = optical_markers(source_files(person, False)[1], sec)
        pelvis, knees, ankles = [v * 1000 for v in (pelvis, knees, ankles)]
        hips, _ = pelvis_centres(pelvis, 1)
        signals, _ = pelvis_gaps(pelvis, knees, ankles, 1)
        optical[person] = (
            signals,
            {
                k: np.concatenate((hips[k], knees, ankles), axis=1)
                for k in ("bell", "harrington")
            },
        )
    rows, changes = [], defaultdict(list)
    for person, (a, b), pts, _, _ in capital_trials():
        t = clock(a, b)
        lo, hi = matches.pop((person, a, b))
        signal, xyz = optical[person]
        ref, marked, _ = capture_reference(signal, lo, hi, 120, rules)
        true = ref["anatomical"]["agreement"]["verdict"]
        active = marked[::4]
        cs = {}
        if true == "fail":
            for k, points in xyz.items():
                samples = chord_changes(
                    points[lo : hi + 1 : 4], active, rules.squat_symmetry_pass_max_deg
                )
                changes[k].append(samples)
                cs[k] = chord_summary(samples)
        methods = {}
        compatible = []
        for size in DIMS:
            xy, valid = pixel_joints(pts, size, False)
            value = image_inverse(np.where(valid[:, :, None], xy, np.nan), size)
            decision = camera_decision(value, t, active, rules)
            methods["x".join(map(str, size))] = decision
            if size in available[person]:
                compatible.append(decision)
        methods["compatible_size_consensus"] = compatible_decision(
            compatible, t, active, rules
        )
        rows.append(
            {
                "panel": "Capital_phone",
                "person": person,
                "frames": [a, b],
                "truth": true,
                "old_consensus": ref["old"]["consensus"],
                "compatible_sizes": available[person],
                "optical_active_frames": int((active != 0).sum()),
                "chord_sensitivity": cs,
                "methods": methods,
            }
        )
    if matches:
        raise ValueError("Missing matched Capital phone query")
    return rows, {k: chord_summary(np.concatenate(v)) for k, v in changes.items()}


def score_panels(all_rows):
    tables = {}
    for panel in sorted({r["panel"] for r in all_rows}):
        subset = [r for r in all_rows if r["panel"] == panel]
        tables[panel] = {}
        for method in subset[0]["methods"]:
            stats = summarize(
                [
                    (
                        r["truth"],
                        r["methods"][method]["decision"],
                        (r["frames"][1] - r["frames"][0]) / 30,
                        r["person"],
                    )
                    for r in subset
                ]
            )
            positives = [r["methods"][method] for r in subset if r["truth"] == "fail"]
            tables[panel][method] = {
                "metrics": stats,
                "same_side_frames": sum(v["same_side_frames"] for v in positives),
                "sustained_sided_detections": sum(
                    v["sustained_same_side"] and v["decision"] == "fail"
                    for v in positives
                ),
            }
            print(panel, method, stats["macro_f1"], stats["confusion"])
    return tables


def run(out):
    if out.exists():
        raise FileExistsError(out)
    rules = load_config(RULES).rules
    rehab, primary = rehab_rows(rules)
    phones, other = capital_rows(rules)
    all_rows = rehab + phones
    tables = score_panels(all_rows)
    out.mkdir(parents=True)
    path = out / "repetitions.jsonl"
    write_jsonl(path, all_rows)
    write_json(
        out / "summary.json",
        {
            "plan_sha256": sha256(PLAN),
            "calibration_sha256": sha256(CALIBRATION),
            "repetitions_sha256": sha256(path),
            "tables": tables,
            "pooled_optical_chord_sensitivities": {**primary, "Capital": other},
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    run(parser.parse_args().out)
