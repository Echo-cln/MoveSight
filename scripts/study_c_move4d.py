"""Compare pose-based squat decisions with anatomical landmarks from the same Move4D scans."""

import argparse
from itertools import pairwise
from pathlib import Path

import numpy as np
from fetch_c_move4d import PLAN
from study_c_bilateral_shortening import score as frontal_score
from study_c_grouped_floor import score
from study_c_grouped_symmetry import feature as frontal_feature
from study_c_grouped_symmetry import predict as frontal_predict
from study_c_knee_torso_effectiveness import pitch_change
from study_c_rotation_order import band, knee_gap
from study_c_side_pushups import ROOT, load_config, read, sha256, write_json
from study_c_thigh_transfer import consensus, optical_parallel, rate

from movesight.coaching.vertical_depth import vertical_depth, vertical_excursion

EVIDENCE = ROOT / "docs/C/evidence/effectiveness"
LEGS = [23, 24, 25, 26, 27, 28]
TASKS = ("depth", "symmetry", "torso")


def table(path, manifest):
    if sha256(path) != manifest[path.name]["sha256"]:
        raise ValueError("Changed original table: " + path.name)
    lines = path.read_text(encoding="utf-8").splitlines()
    rate_hz, _, frames, markers, units, *_ = lines[2].split()
    names = lines[3].split()[2:]
    data = np.loadtxt(path, skiprows=6)
    hz = float(rate_hz)
    if (
        units != "m"
        or hz != 30
        or len(names) != int(markers)
        or len(set(names)) != len(names)
        or data.shape != (int(frames), 2 + 3 * len(names))
    ):
        raise ValueError("Unsupported TRC header")
    if not np.array_equal(data[:, 0], np.arange(len(data))) or not np.allclose(
        data[:, 1], data[:, 0] / hz, atol=1e-7
    ):
        raise ValueError("Noncontiguous source clock")
    xyz = data[:, 2:].reshape(-1, len(names), 3)
    xyz[(xyz == -1).all(axis=2)] = np.nan
    return names, xyz, hz


def groups(mask):
    indices = np.flatnonzero(mask)
    return [
        r for r in np.split(indices, np.flatnonzero(np.diff(indices) > 1) + 1) if len(r)
    ]


def cycles(kp, hz):
    height = (kp[:, 23:25, 1] - kp[:, 27:29, 1]).mean(axis=1)
    good = np.isfinite(height)
    reps = []
    if not good.any():
        return [], {"reason": "no_height"}
    upright = float(np.nanquantile(height, 0.95))
    floor = float(np.nanquantile(height, 0.05))
    level = floor + 0.65 * (upright - floor)
    for block in groups(good):
        runs = groups(height[block] >= level)
        anchors = []
        for run in runs:
            high = block[run]
            if (len(high) - 1) / hz < 0.1:
                continue
            # Center of the observed standing plateau; endpoints may be clipped by the scan.
            top = high[height[high] >= height[high].max() - 0.015 * upright]
            anchors.append(int(top[len(top) // 2]))
        for first, last in pairwise(anchors):
            bottom = first + int(height[first : last + 1].argmin())
            # Each cycle has an observed high point on both sides and a real descent and rise.
            if (last - first) / hz >= 0.35 and min(
                height[first], height[last]
            ) - height[bottom] >= 0.05 * upright:
                reps.append([first, bottom, last])
    included = {i for a, _, b in reps for i in range(a, b + 1)}
    return reps, {
        "duration_frames": len(kp),
        "finite_height_frames": int(good.sum()),
        "unused_frames": len(kp) - len(included),
        "standing_m": upright,
        "bottom_m": floor,
        "standing_band_m": level,
    }


def unit_horizontal(v):
    v = np.array(v, dtype=float)
    v[1] = 0.0
    length = np.linalg.norm(v)
    if not np.isfinite(length) or length < 1e-8:
        raise ValueError("Unresolved horizontal axis")
    return v / length


def pitch(v, axis, hz, cfg):
    return pitch_change(np.degrees(np.arctan2(v @ axis, v[:, 1])), hz, cfg)


def measure_ref(al, names, hz, cfg):
    def pair(name):
        return al[:, [names.index("Lt_" + name), names.index("Rt_" + name)]]

    front, rear, troch = map(pair, ("ASIS", "PSIS", "Trochanterion"))
    hips = {
        "midpoint": (front + rear) / 2,
        "anterior": front,
        "posterior": rear,
        "trochanter": troch,
    }
    knee = (pair("Femoral_Lateral_Epicn") + pair("Femoral_Medial_Epicn")) / 2
    ankle = (pair("Lateral_Malleolus") + pair("Medial_Malleolus")) / 2
    shoulders = pair("Acromion").mean(axis=1)
    forward = unit_horizontal(np.median((front - rear).mean(axis=1), axis=0))
    ts = np.arange(len(al)) * 1000 / hz
    depth = optical_parallel(front, rear, knee, 1, hz)
    depth["trochanter"] = optical_parallel(troch, troch, knee, 1, hz)["midpoint"]
    symmetry = {
        k: band(knee_gap(np.concatenate((hi, knee, ankle), axis=1)), ts, cfg)
        for k, hi in hips.items()
    }
    torso = {
        k: pitch(shoulders - hi.mean(axis=1), forward, hz, cfg)
        for k, hi in hips.items()
    }
    return {"depth": depth, "symmetry": symmetry, "torso": torso}


def measure_kp(kp, first, hz, cfg, train):
    n = len(kp)
    ts = np.arange(n) * 1000 / hz
    leg = kp[:, LEGS]
    axis = unit_horizontal(np.median(kp[:, 11] - kp[:, 12], axis=0))
    forward = np.cross(axis, [0, 1, 0])
    # Fixed orthographic frontal view, 500 pixels per metre; separate from measured virtual camera detections.
    xy = np.stack((leg @ axis, -leg[:, :, 1]), axis=2) * 500
    f = frontal_feature(xy, np.isfinite(xy).all(axis=(1, 2)))
    learned, p = frontal_predict(train, [{"features": f}])[0]
    current = frontal_score(
        xy,
        np.concatenate((leg, np.ones((*leg.shape[:2], 1))), axis=2),
        first,
        cfg,
        width=1000,
    )["agreement_guard"]
    joint = pitch((kp[:, [11, 12]] - kp[:, [23, 24]]).mean(axis=1), forward, hz, cfg)
    source_ids = range(first, first + n)
    depth = []
    for s in (0, 1):
        hk = kp[:, [23 + s, 25 + s], 1]
        obs = [
            (hip - knee, hip) if np.isfinite((hip, knee)).all() else None
            for hip, knee in hk
        ]
        depth.append(vertical_excursion(source_ids, obs, thigh_only=True))
    return {
        "depth": consensus(rate(data) for data in depth),
        "symmetry": current["verdict"],
        "torso": joint["verdict"],
        "depth_features": depth,
        "frontal_projection": current,
        "frontal_learned": learned,
        "probability": p,
        "kp3d_symmetry": band(knee_gap(leg), ts, cfg),
        "torso_feature": joint,
    }


def native_views(data, first, last, kp, hz, cfg, train):
    out = {}
    for view, cam in data["views"].items():
        obs = sorted(
            (
                r
                for r in data["records"]
                if r["camera"] == cam and first <= r["frame"] <= last
            ),
            key=lambda r: r["frame"],
        )
        if [r["frame"] for r in obs] != list(range(first, last + 1)):
            raise ValueError("Missing native view observation")
        raw = np.array([r["keypoints_scores"] or [np.nan] * 99 for r in obs]).reshape(
            -1, 33, 3
        )
        mats = np.array([r["proj_matrix"] or [np.nan] * 12 for r in obs]).reshape(
            -1, 3, 4
        )
        # Square images, principal point at centre. Matrices can follow the mesh from one frame to the next.
        optical = mats[:, 2, :3]
        center = (mats[:, :2, :3] * optical[:, None, :]).sum(axis=2) / (optical**2).sum(
            axis=1
        )[:, None]
        if np.any(abs(center[:, 0] - center[:, 1]) > 0.01):
            raise ValueError("Non-square camera calibration")
        xy = raw[:, :, :2]
        reliable = (
            (raw[:, :, 2] >= 0.60)
            & np.isfinite(raw).all(axis=2)
            & (xy >= 0).all(axis=2)
            & (xy <= 2 * center[:, None, :] + 1).all(axis=2)
        )
        raw[~reliable] = np.nan
        if "source_image_row_id" in obs[0]:
            joints = [11, 12, *LEGS]
            xyz = np.concatenate(
                (kp[:, joints], np.ones((len(kp), len(joints), 1))), axis=2
            )
            uvw = xyz @ mats.transpose(0, 2, 1)
            residual = np.linalg.norm(
                uvw[:, :, :2] / uvw[:, :, 2:] - raw[:, joints, :2], axis=2
            )
            frac = residual / (2 * center[:, 0, None] + 1)
            finite = np.isfinite(residual)
            median_fraction = float(np.nanmedian(frac)) if finite.any() else None
            accepted = median_fraction is not None and median_fraction < 0.03
            out.setdefault("correspondence", {})[view] = {
                "calibration_id": cam,
                "image_row_id": obs[0]["source_image_row_id"],
                "observed_points": int(finite.sum()),
                "median_p90_px": np.nanpercentile(residual, [50, 90]).tolist()
                if finite.any()
                else None,
                "median_image_width_fraction": median_fraction,
                "verified": accepted,
            }
            if not accepted:
                names = (
                    ("symmetry", "frontal_learned")
                    if view == "front"
                    else ("depth", "torso")
                )
                out.update(dict.fromkeys(names, "unknown"))
                continue
        if view == "front":
            leg = raw[:, LEGS, :2]
            h = np.concatenate((kp[:, LEGS], np.ones((*leg.shape[:2], 1))), axis=2)
            current = frontal_score(
                leg, h, first, cfg, width=float(2 * np.median(center))
            )["agreement_guard"]
            f = frontal_feature(leg, reliable[:, LEGS].all(axis=1))
            y, prob = frontal_predict(train, [{"features": f}])[0]
            out.update(
                symmetry=current["verdict"],
                symmetry_reason=current["reason"],
                frontal_learned=y,
                probability=prob,
            )
        else:
            # Prefer the anatomically nearer hip from calibration, independent of the reference and rule outputs.
            dh = (mats[:, 2, :3] * (kp[:, 23] - kp[:, 24])).sum(axis=1)
            orient = np.sign((mats[:, 2, :3] * kp[:, 23]).sum(axis=1) + mats[:, 2, 3])
            near_sign = dh * orient
            usable = near_sign[np.isfinite(near_sign)]
            if not len(usable) or np.isclose(np.median(usable), 0):
                out.update(
                    side=None,
                    depth="unknown",
                    torso="unknown",
                    reason="unresolved_near_side",
                )
                continue
            side = int(np.median(usable) > 0)
            points = raw[:, [23 + side, 25 + side]].copy()
            points[:, :, :2] /= 2 * center[:, None, :] + 1
            depth = vertical_depth(
                range(first, last + 1), points.tolist(), thigh_only=True
            )
            v = raw[:, 11 + side, :2] - raw[:, 23 + side, :2]
            torso = pitch_change(np.degrees(np.arctan2(v[:, 0], -v[:, 1])), hz, cfg)
            out.update(
                depth=rate(depth),
                torso=torso["verdict"],
                depth_feature=depth,
                torso_feature=torso,
                side=("left", "right")[side],
            )
    return out


def study(cache, train_path, out, views_path, plan=PLAN):
    if out.exists():
        raise FileExistsError(out)
    cfg = load_config(ROOT / "configs/experimental_shoulder_travel.json").rules
    people = read(plan)["participants"]
    manifest = read(cache / "manifest.json")
    train = read(train_path)["rows"]
    views = read(views_path) if views_path else None
    screening = {}
    rows = []
    for person in people:
        file = next(cache.glob(f"TDB_{person}_*__SQUATS__AL.trc"))
        names, al, hz = table(file, manifest)
        kp_names, kp, k_hz = table(
            file.with_name(file.name.replace("__AL", "__KP3D")), manifest
        )
        if (
            hz != k_hz
            or len(al) != len(kp)
            or [kp_names[i] for i in LEGS]
            != [
                "left_hip",
                "right_hip",
                "left_knee",
                "right_knee",
                "left_ankle",
                "right_ankle",
            ]
        ):
            raise ValueError("Mismatched source markers")
        if (
            np.nanmedian(kp[:, 11:13, 1] - kp[:, 23:25, 1]) <= 0
            or np.nanmedian(kp[:, 23:25, 1] - kp[:, 27:29, 1]) <= 0
        ):
            raise ValueError("Source is not Y-up")
        reps, screen = cycles(kp, hz)
        screening[person] = dict(screen, complete_cycles=reps)
        for first, turn, last in reps:
            sl = slice(first, last + 1)
            references = measure_ref(al[sl], names, hz, cfg)
            row = {
                "person": person,
                "first": first,
                "bottom": turn,
                "last": last,
                "hz": hz,
                "references": references,
                "truth": {
                    k: consensus(v["verdict"] for v in options.values())
                    for k, options in references.items()
                },
                "multiview": measure_kp(kp[sl], first, hz, cfg, train),
            }
            if views is not None and person == "001":
                row["virtual_camera"] = native_views(
                    views, first, last, kp[sl], hz, cfg, train
                )
            rows.append(row)

    def report(sensor, field, task):
        selected = [r for r in rows if sensor in r]
        pred = [r[sensor][field] for r in selected]
        pred = [v["verdict"] if isinstance(v, dict) else v for v in pred]
        return score([r["truth"][task] for r in selected], pred, ("pass", "fail"))

    tables = {}
    for sensor in ("multiview", "virtual_camera"):
        if sensor == "virtual_camera" and not views:
            continue
        tables[sensor] = {t: report(sensor, t, t) for t in TASKS}
        tables[sensor]["frontal_learned"] = report(
            sensor, "frontal_learned", "symmetry"
        )
    tables["multiview"]["kp3d_symmetry"] = report(
        "multiview", "kp3d_symmetry", "symmetry"
    )
    write_json(
        out,
        {
            "plan_sha256": sha256(plan),
            "training_sha256": sha256(train_path),
            "sources": manifest,
            "virtual_views": {
                "ids": views["views"],
                "reduced_sha256": sha256(views_path),
                "file": views["filename"],
                "original_sha256": views["file_sha256"],
            }
            if views
            else None,
            "screening": screening,
            "rows": rows,
            "metrics": tables,
        },
    )
    print(
        len(rows),
        {k: {t: v["confusion"] for t, v in vs.items()} for k, vs in tables.items()},
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--train", type=Path, default=EVIDENCE / "symmetry_fit.json")
    parser.add_argument("--views", type=Path)
    parser.add_argument("--plan", type=Path, default=PLAN)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    study(args.cache, args.train, args.out, args.views, args.plan)
