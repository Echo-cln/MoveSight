"""Check if upper-limb correspondences calibrate either Capital phone for leg diagnosis."""

import argparse
from pathlib import Path

import numpy as np
from c_squat_optical_pelvis import capture_reference, pelvis_centres, pelvis_gaps
from fetch_c_dual_prefixes import CACHE
from report_c_effectiveness import summarize
from study_c_ankle_grounded_knees import (
    body_lengths,
    camera_decision,
    camera_rays,
    inverse,
)
from study_c_dual_squat import COCO, DIMS, camera
from study_c_frontal_knee_alignment import RULES
from study_c_profile_knee_transfer import clock, pixel_joints
from study_c_projection_knee_ambiguity import fit_camera, project, quantiles
from study_c_side_camera_squat import (
    EVIDENCE,
    OLD,
    WINDOWS,
    optical,
    source_files,
)
from study_c_side_camera_squat import (
    camera as side_camera,
)
from study_c_side_pushups import (
    ROOT,
    load_config,
    read,
    sha256,
    write_json,
    write_jsonl,
)
from study_c_temporal_optical_knees import phone_matches

PLAN = ROOT / "configs/c_capital_upper_camera_check.json"
UPPER = ("LELB", "RELB", "LWRA", "RWRA", "LWRB", "RWRB")


def affine_camera(xyz, uv):
    usable = np.isfinite(xyz).all(axis=-1) & np.isfinite(uv).all(axis=-1)
    x, y = xyz[usable], uv[usable]
    if len(x) < 6 or np.linalg.matrix_rank(x - x.mean(axis=0)) < 3:
        raise ValueError("Insufficient upper-body geometry")
    centered = x - x.mean(axis=0)
    target = y - y.mean(axis=0)
    linear = np.linalg.lstsq(centered, target, rcond=None)[0].T
    left, _, right = np.linalg.svd(linear, full_matrices=False)
    rotation = left @ right
    rotated = centered @ rotation.T
    scale = (rotated * target).sum() / (rotated * rotated).sum()
    p = np.zeros((3, 4))
    p[:2, :3] = scale * rotation
    p[:2, 3] = y.mean(axis=0) - p[:2, :3] @ x.mean(axis=0)
    p[2, 3] = 1
    return p


def residuals(uv, projected, scale):
    distance = np.linalg.norm(projected - uv, axis=-1)
    px = quantiles(distance)
    finite = distance[np.isfinite(distance)]
    scaled = finite / scale if np.isfinite(scale) and scale > 0 else np.array([])
    ratio = quantiles(scaled)
    available = len(finite) / distance.size if distance.size else 0.0
    passed = (
        available >= 0.75
        and len(scaled) > 0
        and np.median(scaled) <= 0.05
        and np.quantile(scaled, 0.95) <= 0.10
    )
    return {
        "available_fraction": float(available),
        "px": px,
        "fraction_of_leg": ratio,
        "passed": bool(passed),
    }


def source_optical(path, sec):
    m = optical(path, sec, extra_markers=UPPER)

    def pair(label):
        return np.stack([m[s + label] for s in "LR"], axis=1)

    upper = np.concatenate(
        (pair("SHO"), pair("ELB"), (pair("WRA") + pair("WRB")) / 2), axis=1
    )
    pelvis = np.concatenate((pair("ASI"), pair("PSI")), axis=1) * 1000
    knee, ankle = pair("KNE") * 1000, pair("ANK") * 1000
    hips, _ = pelvis_centres(pelvis, 1)
    signals, _ = pelvis_gaps(pelvis, knee, ankle, 1)
    legs = {
        k: np.concatenate((hips[k], knee, ankle), axis=1) / 1000
        for k in ("bell", "harrington")
    }
    return upper, legs, signals


def camera_check(raw, lag, upper3d, legs, cycles, signals, rules):
    xy, valid = pixel_joints(raw, DIMS[-1], False)
    xy = np.where(valid[:, :, None], xy, np.nan)
    n = len(raw)
    frames = np.arange(n)
    native = (frames + lag) * 4
    good = (native >= 0) & (native < len(upper3d))
    upper = np.full((n, 6, 3), np.nan)
    upper[good] = upper3d[native[good]]
    leg = {}
    for k, data in legs.items():
        coords = np.full((n, 6, 3), np.nan)
        coords[good] = data[native[good]]
        leg[k] = coords
    ankle = leg["bell"][:, 4:]
    height = np.linalg.norm(xy[:, 6:8] - xy[:, 10:12], axis=2).mean(axis=1)
    available = np.full(n, False)
    estimates = {
        k: {v: np.full((n, 2), np.nan) for v in ("camera", "projected")} for k in legs
    }
    halves = []
    for lo, hi in ((0, n // 2), (n // 2, n)):
        test = (frames >= lo) & (frames < hi) & good
        train = (~((frames >= lo) & (frames < hi))) & good
        calibration = train & (frames % 3 == 0)
        supported = height[train & np.isfinite(height)]
        scale = float(np.quantile(supported, 0.9)) if len(supported) else np.nan
        part = {
            "test_frames": [lo, hi - 1],
            "paired_test_frames": int(test.sum()),
            "train_leg_scale_px": scale if np.isfinite(scale) else None,
            "models": {},
        }
        for kind, fit in (
            ("perspective", fit_camera),
            ("scaled_orthographic", affine_camera),
        ):
            try:
                p = fit(upper[calibration], xy[calibration, :6])
            except (ValueError, np.linalg.LinAlgError) as exc:
                part["models"][kind] = {"passed": False, "reason": str(exc)}
                continue
            checks = {
                k: residuals(actual, pred, scale)
                for k, actual, pred in [
                    ("upper", xy[test, :6], project(p, upper[test])),
                    ("ankles", xy[test, 10:12], project(p, ankle[test])),
                ]
            }
            passed = all(qa["passed"] for qa in checks.values())
            part["models"][kind] = {
                "passed": passed,
                "checks": checks,
                "matrix": p.tolist(),
            }
            if kind != "perspective" or not passed:
                continue
            available[test] = True
            for label, points in leg.items():
                xyz = points[test]
                for tag, obs in (
                    ("camera", xy[test, 6:12]),
                    ("projected", project(p, xyz)),
                ):
                    center, rays = camera_rays(p, obs)
                    estimates[label][tag][test] = inverse(
                        center, rays, xyz[:, 4:], *body_lengths(xyz)
                    )
        halves.append(part)
    rows = []
    for a, b, opt_lo, opt_hi in cycles:
        if (opt_lo, opt_hi) != ((a + lag) * 4, (b + lag + 1) * 4 - 1):
            raise ValueError("Cross-camera clock differs from the frozen pairing")
        ref, mask, _ = capture_reference(signals, opt_lo, opt_hi, 120, rules)
        t = clock(a, b)
        rows.append(
            {
                "frames": [a, b],
                "optical_frames": [opt_lo, opt_hi],
                "reference": ref["anatomical"]["agreement"]["verdict"],
                "available_camera_frames": int(available[a : b + 1].sum()),
                "reference_active_camera_frames": int((mask[::4] != 0).sum()),
                "methods": {
                    k + "/" + v: camera_decision(data[a : b + 1], t, mask[::4], rules)
                    for k, variants in estimates.items()
                    for v, data in variants.items()
                },
            }
        )
    return halves, rows


def check_capital10(extension, phones, out):
    """Apply the earlier upper-only calibration to the newly matched person and clocks."""
    if out.exists():
        raise FileExistsError(out)
    frozen_path = EVIDENCE / "capital10_phone_confirmation.json"
    frozen = read(frozen_path)
    optical_path = extension / "02_markerbased_data/10/Squat.trc"
    if sha256(optical_path) != frozen["optical_sha256"]:
        raise ValueError("External optical prefix changed")
    seconds = 12
    upper, legs, signals = source_optical(optical_path, seconds)
    rules = load_config(RULES).rules
    joints = (5, 6, 7, 8, 9, 10, *COCO)
    views = {}
    for view in ("front", "side"):
        member = f"03_markerless_data/10/{view}/Squat.csv"
        path = phones / member
        if sha256(path) != frozen["input_files"][member]["sha256"]:
            raise ValueError("External phone prefix changed")
        data = (
            camera(path, "10", seconds, joints=joints)
            if view == "front"
            else side_camera(path, "10", seconds)[:, joints]
        )
        paired = frozen["views"][view]
        if not paired["clock"]["accepted"]:
            raise ValueError("Unavailable phone clock")
        cycles = [(*r["phone_frames"], *r["optical_frames"]) for r in paired["matched"]]
        halves, rows = camera_check(
            data, paired["clock"]["lag_frames"], upper, legs, cycles, signals, rules
        )
        views[view] = {"clock": paired["clock"], "halves": halves, "repetitions": rows}
        print(
            view,
            [
                [kind for kind, r in half["models"].items() if r["passed"]]
                for half in halves
            ],
        )
    write_json(
        out,
        {
            "calibration_plan_sha256": sha256(PLAN),
            "matched_phones_sha256": sha256(frozen_path),
            "views": views,
        },
    )


def run(out):
    if out.exists():
        raise FileExistsError(out)
    rules = load_config(RULES).rules
    side = read(EVIDENCE / "side_final.json")
    matches = phone_matches()
    initial = read(OLD / "dual_results.json")
    extra = read(OLD / "dual_error_screen.json")
    calibration, rows = {}, []
    for person, sec in WINDOWS.items():
        side_file, opt_file = source_files(person, False)
        upper, legs, signals = source_optical(opt_file, sec)
        relative = f"03_markerless_data/{person}/front/Squat.csv"
        front_file = (CACHE if sec == 30 else CACHE / "first_12s") / relative
        expected = (
            initial["source_prefixes"] if sec == 30 else extra["confirmation_sha"]
        )[relative]["sha256"]
        if sha256(front_file) != expected:
            raise ValueError("Unverified front phone")
        for tag in ("front", "side"):
            if tag == "front":
                raw = camera(front_file, person, sec, joints=(5, 6, 7, 8, 9, 10, *COCO))
                old = initial if sec == 30 else extra["confirmation"]
                qa = next(r["clock"] for r in old["subjects"] if r["person"] == person)
                cycles = [
                    (a, b, lo, hi)
                    for (p, a, b), (lo, hi) in matches.items()
                    if p == person
                ]
            else:
                raw = side_camera(side_file, person, sec)[:, [5, 6, 7, 8, 9, 10, *COCO]]
                qa = next(r["clock"] for r in side["people"] if r["person"] == person)
                cycles = [
                    (r["first"], r["last"], *r["optical_frames"])
                    for r in side["repetitions"]
                    if r["group"] == person
                ]
            if not qa["accepted"]:
                raise ValueError("Previously frozen clock was unavailable")
            halves, items = camera_check(
                raw, qa["lag_frames"], upper, legs, cycles, signals, rules
            )
            calibration[person + "/" + tag] = {
                "clock_lag_frames": qa["lag_frames"],
                "sha256": [
                    sha256(opt_file),
                    sha256(front_file if tag == "front" else side_file),
                ],
                "halves": halves,
            }
            rows.extend({"person": person, "view": tag, **r} for r in items)
    scores = {}
    for tag in ("front", "side"):
        part = [r for r in rows if r["view"] == tag]
        scores[tag] = {
            k: summarize(
                [
                    (
                        r["reference"],
                        r["methods"][k]["decision"],
                        (r["frames"][1] - r["frames"][0]) / 30,
                        r["person"],
                    )
                    for r in part
                ]
            )
            for k in part[0]["methods"]
        }
    out.mkdir(parents=True)
    path = out / "repetitions.jsonl"
    write_jsonl(path, rows)
    write_json(
        out / "summary.json",
        {
            "plan_sha256": sha256(PLAN),
            "repetitions_sha256": sha256(path),
            "camera_checks": calibration,
            "scores": scores,
        },
    )
    for k, part in calibration.items():
        print(
            k,
            [
                [n for n, v in h["models"].items() if v["passed"]]
                for h in part["halves"]
            ],
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--capital10-extension", type=Path)
    parser.add_argument("--capital10-phones", type=Path)
    args = parser.parse_args()
    if bool(args.capital10_extension) != bool(args.capital10_phones):
        parser.error("Capital 10 requires both the optical and phone cache paths")
    if args.capital10_phones:
        check_capital10(args.capital10_extension, args.capital10_phones, args.out)
    else:
        run(args.out)
