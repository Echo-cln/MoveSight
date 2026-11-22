"""Estimate relative camera geometry from two synchronized phones and test against optical knees."""

import argparse
from itertools import product
from pathlib import Path

import numpy as np
from c_squat_optical_pelvis import capture_reference
from report_c_effectiveness import summarize
from study_c_ankle_grounded_knees import camera_decision, compatible_decision
from study_c_capital_cross_ankle import JOINTS, recordings, triangulate
from study_c_capital_upper_calibration import source_optical
from study_c_dual_squat import DIMS, camera
from study_c_frontal_knee_alignment import RULES
from study_c_profile_knee_transfer import clock, pixel_joints
from study_c_projection_knee_ambiguity import angle
from study_c_side_camera_squat import EVIDENCE, supported_sizes
from study_c_side_camera_squat import camera as side_camera
from study_c_side_pushups import ROOT, load_config, read, sha256, write_json
from study_c_temporal_optical_knees import signed_comparison

PLAN = ROOT / "configs/c_capital_camera_pair_geometry.json"
ALIGNMENT = ROOT / "configs/c_capital_camera_pair_alignment.json"
ESSENTIAL = ROOT / "configs/c_capital_essential_camera_pair.json"
REFIT = ROOT / "configs/c_capital_essential_refit.json"
LINKED = ROOT / "configs/c_capital_linked_leg_trajectory.json"
FOCAL_ARCHIVE = EVIDENCE / "capital_phone_pair_metric_focal_refit.json"
EARLIER = EVIDENCE / "capital_cross_ankle_stereo.json"
CALIBRATION = (0, 1, 2, 3, 4, 5, 6, 7, 10, 11)
METHODS = ("largest_canvas", "qualified_largest_canvas", "all_canvases")


def synchronize(front, side, lag_front, lag_side):
    """Express both views at the same front-frame index without wrapping missing times."""
    result = np.full((len(front), *side.shape[1:]), np.nan)
    index = np.arange(len(front)) + lag_front - lag_side
    valid = (index >= 0) & (index < len(side))
    result[valid] = side[index[valid]]
    return result


def training_pairs(front, side):
    scale = []
    for xy in (front, side):
        d = np.linalg.norm(xy[:, 6:8] - xy[:, 10:12], axis=-1)
        finite = d[np.isfinite(d) & (d >= 5)]
        scale.append(float(np.median(finite)) if finite.size else None)
    a, b = front[:, CALIBRATION], side[:, CALIBRATION]
    mask = np.isfinite(a).all(axis=-1) & np.isfinite(b).all(axis=-1)
    xy, uv = a[mask], b[mask]
    info = {
        "leg_scale_px": scale,
        "correspondences": len(xy),
        "joints_with_correspondences": int(mask.any(axis=0).sum()),
        "inliers": 0,
    }
    return xy, uv, info


def fit_epipolar(front, side, *, require_majority=True):
    import cv2

    xy, uv, info = training_pairs(front, side)
    scale = info["leg_scale_px"]
    if None in scale or len(xy) < 30 or info["joints_with_correspondences"] < 4:
        return None, info
    cv2.setRNGSeed(19)
    fundamental, mask = cv2.findFundamentalMat(
        xy, uv, cv2.FM_RANSAC, 0.02 * min(scale), 0.999, 5000
    )
    if (
        fundamental is None
        or fundamental.shape != (3, 3)
        or not np.isfinite(fundamental).all()
    ):
        return None, info
    inliers = mask.ravel().astype(bool)
    info["inliers"] = int(inliers.sum())
    if info["inliers"] < 8 or (require_majority and 2 * info["inliers"] < len(xy)):
        return None, info
    return (fundamental, xy[inliers], uv[inliers]), info


def intrinsic(size, factor=1.2):
    w, h = size
    f = factor * max(w, h)
    return np.array([[f, 0, w / 2], [0, f, h / 2], [0, 0, 1.0]])


def relative_cameras(solution, size_front, size_side):
    f, first, second = solution
    left, right = intrinsic(size_front), intrinsic(size_side)
    u, singular, vh = np.linalg.svd(right.T @ f @ left)
    if singular[1] <= 1e-12 * singular[0] or singular[0] == 0:
        return None, 0
    v = (singular[0] + singular[1]) / 2
    essential = u @ np.diag((v, v, 0.0)) @ vh
    return recover_metric(essential, first, second, left, right)


def recover_metric(essential, first, second, left, right):
    import cv2

    a = (first - left[:2, 2]) / left[0, 0]
    b = (second - right[:2, 2]) / right[0, 0]
    count, r, t, _, _ = cv2.recoverPose(essential, a, b, np.eye(3), distanceThresh=1e9)
    if count * 4 < len(a) * 3:
        return None, count
    return (
        left @ np.column_stack((np.eye(3), np.zeros(3))),
        right @ np.column_stack((r, t)),
    ), count


def reconstructed(front, side, solution, scales, sizes):
    cameras, count = (
        relative_cameras(solution, *sizes) if solution is not None else (None, 0)
    )
    return measure_angles(front, side, cameras, count, scales)


def measure_angles(front, side, cameras, count, scales):
    n = len(front)
    bilateral = np.full((n, 2), np.nan)
    info = {
        "cheirality_inliers": count,
        "visible_test_knees": [0, 0],
        "accepted_test_knees": [0, 0],
        "accepted_joints_hips_knees_ankles": [0] * 6,
        "accepted_leg_angles": [0, 0],
        "accepted_bilateral_angles": 0,
        "qualified": False,
    }
    knees_visible = np.isfinite(front[:, 8:10]).all(axis=-1) & np.isfinite(
        side[:, 8:10]
    ).all(axis=-1)
    info["visible_test_knees"] = knees_visible.sum(axis=0).tolist()
    if cameras is None:
        return bilateral, info
    xyz = triangulate(*cameras, front[:, 6:], side[:, 6:], *scales)
    available = np.isfinite(xyz).all(axis=-1)
    observed = available[:, 2:4].sum(axis=0)
    possible = knees_visible.sum(axis=0)
    angles = angle(xyz[:, :2], xyz[:, 2:4], xyz[:, 4:])
    measured = np.isfinite(angles)
    info["accepted_joints_hips_knees_ankles"] = available.sum(axis=0).tolist()
    info["accepted_leg_angles"] = measured.sum(axis=0).tolist()
    info["accepted_bilateral_angles"] = int(measured.all(axis=1).sum())
    info["accepted_test_knees"] = observed.tolist()
    info["qualified"] = bool(
        (possible >= 10).all() and (observed * 4 >= possible * 3).all()
    )
    return angles, info


def fit_metric(pairs, sizes, factors, *, refine=False):
    """Estimate a metric relative pose directly, with no projection of a pixel F matrix."""
    import cv2

    xy, uv, info = pairs
    scales = info["leg_scale_px"]
    if None in scales or len(xy) < 30 or info["joints_with_correspondences"] < 4:
        return None, 0, 0
    left, right = (intrinsic(s, f) for s, f in zip(sizes, factors, strict=True))
    a = (xy - left[:2, 2]) / left[0, 0]
    b = (uv - right[:2, 2]) / right[0, 0]
    threshold = 0.02 * min(scales[0] / left[0, 0], scales[1] / right[0, 0])
    cv2.setRNGSeed(19)
    e, mask = cv2.findEssentialMat(a, b, np.eye(3), cv2.RANSAC, 0.999, threshold, 1000)
    if e is None or e.shape != (3, 3) or not np.isfinite(e).all():
        return None, 0, 0
    inliers = mask.ravel().astype(bool)
    n = int(inliers.sum())
    if n < 8:
        return None, 0, n
    if refine:
        from c_phone_pose_refit import refined_essential

        e = refined_essential(e, a[inliers], b[inliers], threshold)
        if e is None:
            return None, 0, n
    cameras, count = recover_metric(e, xy[inliers], uv[inliers], left, right)
    return cameras, count, n


def focal_score(cameras, front, side, scales):
    a, b = front[:, CALIBRATION], side[:, CALIBRATION]
    pairs = np.isfinite(a).all(axis=-1) & np.isfinite(b).all(axis=-1)
    visible = pairs.sum(axis=0)
    supported = visible >= 5
    if cameras is None or supported.sum() < 6:
        return None
    points = triangulate(*cameras, a, b, *scales)
    hits = np.isfinite(points).all(axis=-1).sum(axis=0)
    return float(np.mean(hits[supported] / visible[supported]))


def calibrated_geometry(front, side, train, test, sizes, search, refine):
    factors = (1.2, 1.2)
    options = []
    if search:
        inner = training_pairs(front[train[::2]], side[train[::2]])
        validation = train[1::2]
        ranked = []
        for pair in product((0.7, 1.2, 1.8), repeat=2):
            cameras, _, _ = fit_metric(inner, sizes, pair)
            quality = focal_score(
                cameras, front[validation], side[validation], inner[2]["leg_scale_px"]
            )
            options.append({"focal_factors": pair, "joint_validation": quality})
            if quality is not None:
                deviation = sum(abs(np.log(f / 1.2)) for f in pair)
                ranked.append((-quality, deviation, pair))
        factors = min(ranked)[-1] if ranked else None
    pairs = training_pairs(front[train], side[train])
    cameras, count, n = (
        fit_metric(pairs, sizes, factors, refine=refine) if factors else (None, 0, 0)
    )
    values, quality = measure_angles(
        front[test], side[test], cameras, count, pairs[2]["leg_scale_px"]
    )
    quality.update(
        focal_factors=factors, calibration_inliers=n, inner_candidates=options
    )
    return values, quality


def epipolar_validation(f, front, side, scales):
    """Normalize each view's held-out distance to its own epipolar line and leg scale."""
    a, b = front[:, CALIBRATION], side[:, CALIBRATION]
    l = np.concatenate((a, np.ones((*a.shape[:2], 1))), axis=-1)
    r = np.concatenate((b, np.ones((*b.shape[:2], 1))), axis=-1)
    line_right, line_left = l @ f.T, r @ f
    numerator = abs(np.sum(r * line_right, axis=-1))
    terms = []
    for line, scale in ((line_right, scales[1]), (line_left, scales[0])):
        denom = np.linalg.norm(line[..., :2], axis=-1) * scale
        terms.append(
            np.divide(
                numerator, denom, where=denom > 1e-14, out=np.full_like(denom, np.nan)
            )
        )
    paired = (terms[0] + terms[1]) / 2
    medians = [
        np.median(x[np.isfinite(x)]) for x in paired.T if np.isfinite(x).sum() >= 5
    ]
    return float(np.median(medians)) if len(medians) >= 6 else None


def side_alignment(front, raw_side, lags, train):
    candidates, rank = [], []
    fitting, validation = train[::2], train[1::2]
    for swapped, shift in product((False, True), range(-3, 4)):
        ordered = raw_side[:, np.arange(len(JOINTS)) ^ 1] if swapped else raw_side
        side = synchronize(front, ordered, lags[0] + shift, lags[1])
        f, info = fit_epipolar(front[fitting], side[fitting], require_majority=False)
        err = (
            epipolar_validation(
                f[0], front[validation], side[validation], info["leg_scale_px"]
            )
            if f
            else None
        )
        candidates.append(
            {
                "swap": swapped,
                "side_offset": shift,
                "inner_median_epipolar_fraction": err,
            }
        )
        if err is not None:
            rank.append((err, swapped, abs(shift), shift))
    if not rank:
        return np.full_like(front, np.nan), {"chosen": None, "candidates": candidates}
    err, swapped, _, shift = min(rank)
    side = raw_side[:, np.arange(len(JOINTS)) ^ 1] if swapped else raw_side
    return synchronize(front, side, lags[0] + shift, lags[1]), {
        "chosen": {
            "swap": swapped,
            "side_offset": shift,
            "inner_median_epipolar_fraction": err,
        },
        "candidates": candidates,
    }


def stereo_streams(person, sec, views, rules, policy):
    first = camera(views["front"][0], person, sec, joints=JOINTS)
    second = side_camera(views["side"][0], person, sec)[:, JOINTS]
    sizes = [supported_sizes(raw, rules)[0] for raw in (first, second)]
    if not all(sizes):
        raise ValueError("Previously compatible phone image sizes changed")
    pixels = []
    for raw in (first, second):
        xy, good = pixel_joints(raw, DIMS[-1], False)
        pixels.append(np.where(good[..., None], xy, np.nan))
    front = pixels[0]
    lags = views["front"][1], views["side"][1]
    registered_side = synchronize(front, pixels[1], *lags)
    idx = np.arange(len(front))
    size_pairs = list(product(*sizes))
    guarded = {key: np.full((len(front), 2), np.nan) for key in size_pairs}
    largest = np.full_like(next(iter(guarded.values())), np.nan)
    largest_pair = (max(sizes[0]), max(sizes[1]))
    diagnostics = []
    linked = policy == "linked_legs"
    direct = policy.startswith("metric_") or linked
    if linked:
        from c_linked_leg_trajectory import linked_angles

        frozen = read(FOCAL_ARCHIVE)["cameras"][person]
        for view, (path, lag) in views.items():
            if frozen["phones"][view] != {"sha256": sha256(path), "lag": lag}:
                raise ValueError(
                    "Held-half geometry is from a different phone or clock"
                )
    for half, test in enumerate(np.array_split(idx, 2)):
        train = idx[((idx < test[0]) | (idx > test[-1]))][::3]
        side, pairing = registered_side, {}
        if policy == "image_alignment":
            side, pairing = side_alignment(front, pixels[1], lags, train)
        if direct:
            summary = training_pairs(front[train], side[train])[2]
            summary.pop("inliers")
        else:
            solution, summary = fit_epipolar(
                front[train], side[train], require_majority=policy == "original"
            )
        if pairing:
            summary["alignment"] = pairing
        geometry = {}
        for key in size_pairs:
            sf, ss = key
            canvas = f"{sf[0]}x{sf[1]}_{ss[0]}x{ss[1]}"
            if linked:
                h = frozen["halves"][half]
                if h["test_front_frames"] != [test[0], test[-1]]:
                    raise ValueError("Held-half boundaries changed")
                archived = h["canvas_pairs"][canvas]
                factors = archived["focal_factors"]
                pairs = training_pairs(front[train], side[train])
                scales = pairs[2]["leg_scale_px"]
                cams, count, n = (
                    fit_metric(pairs, key, factors, refine=True)
                    if factors
                    else (None, 0, 0)
                )
                _, quality = measure_angles(
                    front[test], side[test], cams, count, scales
                )
                quality.update(calibration_inliers=n, focal_factors=factors)
                if any(archived[k] != v for k, v in quality.items()):
                    raise ValueError(
                        "The earlier raw camera qualification did not reproduce"
                    )
                values, detail = linked_angles(front, side, train, test, cams, scales)
                quality["linked_trajectory"] = detail
            elif direct:
                values, quality = calibrated_geometry(
                    front,
                    side,
                    train,
                    test,
                    key,
                    "focal" in policy,
                    policy.endswith("_refit"),
                )
            else:
                values, quality = reconstructed(
                    front[test], side[test], solution, summary["leg_scale_px"], key
                )
            geometry[canvas] = quality
            if key == largest_pair:
                largest[test] = values
            if quality["qualified"]:
                guarded[key][test] = values
        diagnostics.append(
            {
                "test_front_frames": [int(test[0]), int(test[-1])],
                "training": summary,
                "canvas_pairs": geometry,
            }
        )
    return largest, guarded, largest_pair, diagnostics


def strict_consensus(votes, times, mask, rules):
    result = compatible_decision(votes, times, mask, rules)
    if result["decision"] != "fail" or not result["windows_ms"]:
        verdict = "unknown" if result["decision"] == "fail" else result["decision"]
        result = {"decision": verdict, "windows_ms": []}
        result.update(signed_comparison(result, mask, times, rules))
    return result


def run(extension, phones, out, policy="original"):
    import cv2

    if out.exists():
        raise FileExistsError(out)
    rules = load_config(RULES).rules
    previous = {(r["person"], *r["frames"]): r for r in read(EARLIER)["rows"]}
    rows, cameras = [], {}
    for person, sec, optical, views, reps in recordings(extension, phones):
        largest, guarded, key, diagnostics = stereo_streams(
            person, sec, views, rules, policy
        )
        cameras[person] = {
            "halves": diagnostics,
            "phones": {
                view: {"sha256": sha256(p), "lag": lag}
                for view, (p, lag) in views.items()
            },
            "optical_sha256": sha256(optical),
        }
        _, _, signals = source_optical(optical, sec)
        for rep in reps:
            a, b = rep["frames"]
            lo, hi = rep["optical_frames"]
            if (lo, hi) != (
                4 * (a + views["front"][1]),
                4 * (b + 1 + views["front"][1]) - 1,
            ):
                raise ValueError("Previously accepted clock alignment changed")
            ref, mark, _ = capture_reference(signals, lo, hi, 120, rules)
            truth = ref["anatomical"]["agreement"]["verdict"]
            mark, times = mark[::4], clock(a, b)
            old = previous.pop((person, a, b))
            if (
                truth != old["truth"]
                or (np.flatnonzero(mark) + a).tolist()
                != old["native_active_phone_frames"]
            ):
                raise ValueError("Optical reference or sampling window changed")
            sl = slice(a, b + 1)
            calibrated = {
                k: camera_decision(x[sl], times, mark, rules)
                for k, x in guarded.items()
            }
            methods = {
                "largest_canvas": camera_decision(largest[sl], times, mark, rules),
                "qualified_largest_canvas": calibrated[key],
                "all_canvases": strict_consensus(
                    list(calibrated.values()), times, mark, rules
                ),
            }
            observed = {
                "largest_canvas": np.isfinite(largest[sl]).all(axis=-1),
                "qualified_largest_canvas": np.isfinite(guarded[key][sl]).all(axis=-1),
                "all_canvases": np.stack(
                    [np.isfinite(x[sl]).all(axis=-1) for x in guarded.values()]
                ).all(axis=0),
            }
            for method, result in methods.items():
                result["observed_reference_active_frames"] = int(
                    ((mark != 0) & observed[method]).sum()
                )
            rows.append(
                {
                    "person": person,
                    "frames": [a, b],
                    "reference": truth,
                    "methods": methods,
                    "canvas_decisions": {
                        f"{u[0]}x{u[1]}_{v[0]}x{v[1]}": x["decision"]
                        for (u, v), x in calibrated.items()
                    },
                    "canvas_observations": {
                        f"{u[0]}x{u[1]}_{v[0]}x{v[1]}": {
                            **x,
                            "observed_reference_active_frames": int(
                                (
                                    (mark != 0)
                                    & np.isfinite(guarded[u, v][sl]).all(axis=-1)
                                ).sum()
                            ),
                        }
                        for (u, v), x in calibrated.items()
                        if any(x["observed_legs"])
                    },
                }
            )
    if previous or len(rows) != 38:
        raise ValueError("Incomplete real phone episodes")
    tables = {}
    for method in METHODS:
        s = summarize(
            [
                (
                    r["reference"],
                    r["methods"][method]["decision"],
                    (r["frames"][1] - r["frames"][0]) / 30,
                    r["person"],
                )
                for r in rows
            ]
        )
        active = [r["methods"][method] for r in rows if r["reference"] == "fail"]
        for field in (
            "same_side_frames",
            "opposite_side_frames",
            "sustained_same_side",
            "observed_reference_active_frames",
            "native_reference_active_camera_frames",
        ):
            s[field] = sum(r[field] for r in active)
        s["sustained_same_side_with_emitted_fail"] = sum(
            r["decision"] == "fail" and r["sustained_same_side"] for r in active
        )
        tables[method] = s
        print(
            method,
            s["macro_f1"],
            s["confusion"],
            s["observed_reference_active_frames"],
            s["same_side_frames"],
        )
    plans = {"plan_sha256": sha256(PLAN)}
    if policy == "linked_legs":
        plans.update(
            policy=policy,
            linked_plan_sha256=sha256(LINKED),
            focal_archive_sha256=sha256(FOCAL_ARCHIVE),
        )
    elif policy != "original":
        field, path = (
            ("metric_plan_sha256", ESSENTIAL)
            if policy.startswith("metric_")
            else ("alignment_plan_sha256", ALIGNMENT)
        )
        plans.update({field: sha256(path), "policy": policy})
    if policy.endswith("_refit"):
        plans["refit_plan_sha256"] = sha256(REFIT)
    write_json(
        out,
        {
            **plans,
            "prior_sha256": sha256(EARLIER),
            "opencv": cv2.__version__,
            "cameras": cameras,
            "tables": tables,
            "rows": rows,
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capital-extension", type=Path, required=True)
    parser.add_argument("--phones", type=Path, required=True)
    parser.add_argument(
        "--policy",
        choices=(
            "original",
            "bypass_majority",
            "image_alignment",
            "metric_fixed",
            "metric_focal",
            "metric_fixed_refit",
            "metric_focal_refit",
            "linked_legs",
        ),
        default="original",
    )
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    run(args.capital_extension, args.phones, args.out, args.policy)
