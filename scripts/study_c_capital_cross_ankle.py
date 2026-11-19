"""Check Capital's camera geometry with one ankle withheld, then test paired phone poses."""

import argparse
import json
from pathlib import Path

import numpy as np
from c_squat_optical_pelvis import capture_reference
from fetch_c_dual_prefixes import CACHE
from report_c_effectiveness import summarize
from study_c_ankle_grounded_knees import camera_decision
from study_c_capital_upper_calibration import residuals, source_optical
from study_c_dual_squat import COCO, DIMS, camera
from study_c_frontal_knee_alignment import RULES
from study_c_profile_knee_transfer import clock, pixel_joints
from study_c_projection_knee_ambiguity import angle, fit_camera, project, quantiles
from study_c_side_camera_squat import EVIDENCE, WINDOWS, source_files
from study_c_side_camera_squat import camera as side_camera
from study_c_side_pushups import ROOT, load_config, read, sha256, write_json

PLAN = ROOT / "configs/c_capital_cross_ankle_camera.json"
EARLIER = EVIDENCE / "capital_upper_calibration"
PHONE10 = EVIDENCE / "capital10_phone_confirmation.json"
JOINTS = (5, 6, 7, 8, 9, 10, *COCO)
ANCHORS = ("left", "right")
LEG = ("hip", "knee", "ankle")


def recordings(extension, phones):
    old = read(EARLIER / "summary.json")
    rows = EARLIER / "repetitions.jsonl"
    if sha256(rows) != old["repetitions_sha256"]:
        raise ValueError("The previous clock-aligned repetitions changed")
    prior = [json.loads(line) for line in rows.read_text(encoding="utf8").splitlines()]
    for person, sec in WINDOWS.items():
        side, optical = source_files(person, False)
        cache = CACHE if sec == 30 else CACHE / "first_12s"
        front = cache / f"03_markerless_data/{person}/front/Squat.csv"
        views = {}
        for view, path in (("front", front), ("side", side)):
            info = old["camera_checks"][person + "/" + view]
            if [sha256(optical), sha256(path)] != info["sha256"]:
                raise ValueError("Previously checked phone or optical source changed")
            views[view] = path, info["clock_lag_frames"]
        reps = [r for r in prior if r["person"] == person and r["view"] == "front"]
        yield person, sec, optical, views, reps
    external = read(PHONE10)
    optical = extension / "02_markerbased_data/10/Squat.trc"
    if sha256(optical) != external["optical_sha256"]:
        raise ValueError("Participant 10 optical source changed")
    views = {}
    for view, record in external["views"].items():
        member = f"03_markerless_data/10/{view}/Squat.csv"
        path = phones / member
        if (
            sha256(path) != external["input_files"][member]["sha256"]
            or not record["clock"]["accepted"]
        ):
            raise ValueError("Participant 10 phone or clock changed")
        views[view] = path, record["clock"]["lag_frames"]
    yield (
        "10",
        12,
        optical,
        views,
        [
            {
                "frames": r["phone_frames"],
                "optical_frames": r["optical_frames"],
                "reference": r["reference"]["anatomical"]["agreement"]["verdict"],
            }
            for r in external["views"]["front"]["matched"]
        ],
    )


def calibrations(xy, lag, upper, ankles):
    frames = np.arange(len(xy))
    native = (frames + lag) * 4
    good = (native >= 0) & (native < len(upper))
    world = np.full((len(xy), 8, 3), np.nan)
    world[good] = np.concatenate((upper[native[good]], ankles[native[good]]), axis=1)
    pixels = np.concatenate((xy[:, :6], xy[:, 10:12]), axis=1)
    height = np.linalg.norm(xy[:, 6:8] - xy[:, 10:12], axis=2).mean(axis=1)
    halves = []
    for lo, hi in ((0, len(xy) // 2), (len(xy) // 2, len(xy))):
        inside = (frames >= lo) & (frames < hi)
        test, train = inside & good, ~inside & good
        sampled = train & (frames % 3 == 0)
        valid_h = height[train & np.isfinite(height)]
        scale = float(np.quantile(valid_h, 0.90)) if len(valid_h) else None
        part = {"frames": [lo, hi - 1], "leg_scale_px": scale, "fits": {}}
        for index, side in enumerate(ANCHORS):
            fitted, held = 6 + index, 7 - index
            cols = [*range(6), fitted]
            try:
                p = fit_camera(world[sampled][:, cols], pixels[sampled][:, cols])
            except (ValueError, np.linalg.LinAlgError) as exc:
                part["fits"][side] = {"passed": False, "reason": str(exc)}
                continue
            predicted = project(p, world[test])
            checks = {
                name: residuals(
                    pixels[test][:, cols],
                    predicted[:, cols],
                    scale if scale is not None else np.nan,
                )
                for name, cols in (
                    ("upper", list(range(6))),
                    ("held_ankle", [held]),
                    ("fitted_ankle", [fitted]),
                )
            }
            part["fits"][side] = {
                "passed": checks["upper"]["passed"] and checks["held_ankle"]["passed"],
                "checks": checks,
                "matrix": p.tolist(),
            }
        part["qualified"] = all(f["passed"] for f in part["fits"].values())
        halves.append(part)
    return halves


def triangulate(p, q, uv, vw, scale_p, scale_q):
    """Both cameras must see the point in front and agree within their pixel budgets."""
    result = np.full((*uv.shape[:-1], 3), np.nan)
    good = np.isfinite(uv).all(axis=-1) & np.isfinite(vw).all(axis=-1)
    if not good.any():
        return result
    a, b = uv[good], vw[good]
    design = np.stack(
        (
            a[:, :1] * p[2] - p[0],
            a[:, 1:] * p[2] - p[1],
            b[:, :1] * q[2] - q[0],
            b[:, 1:] * q[2] - q[1],
        ),
        axis=1,
    )
    norms = np.linalg.norm(design, axis=2, keepdims=True)
    design /= np.where(norms > 0, norms, 1.0)
    _, singular, vh = np.linalg.svd(design)
    h = vh[:, -1]
    ok = (singular[:, 2] > 1e-10) & (np.abs(h[:, 3]) > 1e-10)
    xyz = np.divide(
        h[:, :3], h[:, 3:], out=np.full_like(h[:, :3], np.nan), where=ok[:, None]
    )
    for matrix, observed, scale in ((p, a, scale_p), (q, b, scale_q)):
        error = np.linalg.norm(project(matrix, xyz) - observed, axis=1)
        ok &= error <= 0.05 * scale
    result[good] = np.where(ok[:, None], xyz, np.nan)
    return result


def measure(person, sec, path, views, repeats, rules):
    upper, legs, signals = source_optical(path, sec)
    camera_info, pixels = {}, {}
    for view, (file, lag) in views.items():
        raw = (
            camera(file, person, sec, joints=JOINTS)
            if view == "front"
            else side_camera(file, person, sec)[:, JOINTS]
        )
        xy, valid = pixel_joints(raw, DIMS[-1], False)
        pixels[view] = np.where(valid[..., None], xy, np.nan)
        camera_info[view] = {
            "sha256": sha256(file),
            "lag": lag,
            "halves": calibrations(pixels[view], lag, upper, legs["bell"][:, 4:]),
        }
    n = len(pixels["front"])
    index = np.arange(n)
    optical = (index + views["front"][1]) * 4
    valid_opt = (optical >= 0) & (optical < len(upper))
    sided = index + views["front"][1] - views["side"][1]
    paired = (sided >= 0) & (sided < len(pixels["side"])) & valid_opt
    front_ok = np.zeros(n, bool)
    stereo_ok = np.zeros(n, bool)
    estimates = {
        side + "/" + k: np.full((n, 2), np.nan)
        for side in ANCHORS
        for k in ("measured", *legs)
    }
    errors = {side + "/" + k: np.full((n, 6), np.nan) for side in ANCHORS for k in legs}
    for f in camera_info["front"]["halves"]:
        if not f["qualified"]:
            continue
        lo, hi = f["frames"]
        front = (index >= lo) & (index <= hi) & valid_opt
        front_ok[front] = True
        for anchor in ANCHORS:
            p = np.array(f["fits"][anchor]["matrix"])
            for label, xyz in legs.items():
                diff = project(p, xyz[optical[front]]) - pixels["front"][front, 6:]
                errors[anchor + "/" + label][front] = np.linalg.norm(diff, axis=-1)
            for s in camera_info["side"]["halves"]:
                if not s["qualified"]:
                    continue
                lo_s, hi_s = s["frames"]
                use = front & paired & (sided >= lo_s) & (sided <= hi_s)
                if not use.any():
                    continue
                stereo_ok[use] = True
                q = np.array(s["fits"][anchor]["matrix"])
                front_points = pixels["front"][use, 6:]
                side_points = pixels["side"][sided[use], 6:]
                inputs = {"measured": (front_points, side_points)}
                for label, xyz in legs.items():
                    positions = xyz[optical[use]]
                    inputs[label] = (
                        np.where(
                            np.isfinite(front_points), project(p, positions), np.nan
                        ),
                        np.where(
                            np.isfinite(side_points), project(q, positions), np.nan
                        ),
                    )
                for label, (u, v) in inputs.items():
                    xyz = triangulate(p, q, u, v, f["leg_scale_px"], s["leg_scale_px"])
                    estimates[anchor + "/" + label][use] = angle(
                        xyz[:, :2], xyz[:, 2:4], xyz[:, 4:]
                    )
    rows = []
    for r in repeats:
        a, b = r["frames"]
        native_lo, native_hi = r["optical_frames"]
        if [native_lo, native_hi] != [optical[a], optical[b] + 3]:
            raise ValueError("Input optical and phone clocks no longer match")
        ref, mask, _ = capture_reference(signals, native_lo, native_hi, 120, rules)
        truth = ref["anatomical"]["agreement"]["verdict"]
        if truth != r["reference"]:
            raise ValueError("Previously frozen repetition reference changed")
        ids = np.arange(a, b + 1)
        active = ids[mask[::4] != 0]
        rows.append(
            {
                "person": person,
                "frames": [a, b],
                "optical_frames": r["optical_frames"],
                "truth": truth,
                "native_active_phone_frames": active.tolist(),
                "qualified_front": int(front_ok[ids].sum()),
                "qualified_front_active": int(front_ok[active].sum()),
                "qualified_stereo": int(stereo_ok[ids].sum()),
                "qualified_stereo_active": int(stereo_ok[active].sum()),
                "front_active_joint_error_px": {
                    name: {
                        part: quantiles(d[active, 2 * j : 2 * j + 2])
                        for j, part in enumerate(LEG)
                    }
                    for name, d in errors.items()
                }
                if len(active)
                else {},
                "stereo": {
                    k: camera_decision(value[ids], clock(a, b), mask[::4], rules)
                    for k, value in estimates.items()
                },
            }
        )
    return {"phones": camera_info, "optical_sha256": sha256(path)}, rows


def run(extension, phones, out):
    if out.exists():
        raise FileExistsError(out)
    rules = load_config(RULES).rules
    people, rows = {}, []
    for person, *inputs in recordings(extension, phones):
        people[person], part = measure(person, *inputs, rules)
        rows.extend(part)
    tables = {
        k: summarize(
            [
                (
                    r["truth"],
                    r["stereo"][k]["decision"],
                    (r["frames"][1] - r["frames"][0]) / 30,
                    r["person"],
                )
                for r in rows
            ]
        )
        for k in rows[0]["stereo"]
    }
    write_json(
        out,
        {
            "plan_sha256": sha256(PLAN),
            "earlier_sha256": sha256(EARLIER / "summary.json"),
            "external_sha256": sha256(PHONE10),
            "people": people,
            "rows": rows,
            "tables": tables,
        },
    )
    for who, item in people.items():
        print(
            who,
            {
                v: [h["qualified"] for h in data["halves"]]
                for v, data in item["phones"].items()
            },
        )
    for name, table in tables.items():
        print(name, table["macro_f1"], table["confusion"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capital-extension", type=Path, required=True)
    parser.add_argument("--phones", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    run(args.capital_extension, args.phones, args.out)
