"""Test frontal knee symmetry from hip-to-ankle chords and independently evaluated depth."""

import argparse
import json
from collections import defaultdict
from pathlib import Path

import numpy as np
from capture_c_frontal_rgb import IMAGE_SIZE
from study_c_ankle_grounded_knees import (
    CALIBRATION,
    body_lengths,
    camera_decision,
    camera_rays,
    compatible_decision,
    image_lengths,
    score_panels,
)
from study_c_continuous_leg_optics import EVIDENCE, ridge_fit
from study_c_endpoint_knees import endpoint_angles
from study_c_frontal_context import ideal_inputs, pose_features, real_inputs
from study_c_frontal_knee_alignment import RULES
from study_c_frontal_rgb import OPTICAL_IDS
from study_c_projection_knee_ambiguity import quantiles, recordings
from study_c_side_pushups import (
    ROOT,
    load_config,
    read,
    sha256,
    write_json,
    write_jsonl,
)

PLAN = ROOT / "configs/c_single_view_endpoint_depth.json"


def pelvis_depth_ratio(xy):
    """Relative pinhole depth if the visible hip breadth has unchanged physical width."""
    hip, _, ankle = np.split(xy, 3, axis=1)
    breadth = np.linalg.norm(hip[:, 0] - hip[:, 1], axis=1)
    height = np.linalg.norm(hip - ankle, axis=2).mean(axis=1)
    usable = np.isfinite(height) & np.isfinite(breadth) & (breadth >= 5)
    ratio = np.full(len(xy), np.nan)
    if usable.any():
        stand = usable & (height >= np.quantile(height[usable], 0.80))
        if stand.sum() >= 4:
            ratio[usable] = np.median(breadth[stand]) / breadth[usable]
    return ratio


def apparent_lengths(xy, size):
    focal = 1.2 * max(size)
    thigh = image_lengths(xy[:, :2] - xy[:, 2:4], focal)
    shin = image_lengths(xy[:, 2:4] - xy[:, 4:6], focal)
    return thigh, shin


def angles_at_relative_depth(xy, size, hip_z, thigh, shin):
    scaled_xy = (xy - np.asarray(size) / 2) / (1.2 * max(size))
    rays = np.concatenate((scaled_xy, np.ones((*xy.shape[:2], 1))), axis=2)
    hip, _, ankle = np.split(rays, 3, axis=1)
    chord = np.linalg.norm(hip * hip_z[:, :, None] - ankle, axis=2)
    return endpoint_angles(np.where(hip_z > 0, chord, np.nan), thigh, shin)


def image_estimates(xy, size, learned, exact=None):
    """Estimate each endpoint ray at its assigned depth without reconstructing the knee."""
    thigh, shin = apparent_lengths(xy, size)
    chain = thigh + shin
    with np.errstate(divide="ignore", invalid="ignore"):
        width = (pelvis_depth_ratio(xy)[:, None] - 1) / chain
    depths = {
        "flat": np.zeros_like(thigh),
        "pelvis_width": width,
        "learned_depth": learned,
    }
    if exact is not None:
        depths["optical_depth_ratio_with_image_lengths"] = exact
    output = {}
    for tag, fraction in depths.items():
        hip_z = 1 + fraction * chain
        output[tag] = angles_at_relative_depth(xy, size, hip_z, thigh, shin)
    return output, depths


def depth_coordinates(p, xyz):
    """Metric optical-axis distance to the camera centre, independent of matrix scale."""
    norm = np.linalg.norm(p[2, :3])
    return (xyz @ p[2, :3] + p[2, 3]) / norm


def backproject_depth(p, xy, depth):
    center, direction = camera_rays(p, xy)
    forward = p[2, :3] / np.linalg.norm(p[2, :3])
    align = direction @ forward
    with np.errstate(divide="ignore", invalid="ignore"):
        distance = np.where((depth > 0) & (align > 1e-9), depth / align, np.nan)
    return center + direction * distance[:, :, None]


def projected_controls(p, xy, xyz, common_hip):
    depth = depth_coordinates(p, xyz)
    hip_z = depth[:, :2]
    if common_hip:
        hip_z = np.broadcast_to(hip_z.mean(axis=1, keepdims=True), hip_z.shape)
    hip = backproject_depth(p, xy[:, :2], hip_z)
    ankle = backproject_depth(p, xy[:, 4:6], depth[:, 4:6])
    return endpoint_angles(np.linalg.norm(hip - ankle, axis=2), *body_lengths(xyz))


def key(row):
    return row["recording"], *row["frames"]


def geometry_by_trial(ideal, cameras):
    measured = {
        n: (xyz[:, OPTICAL_IDS], uv[:, OPTICAL_IDS]) for n, xyz, uv, _ in recordings()
    }
    geometry = {}
    for r in ideal:
        name, a, b = key(r)
        xyz, pixels = (x[a : b + 1] for x in measured[name])
        chain = sum(body_lengths(xyz))
        depth_ratio = np.full(chain.shape, np.nan)
        parts = []
        for half in cameras[name]:
            lo, hi = max(half["test_frames"][0], a), min(half["test_frames"][1], b)
            if hi < lo or half["leg_px"]["p95"] is None or half["leg_px"]["p95"] > 2:
                continue
            sl = slice(lo - a, hi - a + 1)
            p = np.array(half["camera"])
            optical_depth = depth_coordinates(p, xyz[sl])
            with np.errstate(invalid="ignore", divide="ignore"):
                depth_ratio[sl] = (
                    optical_depth[:, :2] - optical_depth[:, 4:6]
                ) / np.where(chain[sl] > 0, chain[sl], np.nan)
            parts.append((sl, p))
        r["observed_xy"] = pixels
        geometry[key(r)] = xyz, pixels, depth_ratio, parts
    return geometry


def diagnostics(xy, geometry, *, substitute):
    xyz, projected, _, parts = geometry
    # Optical replacements never fill a missing detector observation.
    xy = np.where(np.isfinite(projected).all(axis=2)[:, :, None], xy, np.nan)
    replacements = {"input_pixels": xy}
    if substitute:
        old_valid = np.isfinite(xy).all(axis=2)
        authority = np.where(old_valid[:, :, None], projected, np.nan)
        for tag, endpoints in (
            ("replace_hip", (0, 1)),
            ("replace_ankle", (4, 5)),
            ("replace_both", (0, 1, 4, 5)),
        ):
            v = xy.copy()
            v[:, endpoints] = authority[:, endpoints]
            replacements[tag] = v
    output = {}
    for tag, points in replacements.items():
        for common in (False, True) if tag == "input_pixels" else (False,):
            angles = np.full((len(xy), 2), np.nan)
            impossible = np.zeros((len(xy), 2), bool)
            for sl, p in parts:
                angles[sl], impossible[sl] = projected_controls(
                    p, points[sl], xyz[sl], common
                )
            name = "common_hip_depth" if common else "individual_depths"
            output[f"optical_{name}/{tag}"] = (angles, impossible)
    return output


def decisions(estimates, r, rules):
    return {
        name: {
            **camera_decision(angles, r["time"], r["ref_mask"], rules),
            "impossible_per_leg": invalid.sum(axis=0).tolist(),
        }
        for name, (angles, invalid) in estimates.items()
    }


def train_depth(pool, held, geometry):
    training = [
        (s["person"], s["inputs"]["shoulders"], geometry[key(s)][2][:, :, None])
        for s in pool
        if s["person"] != held
    ]
    model, counts = ridge_fit(training, False)
    if held in counts:
        raise ValueError("Query participant entered the depth training data")
    return model, counts


def phone_sizes():
    folder = EVIDENCE / "ankle_grounded_knees"
    path = folder / "repetitions.jsonl"
    if sha256(path) != read(folder / "summary.json")["repetitions_sha256"]:
        raise ValueError("Compatible phone canvases changed")
    return {
        ("Capital/" + row["person"], *row["frames"]): row["compatible_sizes"]
        for row in map(json.loads, path.read_bytes().splitlines())
        if row["panel"] == "Capital_phone"
    }


def phone_methods(r, canvases, model, rules):
    data = np.concatenate((r["observed_xy"], r["observed_shoulders"]), axis=1)
    sizes = {}
    for w, h in canvases:
        valid = np.isfinite(data).all(axis=2) & ((data >= 0) & (data < [w, h])).all(
            axis=2
        )
        features = pose_features(data, valid)["shoulders"]
        xy = np.where(valid[:, :6, None], data[:, :6], np.nan)
        estimates, _ = image_estimates(xy, (w, h), model(features)[:, :, 0])
        sizes[f"{w}x{h}"] = decisions(estimates, r, rules)
    consensus = {
        tag: compatible_decision(
            [d[tag] for d in sizes.values()], r["time"], r["ref_mask"], rules
        )
        for tag in ("flat", "pelvis_width", "learned_depth")
    }
    return consensus, sizes


def run(extension, out):
    if out.exists():
        raise FileExistsError(out)
    rules = load_config(RULES).rules
    cameras = read(CALIBRATION)["cameras"]
    ideal = ideal_inputs(rules)
    real = real_inputs(extension, rules)
    geometry = geometry_by_trial(ideal, cameras)
    mixed = {key(r): r for r in ideal}
    actual = [r for r in real if r["source"] == "REHAB24"]
    if any(key(r) not in mixed for r in actual):
        raise ValueError("RGB query has no paired optical projection")
    mixed.update({key(r): r for r in actual})
    size_map = phone_sizes()
    fits, fit_counts, errors, rows = {}, {}, defaultdict(list), []
    for r in [*ideal, *real]:
        panel = r["source"]
        is_ideal = panel == "REHAB24_optical_projection"
        held = "all_REHAB24" if panel == "Capital" else r["person"]
        training_type = "projected" if is_ideal else "mixed"
        fit_key = training_type + "/" + held
        if fit_key not in fits:
            pool = ideal if is_ideal else mixed.values()
            fits[fit_key], fit_counts[fit_key] = train_depth(pool, held, geometry)
        model = fits[fit_key]
        row = {k: r[k] for k in ("person", "recording", "frames")}
        row.update(
            panel=panel,
            truth=r["truth"]["anatomical" if panel == "Capital" else "original"],
            reference_active_frames=int((r["ref_mask"] != 0).sum()),
        )
        if panel == "Capital":
            sizes = size_map[(r["person"], *r["frames"])]
            row["methods"], row["per_canvas"] = phone_methods(r, sizes, model, rules)
        else:
            geo = geometry[key(r)]
            xy, truth = r["observed_xy"], geo[2]
            estimate = model(r["inputs"]["shoulders"])[:, :, 0]
            candidates, relative = image_estimates(xy, IMAGE_SIZE, estimate, truth)
            candidates.update(diagnostics(xy, geo, substitute=not is_ideal))
            row["methods"] = decisions(candidates, r, rules)
            per_rep = {}
            for name in ("flat", "pelvis_width", "learned_depth"):
                residual = abs(relative[name] - truth)
                for category, mask in (
                    ("active", r["ref_mask"] != 0),
                    ("other", r["ref_mask"] == 0),
                ):
                    values = residual[mask].ravel()
                    errors[panel, name, category].append(values)
                    per_rep[name + "/" + category] = quantiles(values)
            row["absolute_depth_error_leg_fraction"] = per_rep
        rows.append(row)
    tables = score_panels(rows)
    out.mkdir(parents=True)
    path = out / "repetitions.jsonl"
    write_jsonl(path, rows)
    write_json(
        out / "summary.json",
        {
            "plan_sha256": sha256(PLAN),
            "calibration_sha256": sha256(CALIBRATION),
            "repetitions_sha256": sha256(path),
            "tables": tables,
            "fit_leg_frames_by_person": fit_counts,
            "training_repetitions": {
                "ideal": len(ideal),
                "mixed_unique": len(mixed),
                "mixed_real": len(actual),
            },
            "absolute_depth_error_leg_fraction": {
                "/".join(key): quantiles(np.concatenate(chunks))
                for key, chunks in sorted(errors.items())
            },
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capital-extension", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    run(args.capital_extension, args.out)
