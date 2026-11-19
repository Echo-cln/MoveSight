"""Transfer a camera endpoint calibration from Move4D scans to existing frontal videos."""

import argparse
from collections import defaultdict
from pathlib import Path

import numpy as np
from c_squat_optical_pelvis import pelvis_centres
from capture_c_frontal_rgb import IMAGE_SIZE
from replay_c_move4d_torso import camera_points
from study_c_ankle_grounded_knees import (
    CALIBRATION,
    body_lengths,
    compatible_decision,
    score_panels,
)
from study_c_continuous_leg_optics import EVIDENCE, ridge_fit
from study_c_frontal_context import ideal_inputs, pose_features, real_inputs
from study_c_frontal_joint_error_budget import basis
from study_c_frontal_knee_alignment import RULES
from study_c_move4d import LEGS, table, unit_horizontal
from study_c_projection_knee_ambiguity import project, quantiles
from study_c_scan_hip_reference import scan_joints
from study_c_side_pushups import (
    ROOT,
    load_config,
    read,
    sha256,
    write_json,
    write_jsonl,
)
from study_c_single_view_endpoint_depth import (
    angles_at_relative_depth,
    apparent_lengths,
    decisions,
    depth_coordinates,
    geometry_by_trial,
    key,
    phone_sizes,
    projected_controls,
)

PLAN = ROOT / "configs/c_scan_endpoint_transfer.json"
SIZE = (1000, 1000)
JOINTS = [*LEGS, 11, 12]
ASSUMPTIONS = ("pixels_only", "geometry_only", "full")


def training_camera(pelvis):
    """Level pinhole camera, in metres, directed towards the middle of the pelvis path."""
    anterior, posterior = np.split(pelvis / 1000, 2, axis=1)
    center = np.nanmedian(pelvis.mean(axis=1) / 1000, axis=0)
    height = pelvis[:, :, 1].mean(axis=1) / 1000
    center[1] = (np.nanmin(height) + np.nanmax(height)) / 2
    forward = unit_horizontal(np.nanmean((anterior - posterior).mean(axis=1), axis=0))
    up = np.array([0.0, 1.0, 0.0])
    rotation = np.stack((np.cross(up, forward), -up, -forward))
    origin = center + 3 * forward
    k = np.array([[1200.0, 0.0, 500.0], [0.0, 1200.0, 500.0], [0.0, 0.0, 1.0]])
    return k @ np.column_stack((rotation, -rotation @ origin))


def in_view(xy, size):
    return np.isfinite(xy).all(axis=-1) & ((xy >= 0) & (xy < size)).all(axis=-1)


def training_targets(p, xy, anatomical, size):
    hip, _, ankle = np.split(project(p, anatomical), 3, axis=1)
    original = basis(xy)
    thigh, shin = apparent_lengths(xy, size)
    z = depth_coordinates(p, anatomical)
    z_a = np.where(z[:, 4:6] > 0, z[:, 4:6], np.nan)
    true_t, true_s = body_lengths(anatomical)
    with np.errstate(invalid="ignore", divide="ignore"):
        values = np.concatenate(
            (
                (hip - xy[:, :2]) / original,
                (ankle - xy[:, 4:6]) / original,
                ((z[:, :2] / z_a - 1) / (thigh + shin))[:, :, None],
                (true_t / z_a / thigh)[:, :, None],
                (true_s / z_a / shin)[:, :, None],
            ),
            axis=2,
        )
    return values


def sources(first, second):
    lookup = {
        r["person"]: r["sha256"]
        for r in read(EVIDENCE / "scan_anatomical_knees.json")["recordings"]
    }
    training, provenance, scan_001 = [], {}, None
    for cache in (first, second):
        manifest = read(cache / "manifest.json")
        for anatomy in sorted(cache.glob("*__SQUATS__AL.trc")):
            person = anatomy.name.split("_")[1]
            detector = anatomy.with_name(anatomy.name.replace("__AL", "__KP3D"))
            if (
                person in provenance
                or [sha256(anatomy), sha256(detector)] != lookup[person]
            ):
                raise ValueError("Duplicate scan or a changed source file")
            names, al, hz = table(anatomy, manifest)
            _, kp, other_hz = table(detector, manifest)
            if hz != other_hz or len(al) != len(kp):
                raise ValueError(
                    "Unpaired anatomical scan and triangulated marker clocks"
                )
            pelvis, knee, ankle = scan_joints(al, names)
            hips, _ = pelvis_centres(pelvis, 1)
            anatomical = {
                k: np.concatenate((h, knee, ankle), axis=1) / 1000
                for k, h in hips.items()
                if k in ("bell", "harrington")
            }
            p = training_camera(pelvis)
            observed = project(p, kp[:, JOINTS])
            valid = in_view(observed, SIZE)
            shoulder_features = pose_features(observed, valid)["shoulders"]
            xy = np.where(valid[:, :6, None], observed[:, :6], np.nan)
            targets = {
                k: training_targets(p, xy, pts, SIZE) for k, pts in anatomical.items()
            }
            training.append((person, shoulder_features, targets))
            provenance[person] = {
                "clock_frames": len(xy),
                "camera": p.tolist(),
                "source_sha256": lookup[person],
            }
            if person == "001":
                scan_001 = anatomical
    if set(provenance) != set(lookup) or scan_001 is None:
        raise ValueError("Incomplete 16-person scan calibration set")
    return training, provenance, scan_001


def learned_estimates(xy, size, values):
    scaled = basis(xy)
    corrected = xy.copy()
    corrected[:, :2] += scaled * values[:, :, :2]
    corrected[:, 4:6] += scaled * values[:, :, 2:4]
    t, s = apparent_lengths(xy, size)
    z = 1 + (t + s) * values[:, :, 4]
    fitted_t, fitted_s = t * values[:, :, 5], s * values[:, :, 6]
    methods = {
        "pixels_only": angles_at_relative_depth(corrected, size, np.ones_like(t), t, s),
        "geometry_only": angles_at_relative_depth(xy, size, z, fitted_t, fitted_s),
        "full": angles_at_relative_depth(corrected, size, z, fitted_t, fitted_s),
    }
    return corrected, methods


def residuals(xy, reference, mask, native_pixel_scale):
    return {
        name: (
            np.linalg.norm(xy[mask, sl] - reference[mask, sl], axis=2)
            * native_pixel_scale[mask, None]
        ).ravel()
        for name, sl in (("hip", slice(0, 2)), ("ankle", slice(4, 6)))
    }


def native_001(first, anatomical):
    control = read(EVIDENCE / "move4d_first_aligned.json")
    path = first / "views_aligned_001.json"
    if sha256(path) != control["virtual_views"]["reduced_sha256"]:
        raise ValueError("Source calibration or native camera points changed")
    data = read(path)
    cam = data["views"]["front"]
    native = {r["frame"]: r for r in data["records"] if r["camera"] == cam}
    labels = read(EVIDENCE / "scan_anatomical_knees.json")["complete_cycles"]
    rows = []
    for trial in labels:
        if trial["person"] != "001":
            continue
        a, b = trial["frames"]
        clock = np.round(np.arange(a, b + 1) * 1000 / 30).astype(int)
        pair = next(
            r
            for r in control["rows"]
            if r["person"] == "001" and (r["first"], r["last"]) == (a, b)
        )
        if not pair["virtual_camera"]["correspondence"]["front"]["verified"]:
            raise ValueError("Unverified image-row and camera association")
        pixels, projection, native_widths = [], {k: [] for k in anatomical}, []
        for frame in range(a, b + 1):
            row = native[frame]
            w, points = camera_points(row)
            native_widths.append(w)
            pixels.append(
                [
                    [pt.x * SIZE[0], pt.y * SIZE[1]]
                    if (pt := points[i]) is not None and pt.visibility >= 0.75
                    else [np.nan, np.nan]
                    for i in JOINTS
                ]
            )
            for k, xyz in anatomical.items():
                if w is None:
                    projection[k].append(np.full((6, 2), np.nan))
                    continue
                p = np.array(row["proj_matrix"]).reshape(3, 4)
                direction = np.sign(np.nanmedian(depth_coordinates(p, xyz[frame])))
                projection[k].append(project(direction * p, xyz[frame]) * (SIZE[0] / w))
        marked = np.zeros(len(clock), int)
        for v in trial["agreement"]["windows"]:
            lo, _, hi = v["frames"]
            marked[lo - a : hi - a + 1] = 1 if v["side"] == "right" else -1
        rows.append(
            {
                "person": "Move4D/001",
                "recording": "001_front",
                "frames": [a, b],
                "truth": trial["agreement"]["verdict"],
                "time": clock,
                "ref_mask": marked,
                "pixels": np.array(pixels),
                "size": SIZE,
                "native_widths": native_widths,
                "projected": {k: np.array(v) for k, v in projection.items()},
            }
        )
    return rows, sha256(path)


def run(first, second, extension, out):
    if out.exists():
        raise FileExistsError(out)
    rules = load_config(RULES).rules
    training, provenance, scan_001 = sources(first, second)
    fits, counts = {}, {}
    for kind in ("bell", "harrington"):
        for held in ("001", "external"):
            fit = [
                (person, x, target[kind])
                for person, x, target in training
                if person != held
            ]
            model, group = ridge_fit(fit, False)
            if held in group:
                raise ValueError("Held scan participant leaked into the calibration")
            fits[kind, held] = model
            counts[kind + "/" + held] = group
    native, view_sha = native_001(first, scan_001)
    geometry = geometry_by_trial(ideal_inputs(rules), read(CALIBRATION)["cameras"])
    real = real_inputs(extension, rules)
    sizes = phone_sizes()
    rows, residual = [], defaultdict(list)
    for r in [*real, *native]:
        panel = r.get("source", "Move4D_measured_render")
        virtual, phone = panel == "Move4D_measured_render", panel == "Capital"
        data = (
            r["pixels"]
            if virtual
            else np.concatenate((r["observed_xy"], r["observed_shoulders"]), axis=1)
        )
        canvases = (
            sizes[r["person"], *r["frames"]]
            if phone
            else [r["size"] if virtual else IMAGE_SIZE]
        )
        truth = (
            r["truth"] if virtual else r["truth"]["anatomical" if phone else "original"]
        )
        row = {k: r[k] for k in ("person", "recording", "frames")}
        row.update(
            panel=panel,
            truth=truth,
            reference_active_frames=int((r["ref_mask"] != 0).sum()),
            methods={},
        )
        # The source renders each frame on its own square canvas. Fit in one image
        # coordinate system but report residuals in that frame's native pixels.
        pixel_scale = np.ones(len(data))
        if virtual:
            row["native_image_widths"] = r["native_widths"]
            pixel_scale = np.asarray(r["native_widths"], float) / SIZE[0]
        per_canvas = {}
        for w, h in canvases:
            size = (w, h)
            valid = in_view(data, size)
            xy = np.where(valid[:, :6, None], data[:, :6], np.nan)
            features = pose_features(data, valid)["shoulders"]
            canvas = {}
            for k in ("bell", "harrington"):
                predict = fits[k, "001" if virtual else "external"]
                corrected, candidates = learned_estimates(xy, size, predict(features))
                if not phone:
                    if virtual:
                        target_xy = r["projected"][k]
                    else:
                        xyz, target_xy, _, halves = geometry[key(r)]
                        for tag, pts in (("raw", xy), ("corrected", corrected)):
                            angles = np.full((len(xy), 2), np.nan)
                            bad = np.zeros((len(xy), 2), bool)
                            for sl, p in halves:
                                angles[sl], bad[sl] = projected_controls(
                                    p, pts[sl], xyz[sl], False
                                )
                            candidates["optical_depths_lengths/" + tag] = angles, bad
                    for tag, pts in (("raw", xy), ("corrected", corrected)):
                        for section, mask in (
                            ("active", r["ref_mask"] != 0),
                            ("other", r["ref_mask"] == 0),
                        ):
                            for joint, values in residuals(
                                pts, target_xy, mask, pixel_scale
                            ).items():
                                residual[panel, k, tag, section, joint].append(values)
                canvas.update(
                    {
                        k + "/" + name: d
                        for name, d in decisions(candidates, r, rules).items()
                    }
                )
            per_canvas[f"{w}x{h}"] = canvas
        if phone:
            row["per_canvas"] = per_canvas
            for k in ("bell", "harrington"):
                for method in ASSUMPTIONS:
                    tag = k + "/" + method
                    matching = [d[tag] for d in per_canvas.values()]
                    row["methods"][tag] = compatible_decision(
                        matching, r["time"], r["ref_mask"], rules
                    )
        else:
            row["methods"] = next(iter(per_canvas.values()))
        rows.append(row)
    scores = score_panels(rows)
    out.mkdir(parents=True)
    path = out / "repetitions.jsonl"
    write_jsonl(path, rows)
    write_json(
        out / "summary.json",
        {
            "plan_sha256": sha256(PLAN),
            "source_scans": provenance,
            "original_rendered_front_sha256": view_sha,
            "repetitions_sha256": sha256(path),
            "fit_leg_frames_by_person": counts,
            "tables": scores,
            "endpoint_pixel_errors": {
                "/".join(k): quantiles(np.concatenate(v))
                for k, v in sorted(residual.items())
            },
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--first-cache", required=True, type=Path)
    parser.add_argument("--second-cache", required=True, type=Path)
    parser.add_argument("--capital-extension", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    run(args.first_cache, args.second_cache, args.capital_extension, args.out)
