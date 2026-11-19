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
from study_c_rotation_order import legs, sources
from study_c_side_pushups import ROOT, load_config, read, sha256, write_json
from study_c_signed_knee_gap import verdict

PLAN = ROOT / "configs/c_four_endpoint_knees.json"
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


def endpoint_gap(skeleton, lengths):
    chord = np.linalg.norm(skeleton[:, :2] - skeleton[:, 4:6], axis=2)
    a, b = lengths.T
    cosine = (a * a + b * b - chord * chord) / (2 * a * b)
    impossible = np.isfinite(cosine) & (abs(cosine) > 1 + 1e-9)
    # Tiny floating-point overshoot is legitimate; a physically impossible triangle is missing evidence.
    angles = np.degrees(np.arccos(np.clip(np.where(impossible, np.nan, cosine), -1, 1)))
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


def four(cache, rules):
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
        xyz, lengths, calibration = {}, {}, {}
        for cam, src, folder in (
            ("front", front_source, cache / "four"),
            ("side", side_meta[person], cache),
        ):
            frames, _, _, ident = native_data(src, folder)
            samples = observed(frames, ident)
            xyz[cam] = np.stack([samples[v[cam + "_id"]][LIMBS] for v in common])
            lengths[cam], counts = calibrate(segment_lengths(xyz[cam][mask]))
            calibration[cam] = {
                "counts_LR_thigh_shin": counts.tolist(),
                "lengths_mm_LR_thigh_shin": nullable(lengths[cam]),
            }
        results = {}
        for method, use_other in (("same_device", False), ("cross_device", True)):
            signals = {}
            channel = {}
            for cam, other in (("side", "front"), ("front", "side")):
                gap, impossible = endpoint_gap(
                    xyz[cam], lengths[other if use_other else cam]
                )
                signals[cam] = gap
                channel[cam] = {
                    "gap_deg": nullable(gap),
                    "impossible_frames_per_leg": impossible.sum(axis=0).tolist(),
                    "finite_bilateral": int(np.isfinite(gap).sum()),
                }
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


def ui(rules):
    baseline = {(r["form"], r["person"], r["rep"]): r for r in read(UI)["rows"]}
    skeletons = {}
    for panel in ("reviewed", "confirmation"):
        order = read(CAMERA / f"ui_{panel}.json")["selection"]["chosen"]
        for key, paths in sources(panel, False, False).items():
            if key in skeletons or baseline[key]["source_sha256"] != [
                sha256(p) for p in paths
            ]:
                raise ValueError("Changed paired Kinect/optical trial")
            pos, ang = (np.loadtxt(p, delimiter=",") for p in paths[:2])
            skeletons[key] = legs(pos, ang, order)
    if skeletons.keys() != baseline.keys():
        raise ValueError("Missing native trial")
    lengths = {k: segment_lengths(v) for k, v in skeletons.items()}
    out = []
    for k, xyz in skeletons.items():
        train = [z for z in lengths if z[1] == k[1] and z != k]
        ref, count = calibrate(np.concatenate([lengths[z] for z in train]))
        gap, impossible = endpoint_gap(xyz, ref)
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


def run(cache, out):
    if out.exists():
        raise FileExistsError(out)
    rules = load_config(RULES).rules
    fms = four(cache, rules)
    other = ui(rules)
    write_json(
        out,
        {
            "sha256": {p.name: sha256(p) for p in (PLAN, PAIRED, CLOCK, UI)},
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
    args = p.parse_args()
    run(args.cache, args.out)
