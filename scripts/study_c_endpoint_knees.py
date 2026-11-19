"""Check whether a persistent knee gap survives removing its measured knee positions."""

import argparse
from pathlib import Path

import numpy as np
from report_c_effectiveness import summarize
from study_c_continuous_leg_optics import EVIDENCE
from study_c_fms_four_joint_errors import observed
from study_c_fms_timed_depth import SOURCES, native_data
from study_c_frontal_knee_alignment import RULES, signed_runs
from study_c_frontal_rgb import EVIDENCE as CAMERA
from study_c_rotation_order import knee_gap, legs, sources
from study_c_side_pushups import ROOT, load_config, read, sha256, write_json
from study_c_signed_knee_gap import verdict

PLAN = ROOT / "configs/c_four_endpoint_knees.json"
SCALE_PLAN = ROOT / "configs/c_four_upper_body_scale.json"
CLOCK = EVIDENCE / "fms_four_clock.json"
PAIRED = EVIDENCE / "fms_four_native.json"
UI = EVIDENCE / "native_knee_duration.json"
LIMBS = [18, 22, 19, 23, 20, 24]


def segment_lengths(skeleton):
    # Axis 1 is anatomical left/right, axis 2 is thigh/shin.
    return np.stack(
        [
            np.linalg.norm(
                skeleton[:, end : end + 2] - skeleton[:, start : start + 2], axis=2
            )
            for start, end in ((0, 2), (2, 4))
        ],
        axis=2,
    )


def calibrate(lengths):
    valid = np.isfinite(lengths) & (lengths > 0)
    counts = valid.sum(axis=0)
    reference = np.full((2, 2), np.nan)
    for side, segment in np.ndindex(2, 2):
        if counts[side, segment] >= 10:
            reference[side, segment] = np.median(
                lengths[valid[:, side, segment], side, segment]
            )
    return reference, counts


def nullable(a):
    return np.where(np.isfinite(a), a.astype(object), None).tolist()


def upper_scale(reference, query):
    medians = []
    for column in reference.T:
        valid = column[np.isfinite(column) & (column > 0)]
        medians.append(np.median(valid) if len(valid) >= 10 else np.nan)
    ratios = query / medians
    scales = np.full(len(query), np.nan)
    for i, row in enumerate(ratios):
        valid = row[np.isfinite(row) & (row > 0)]
        if len(valid) >= 3:
            scales[i] = np.median(valid)
    return scales


def compare_direct(gap, native):
    differences = abs(gap - np.asarray(native, dtype=float))
    finite = differences[np.isfinite(differences)]
    return {
        "comparable_frames": len(finite),
        "within_0_1_deg": int((finite <= 0.1).sum()),
        "median_absolute_difference_deg": float(np.median(finite))
        if len(finite)
        else None,
    }


def endpoint_angles(chord, thigh, shin):
    """Interior angles from endpoint distance, preserving impossible and missing observations."""
    with np.errstate(divide="ignore", invalid="ignore"):
        cosine = np.where(
            (thigh > 0) & (shin > 0) & (chord >= 0),
            (thigh * thigh + shin * shin - chord * chord) / (2 * thigh * shin),
            np.nan,
        )
    impossible = np.isfinite(cosine) & (abs(cosine) > 1 + 1e-9)
    # Tiny floating-point overshoot is legitimate; a physically impossible triangle is missing evidence.
    usable = np.isfinite(cosine) & ~impossible
    angles = np.degrees(np.arccos(np.clip(np.where(usable, cosine, np.nan), -1, 1)))
    return angles, impossible


def endpoint_gap(skeleton, lengths, scale=None):
    chord = np.linalg.norm(skeleton[:, :2] - skeleton[:, 4:6], axis=2)
    if scale is not None:
        chord = chord / scale[:, None]
    angles, impossible = endpoint_angles(chord, *lengths.T)
    return angles[:, 0] - angles[:, 1], impossible


def continuous_runs(values, times, ids, rules):
    # A dropped master-clock slot cannot join two otherwise adjacent measurements.
    return [
        w
        for block in np.split(
            np.arange(len(ids)), np.flatnonzero(np.diff(ids) != 1) + 1
        )
        if len(block)
        for w in signed_runs(values[block], times[block], rules)
    ]


def four(cache, rules, scaled):
    paired, clocks = read(PAIRED), read(CLOCK)
    if paired["clock_index_sha256"] != sha256(CLOCK):
        raise ValueError("Unmatched FMS clock")
    front_meta = {r["person"]: r["front_skeleton"] for r in clocks["people"]}
    side_meta = {
        r["person"]: r for r in read(SOURCES)["rows"] if r["task"] == "squat_expert"
    }
    out = []
    for r in paired["people"]:
        person = r["person"]
        meta = front_meta[person]
        front_source = {
            "member": {"name": Path(meta["name"]).name},
            "json_sha256": meta["unpacked_sha256"],
        }
        common = [v for v in r["rows"] if v["front_id"] is not None]
        t = np.array([round(v["side_usec"] / 1000) for v in common])
        ideal = np.array([v["ideal"] for v in common])
        source_ids = np.array([v["side_id"] for v in common])
        mask = np.ones(len(t), dtype=bool)
        for w in r["tested_side_windows"]:
            start, _, end = w["ms"]
            mask &= (t < start - 200) | (t > end + 200)
        xyz, lengths, calibration, scales = {}, {}, {}, {}
        for cam, src, folder in (
            ("front", front_source, cache / "four"),
            ("side", side_meta[person], cache),
        ):
            frames, _, _, ident = native_data(src, folder)
            samples = observed(frames, ident)
            all_points = np.stack([samples[v[cam + "_id"]] for v in common])
            xyz[cam] = all_points[:, LIMBS]
            lengths[cam], counts = calibrate(segment_lengths(xyz[cam][mask]))
            calibration[cam] = {
                "counts_LR_thigh_shin": counts.tolist(),
                "lengths_mm_LR_thigh_shin": nullable(lengths[cam]),
            }
            if scaled:
                upper = np.column_stack(
                    [
                        np.linalg.norm(all_points[:, b] - all_points[:, a], axis=1)
                        for a, b in ((5, 6), (6, 7), (12, 13), (13, 14), (1, 2), (2, 3))
                    ]
                )
                scales[cam] = upper_scale(upper[mask], upper)
                calibration[cam]["upper_body_scale"] = nullable(scales[cam])
        results = {}
        for method, use_other in (("same_device", False), ("cross_device", True)):
            signals = {}
            channel = {}
            for cam, other in (("side", "front"), ("front", "side")):
                gap, impossible = endpoint_gap(
                    xyz[cam], lengths[other if use_other else cam], scales.get(cam)
                )
                signals[cam] = gap
                channel[cam] = {
                    "gap_deg": nullable(gap),
                    "impossible_frames_per_leg": impossible.sum(axis=0).tolist(),
                    "finite_bilateral": int(np.isfinite(gap).sum()),
                }
                if scaled:
                    channel[cam]["direct_angle_comparison"] = compare_direct(
                        gap, [v[cam + "_gap"] for v in common]
                    )
            windows = []
            for w in r["tested_side_windows"]:
                inside = np.isin(source_ids, w["side_frames"])
                sign = 1 if w["more_flexed"] == "right" else -1
                # Both devices must independently exceed the angle bound at the same master frame.
                agreed = np.minimum(sign * signals["side"], sign * signals["front"])
                joint = np.where(
                    inside & (agreed >= rules.squat_symmetry_fail_min_deg),
                    sign * agreed,
                    np.nan,
                )
                votes = {
                    cam: continuous_runs(np.where(inside, gap, np.nan), t, ideal, rules)
                    for cam, gap in signals.items()
                }
                windows.append(
                    {
                        "side_frames": [w["side_frames"][0], w["side_frames"][-1]],
                        "reference_direction": w["more_flexed"],
                        "device_windows": votes,
                        "both_observable_frames": int(
                            np.sum(inside & np.isfinite(agreed))
                        ),
                        "both_same_side_frames": int(np.isfinite(joint).sum()),
                        "both_same_side_runs": continuous_runs(joint, t, ideal, rules),
                    }
                )
            results[method] = {"devices": channel, "windows": windows}
        out.append(
            {
                "person": person,
                "matched_ideal_frames": ideal.tolist(),
                "side_ms": t.tolist(),
                "calibration_ideal_frames": ideal[mask].tolist(),
                "calibration": calibration,
                "methods": results,
            }
        )
    if {r["person"] for r in out} != {"s37", "s45", "s51", "s60"}:
        raise ValueError("Authorised four-person scope mismatch")
    return out


def ui(rules, scaled):
    baseline = {(r["form"], r["person"], r["rep"]): r for r in read(UI)["rows"]}
    skeletons = {}
    upper = {}
    for panel in ("reviewed", "confirmation"):
        order = read(CAMERA / f"ui_{panel}.json")["selection"]["chosen"]
        for key, paths in sources(panel, False, False).items():
            if key in skeletons or baseline[key]["source_sha256"] != [
                sha256(p) for p in paths
            ]:
                raise ValueError("Changed paired Kinect/optical trial")
            pos, ang = (np.loadtxt(p, delimiter=",") for p in paths[:2])
            skeletons[key] = legs(pos, ang, order)
            if scaled:
                upper[key] = np.linalg.norm(
                    pos.reshape(-1, 22, 3)[:, [8, 9, 12, 13]], axis=2
                )
    if skeletons.keys() != baseline.keys():
        raise ValueError("Missing native trial")
    lengths = {k: segment_lengths(v) for k, v in skeletons.items()}
    out = []
    for k, xyz in skeletons.items():
        train = [z for z in lengths if z[1] == k[1] and z != k]
        ref, count = calibrate(np.concatenate([lengths[z] for z in train]))
        scale = (
            upper_scale(np.concatenate([upper[z] for z in train]), upper[k])
            if scaled
            else None
        )
        gap, impossible = endpoint_gap(xyz, ref, scale)
        t = np.rint(np.arange(len(xyz)) * 1000 / 30).astype(int)
        r = baseline[k]
        out.append(
            {
                "person": r["person"],
                "form": k[0],
                "rep": k[2],
                "fit_other_reps": [[a, c] for a, _, c in train],
                "fit_lengths_source_units": nullable(ref),
                "fit_sample_counts": count.tolist(),
                "impossible_per_leg": impossible.sum(axis=0).tolist(),
                "finite_bilateral": int(np.isfinite(gap).sum()),
                "total_frames": len(t),
                "reference": r["reference"]["hip_consensus"],
                "verdict": verdict(gap, t, rules),
                "native_direct": r["decisions"]["native_raw"],
                "duration_seconds": r["duration_seconds"],
                **(
                    {
                        "direct_angle_comparison": compare_direct(gap, knee_gap(xyz)),
                        "upper_body_scale": nullable(scale),
                    }
                    if scaled
                    else {}
                ),
            }
        )
    return {
        "rows": out,
        "metrics": {
            k: summarize(
                [
                    (r["reference"], r[k], r["duration_seconds"], r["person"])
                    for r in out
                ]
            )
            for k in ("verdict", "native_direct")
        },
    }


def run(cache, out, scaled):
    if out.exists():
        raise FileExistsError(out)
    rules = load_config(RULES).rules
    fms = four(cache, rules, scaled)
    other = ui(rules, scaled)
    inputs = [PLAN, PAIRED, CLOCK, UI]
    if scaled:
        inputs.append(SCALE_PLAN)
    write_json(
        out,
        {
            "sha256": {p.name: sha256(p) for p in inputs},
            "fms": fms,
            "ui": other,
        },
    )
    for method in ("same_device", "cross_device"):
        wins = [w for r in fms for w in r["methods"][method]["windows"]]
        print(
            method,
            len(wins),
            sum(bool(w["both_same_side_runs"]) for w in wins),
            sum(w["both_same_side_frames"] for w in wins),
        )
    print(
        "paired Vicon",
        other["metrics"]["verdict"]["macro_f1"],
        other["metrics"]["verdict"]["confusion"],
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cache", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--scale-from-upper-body", action="store_true")
    args = p.parse_args()
    run(args.cache, args.out, args.scale_from_upper_body)
