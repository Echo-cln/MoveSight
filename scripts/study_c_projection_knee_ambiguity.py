"""Test whether the same exact frontal pixels admit different bilateral knee angles."""

import argparse
from pathlib import Path

import numpy as np
from capture_c_frontal_rgb import IMAGE_SIZE, segments
from screen_c_rehab_squat_references import load_recording
from study_c_continuous_leg_optics import CACHE, frontal_trials
from study_c_frontal_knee_alignment import RULES, marked_sides, signed_runs
from study_c_frontal_rgb import OPTICAL_IDS
from study_c_side_pushups import (
    ROOT,
    load_config,
    read,
    sha256,
    write_json,
    write_jsonl,
)

PLAN = ROOT / "configs/c_frontal_context_inverse.json"


def recordings():
    manifest = read(ROOT / "docs/C/evidence/v080/symmetry_sources.json")
    for name in sorted({r["video_id"] for r in segments()}):
        xyz, source = load_recording(name, manifest)
        member = f"Ex6/{name}-c17-30fps.npy"
        p = CACHE / "squat2d" / member
        if not p.is_file():
            p = ROOT / "data/public/rehab24_target_3d" / Path(member).name
        if sha256(p) != manifest[member]["sha256"]:
            raise ValueError("Optical projection changed")
        uv = np.load(p, allow_pickle=False)
        if uv.shape != (*xyz.shape[:2], 2):
            raise ValueError("Optical recording shape mismatch")
        world = np.where(np.isclose(xyz[:, :, 3:], 1), xyz[:, :, :3], np.nan)
        ok = (
            np.isfinite(uv).all(axis=2)
            & (uv >= 0).all(axis=2)
            & (uv < IMAGE_SIZE).all(axis=2)
        )
        yield (
            name,
            world,
            np.where(ok[:, :, None], uv, np.nan),
            [source["sha256"], manifest[member]["sha256"]],
        )


def normalized(points):
    mean = points.mean(axis=0)
    n = points.shape[1]
    scale = np.sqrt(n) / np.linalg.norm(points - mean, axis=1).mean()
    transform = np.eye(n + 1)
    transform[:n, :n] *= scale
    transform[:n, n] = -scale * mean
    return np.column_stack(((points - mean) * scale, np.ones(len(points)))), transform


def project(p, xyz):
    h = xyz @ p[:, :3].T + p[:, 3]
    return np.divide(
        h[..., :2],
        h[..., 2:],
        out=np.full_like(h[..., :2], np.nan),
        where=h[..., 2:] > 1e-9,
    )


def fit_camera(xyz, uv):
    valid = np.isfinite(xyz).all(axis=-1) & np.isfinite(uv).all(axis=-1)
    world, image = xyz[valid], uv[valid]
    if len(world) < 6 or np.linalg.matrix_rank(world - world.mean(axis=0)) < 3:
        raise ValueError("Insufficient noncoplanar calibration points")
    x, source = normalized(world)
    u, canvas = normalized(image)
    zero = np.zeros_like(x)
    design = np.vstack(
        (
            np.column_stack((x, zero, -u[:, :1] * x)),
            np.column_stack((zero, x, -u[:, 1:2] * x)),
        )
    )
    _, _, vh = np.linalg.svd(design, full_matrices=False)
    p = np.linalg.solve(canvas, vh[-1].reshape(3, 4)) @ source
    depths = world @ p[2, :3] + p[2, 3]
    p *= np.sign(np.median(depths)) / np.linalg.norm(p[2, :3])
    if np.linalg.matrix_rank(p[:, :3]) < 3:
        raise ValueError("Camera is not finite")
    return p


def unit(v):
    norm = np.linalg.norm(v, axis=-1, keepdims=True)
    return np.divide(v, norm, out=np.full_like(v, np.nan), where=norm > 1e-10)


def intersections(camera, ray, joint, length):
    """Both forward intersections of the pixel ray and a sphere about the parent joint."""
    offset = joint - camera
    center = (ray * offset).sum(axis=1)
    perp = offset - ray * center[:, None]
    d = length**2 - (perp * perp).sum(axis=1)
    root = np.sqrt(np.where(d >= -1e-10, np.maximum(d, 0), np.nan))
    dist = np.stack((center - root, center + root), axis=1)
    return camera + ray[:, None] * np.where(dist > 0, dist, np.nan)[:, :, None]


def angle(hip, knee, ankle):
    a, b = unit(hip - knee), unit(ankle - knee)
    return np.degrees(
        np.arctan2(np.linalg.norm(np.cross(a, b), axis=-1), (a * b).sum(axis=-1))
    )


def anterior_ok(hip, knee, ankle, forward, thigh, shin):
    return (((knee - hip) * forward).sum(axis=1) >= -0.1 * thigh) & (
        ((knee - ankle) * forward).sum(axis=1) >= -0.1 * shin
    )


def leg_solutions(p, xyz, side, forward):
    hip, knee, ankle = [xyz[:, j + side] for j in (0, 2, 4)]
    lt = np.linalg.norm(knee - hip, axis=1)
    ls = np.linalg.norm(ankle - knee, axis=1)
    original_ok = anterior_ok(hip, knee, ankle, forward, lt, ls)
    center = np.linalg.solve(p[:, :3], -p[:, 3])
    uv = project(p, np.stack((knee, ankle), axis=1))
    homogeneous = np.concatenate((uv, np.ones((*uv.shape[:2], 1))), axis=2)
    rays = unit(homogeneous @ np.linalg.inv(p[:, :3]).T)
    candidates = []
    for possible_knee in intersections(center, rays[:, 0], hip, lt).transpose(1, 0, 2):
        for possible_ankle in intersections(
            center, rays[:, 1], possible_knee, ls
        ).transpose(1, 0, 2):
            a = angle(hip, possible_knee, possible_ankle)
            displacement = possible_ankle - ankle
            plausible = original_ok & anterior_ok(
                hip, possible_knee, possible_ankle, forward, lt, ls
            )
            tol = 0.02 * (lt + ls)
            candidates.append(
                {
                    "unconstrained": a,
                    "ankle_height": np.where(
                        plausible & (abs(displacement[:, 1]) <= tol), a, np.nan
                    ),
                    "ankle_position": np.where(
                        plausible & (np.linalg.norm(displacement, axis=1) <= tol),
                        a,
                        np.nan,
                    ),
                }
            )
    return candidates


def runs(mask):
    ids = np.flatnonzero(mask)
    return [
        (int(v[0]), int(v[-1]))
        for v in np.split(ids, np.flatnonzero(np.diff(ids) != 1) + 1)
        if len(v) >= 4
    ]


def branch_witness(target_active, truth, left, right, first, rules):
    result = {}
    for setting in left[0]:
        witness = np.zeros(len(target_active), bool)
        examples = []
        feasible = np.zeros(len(witness), bool)
        for i, l in enumerate(left):
            for j, r in enumerate(right):
                d = l[setting] - r[setting]
                feasible |= np.isfinite(d)
                if truth == "fail":
                    # Require one true anatomical side throughout the witnessed interval.
                    masks = [
                        (target_active == s)
                        & (abs(d) <= rules.squat_symmetry_pass_max_deg)
                        for s in (1, -1)
                    ]
                elif truth == "pass":
                    masks = [
                        s * d >= rules.squat_symmetry_fail_min_deg for s in (1, -1)
                    ]
                else:
                    masks = []
                for mask in masks:
                    for lo, hi in runs(mask):
                        already = witness[lo : hi + 1].all()
                        witness[lo : hi + 1] = True
                        if not already:
                            examples.append(
                                {"branches": [i, j], "frames": [first + lo, first + hi]}
                            )
        reference_region = (
            (target_active != 0)
            if truth == "fail"
            else np.full(len(feasible), truth == "pass")
        )
        result[setting] = {
            "feasible_frames": int(feasible.sum()),
            "opposite_verdict_frames": int(witness.sum()),
            "feasible_reference_frames": int((feasible & reference_region).sum()),
            "feasible_reference_run": bool(runs(feasible & reference_region)),
            "opposite_verdict_runs": examples,
        }
    return result


def quantiles(samples):
    values = np.asarray(samples)
    values = values[np.isfinite(values)]
    return {
        "n": len(values),
        "median": round(float(np.median(values)), 4) if len(values) else None,
        "p95": round(float(np.quantile(values, 0.95)), 4) if len(values) else None,
    }


def run(out):
    if out.exists():
        raise FileExistsError(out)
    rules = load_config(RULES).rules
    trials, _ = frontal_trials(rules, retain_points=True)
    cameras, rows = {}, []
    for name, world, image, hashes in recordings():
        half = len(world) // 2
        ids = np.arange(len(world))
        selected = [r for r in trials if r["recording"] == name]
        models = []
        for start, end in ((0, half), (half, len(world))):
            test = (ids >= start) & (ids < end)
            train = (~test) & (ids % 10 == 0)
            p = fit_camera(world[train, :16], image[train, :16])
            leg = list(OPTICAL_IDS)
            delta = project(p, world[test][:, leg]) - image[test][:, leg]
            qa = quantiles(np.linalg.norm(delta, axis=2))
            upper = project(p, world[test, :16]) - image[test, :16]
            models.append((start, end, p, qa["p95"] is not None and qa["p95"] <= 2))
            cameras.setdefault(name, []).append(
                {
                    "test_frames": [start, end - 1],
                    "source_sha256": hashes,
                    "upper_px": quantiles(np.linalg.norm(upper, axis=2)),
                    "leg_px": qa,
                    "camera": p.tolist(),
                }
            )
        for r in selected:
            first, last = r["frames"]
            target = r["target"][:, 0] - r["target"][:, 1]
            active = marked_sides(signed_runs(target, r["t"], rules), r["t"])
            rec = {
                "person": r["person"],
                "recording": name,
                "frames": [first, last],
                "truth": r["truth"],
                "real_rgb": "rgb" in r["sources"],
                "optical_active_frames": int((active != 0).sum()),
                "halves": [],
            }
            if rec["real_rgb"]:
                actual = np.where(r["image_observed"][:, :, None], r["image"], np.nan)
                residual = np.linalg.norm(actual - r["optical_pixels"], axis=2)
                rec["detector_knee_px"] = {
                    k: quantiles(residual[where, 2:4])
                    for k, where in (("active", active != 0), ("other", active == 0))
                }
            for start, end, p, accepted in models:
                lo, hi = max(first, start), min(last + 1, end)
                if hi <= lo:
                    continue
                sl = slice(lo, hi)
                xyz = world[sl][:, OPTICAL_IDS]
                toes = world[sl][:, [19, 24]] - xyz[:, 4:6]
                forward = toes.mean(axis=1)
                forward[:, 1] = 0
                forward = unit(forward)
                part = {"frames": [lo, hi - 1], "valid_camera": accepted}
                if accepted:
                    legs = [leg_solutions(p, xyz, i, forward) for i in (0, 1)]
                    part["settings"] = branch_witness(
                        active[lo - first : hi - first], r["truth"], *legs, lo, rules
                    )
                rec["halves"].append(part)
            rows.append(rec)
    panels = {}
    for label, subset in (
        ("ideal_front", rows),
        ("available_rgb", [r for r in rows if r["real_rgb"]]),
    ):
        panels[label] = {}
        for truth in ("pass", "fail", "unknown"):
            selected = [r for r in subset if r["truth"] == truth]
            by_setting = {}
            for setting in ("unconstrained", "ankle_height", "ankle_position"):
                parts = [
                    [s["settings"][setting] for s in r["halves"] if s["valid_camera"]]
                    for r in selected
                ]
                by_setting[setting] = {
                    "reps": len(parts),
                    "with_valid_camera": sum(bool(z) for z in parts),
                    "with_opposite_verdict_run": sum(
                        any(p["opposite_verdict_runs"] for p in z) for z in parts
                    ),
                    "with_feasible_reference_run": sum(
                        any(p["feasible_reference_run"] for p in z) for z in parts
                    ),
                    "feasible_reference_frames": sum(
                        p["feasible_reference_frames"] for z in parts for p in z
                    ),
                    "alternative_frames": sum(
                        p["opposite_verdict_frames"] for z in parts for p in z
                    ),
                }
            panels[label][truth] = by_setting
    out.mkdir(parents=True)
    path = out / "repetitions.jsonl"
    write_jsonl(path, rows)
    write_json(
        out / "summary.json",
        {
            "plan_sha256": sha256(PLAN),
            "repetitions_sha256": sha256(path),
            "cameras": cameras,
            "panels": panels,
        },
    )
    for k, value in panels.items():
        print(
            k,
            {
                t: {s: v["with_opposite_verdict_run"] for s, v in ss.items()}
                for t, ss in value.items()
            },
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    run(parser.parse_args().out)
