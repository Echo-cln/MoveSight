"""Evaluate a within-rep knee-spacing cue across sources and torso change across instruments."""

import argparse
from math import ceil
from pathlib import Path

import numpy as np
from run_c_candidate_study import PEOPLE
from study_c_external_depth import calibrate
from study_c_grouped_floor import score
from study_c_rotation_order import OUT, axis_product, sources
from study_c_side_camera_squat import streak
from study_c_side_pushups import ROOT, load_config, read, write_json
from study_c_thigh_transfer import ANCHORS, consensus
from validate_c_ec3d import PLAN, anatomical_planes, sequences

from movesight.coaching.knee_spacing import measure_spacing
from movesight.coaching.research import _prepare
from movesight.coaching.vertical_depth import classify_depth


def knee_feature(xy, valid, width, first):
    n = len(xy)
    meas = measure_spacing(xy, valid, width, first)
    if meas["spacing"] is None:
        return {"value": None, "reason": meas["reason"]}
    hip = xy[:, 0, 0] - xy[:, 1, 0]
    ankle = xy[:, 4, 0] - xy[:, 5, 0]
    good = (
        valid.all(axis=1)
        & (abs(hip) >= max(5, 0.02 * width))
        & (abs(ankle) >= max(5, 0.02 * width))
        & (hip * ankle > 0)
    )
    ratios = np.divide(
        abs(xy[:, 2, 0] - xy[:, 3, 0]), abs(ankle), out=np.full(n, np.nan), where=good
    )
    edge = max(3, ceil(0.15 * n))
    anchors = []
    for part in (ratios[:edge], ratios[-edge:]):
        seen = part[np.isfinite(part)]
        if len(seen) < max(3, 0.75 * edge):
            return {"value": None, "reason": "missing_standing_legs"}
        anchors.append(float(np.median(seen)))
    upright = np.mean(anchors)
    turn = meas["window_first"] - first + 2
    if (
        not edge <= turn < n - edge
        or upright <= 0
        or abs(anchors[0] - anchors[1]) > 0.25 * upright
    ):
        return {"value": None, "reason": "unstable_endpoints"}
    return {
        "value": float(1 - meas["spacing"] / upright),
        "reason": None,
        "standing": anchors,
        "bottom": meas["spacing"],
        "bottom_frames": [meas["window_first"], meas["window_last"]],
    }


def knee_sources():
    traces, _ = sequences(ROOT / "data/public/ec3d/data_3D.pickle", read(PLAN)["ec3d"])
    ec = []
    for person in sorted({k[0] for k in traces}):
        keys = sorted(k for k in traces if k[0] == person and k[1] in (1, 3))
        supports = [k for k in keys if k[1] == 1][:2]
        planes = anatomical_planes([traces[k][1] for k in supports])
        for key in (k for k in keys if k not in supports):
            first, points, _ = traces[key]
            xy = (points @ planes)[:, [12, 9, 13, 10, 14, 11]][:, :, [0, 2]]
            feature = knee_feature(xy, np.isfinite(xy).all(axis=2), 1000, first)
            ec.append(
                {
                    "group": person,
                    "trial": list(key),
                    "truth": "pass" if key[1] == 1 else "fail",
                    "feature": feature,
                }
            )
    native = []
    reps, _ = _prepare(ROOT / "data/public/rehab26", list(PEOPLE), "research")
    for rep in reps:
        if rep.check != "squat_knee_alignment" or rep.view != "front":
            continue
        poses = [p for p, _ in rep.samples]
        w, h = poses[0].meta.width, poses[0].meta.height
        pts = np.full((len(poses), 6, 3), np.nan)
        for i, p in enumerate(poses):
            for j, k in enumerate((23, 24, 25, 26, 27, 28)):
                joint = p.landmarks[k]
                if joint is not None:
                    pts[i, j] = joint.x, joint.y, joint.visibility
        ok = (
            np.isfinite(pts).all(axis=2)
            & (pts[:, :, 2] >= 0.60)
            & (pts[:, :, 2] <= 1)
            & ((pts[:, :, :2] >= 0) & (pts[:, :, :2] <= 1)).all(axis=2)
        )
        feature = knee_feature(pts[:, :, :2] * [w, h], ok, w, poses[0].meta.frame_id)
        native.append(
            {
                "group": rep.person,
                "trial": rep.identity,
                "truth": rep.truth,
                "feature": feature,
            }
        )
    result = {}
    for name, train, test in (
        ("ec3d_to_rehab26", ec, native),
        ("rehab26_to_ec3d", native, ec),
    ):
        cut = calibrate(train)
        for row in test:
            row["prediction"] = classify_depth(row["feature"], cut["low"], cut["high"])
        result[name] = {
            "limits": cut,
            "train_people": sorted({r["group"] for r in train}),
            **details(test),
        }
    return result


def details(rows):
    def report(items):
        return score(
            [r["truth"] for r in items],
            [r["prediction"] for r in items],
            ("pass", "fail"),
        )

    return {
        "metrics": report(rows),
        "people": {
            p: report([r for r in rows if r["group"] == p])
            for p in sorted({r["group"] for r in rows})
        },
        "rows": rows,
    }


def pitch_change(values, hz, rules):
    n = 1 + ceil(hz * rules.stable_window_ms / 1000)
    if len(values) < n or not np.isfinite(values).all():
        return {"verdict": "unknown", "reason": "missing_pitch"}
    delta = (values[:n] - values[0] + 180) % 360 - 180
    if np.ptp(delta) > rules.baseline_max_spread_deg:
        return {"verdict": "unknown", "reason": "unstable_start"}
    change = np.abs((values - values[0] - np.median(delta) + 180) % 360 - 180)
    ms = streak(change >= rules.squat_torso_fail_min_deg, hz)
    verdict = (
        "fail"
        if ms >= rules.stable_window_ms
        else "pass"
        if (change <= rules.squat_torso_pass_max_deg).all()
        else "unknown"
    )
    return {
        "verdict": verdict,
        "max_change_deg": round(float(change.max()), 4),
        "sustained_ms": round(ms, 3),
    }


def native_shoulders(pos, ang, order):
    offsets = pos.reshape(-1, 22, 3)
    angles = ang.reshape(-1, 22, 3)
    root = axis_product(angles[:, 0], order)
    xyz = offsets[:, 0]
    rotation = root
    for j in (1, 2):
        xyz = xyz + (rotation @ offsets[:, j, :, None])[:, :, 0]
        rotation = rotation @ axis_product(angles[:, j], order)
    shoulders = []
    for collar, arm in ((6, 7), (10, 11)):
        joint = xyz + (rotation @ offsets[:, collar, :, None])[:, :, 0]
        shoulders.append(
            joint
            + (
                rotation
                @ axis_product(angles[:, collar], order)
                @ offsets[:, arm, :, None]
            )[:, :, 0]
        )
    hips = [offsets[:, 0] + (root @ offsets[:, j, :, None])[:, :, 0] for j in (14, 18)]
    return np.mean(shoulders, axis=0) - np.mean(hips, axis=0)


def torso_sources(side_path):
    cfg = load_config(ROOT / "configs/experimental_shoulder_travel.json").rules
    order = read(OUT / "ui_reviewed.json")["selection"]["chosen"]
    rows = []
    for panel in ("reviewed", "confirmation"):
        for (form, person, rep), files in sorted(sources(panel, False, False).items()):
            pos, ang = [np.loadtxt(f, delimiter=",") for f in files[:2]]
            torso = native_shoulders(pos, ang, order)
            pred = pitch_change(
                np.degrees(np.arctan2(torso[:, 2], torso[:, 1])), 30, cfg
            )
            markers = np.loadtxt(files[2], delimiter=",").reshape(-1, 39, 3)
            markers[(markers == 0).all(axis=2)] = np.nan
            front, rear, shoulder = [
                markers[:, j].mean(axis=1) for j in ([23, 24], [25, 26], [9, 16])
            ]
            forward = front[:, :2] - rear[:, :2]
            size = np.linalg.norm(forward, axis=1)
            axis = np.divide(
                forward,
                size[:, None],
                out=np.full_like(forward, np.nan),
                where=size[:, None] > 1.0,
            )
            ref = {}
            for label, hip in zip(
                ANCHORS, ((front + rear) / 2, front, rear), strict=True
            ):
                v = shoulder - hip
                pitch = np.degrees(np.arctan2((v[:, :2] * axis).sum(axis=1), v[:, 2]))
                ref[label] = pitch_change(pitch, 100, cfg)
            rows.append(
                {
                    "group": person,
                    "trial": [form, rep],
                    "camera": pred,
                    "reference": ref,
                    "truth": consensus(r["verdict"] for r in ref.values()),
                    "prediction": pred["verdict"],
                }
            )
    phone = []
    for r in read(side_path)["repetitions"]:
        check = "squat_torso_control"
        ref = {k: v[check] for k, v in r["reference"].items()}
        phone.append(
            {
                "group": r["group"],
                "frames": [r["first"], r["last"]],
                "reference": ref,
                "truth": consensus(ref.values()),
                "prediction": r["compatible_canvas_consensus"][check],
            }
        )
    return {"ui_native_pitch": details(rows), "capital_side_phone": details(phone)}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--side-study", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    if args.out.exists():
        p.error("Use a new output file")
    result = {"knee": knee_sources(), "torso": torso_sources(args.side_study)}
    write_json(args.out, result)
    for check, studies in result.items():
        for name, s in studies.items():
            print(check, name, s["metrics"]["confusion"], s["metrics"]["macro_f1"])
