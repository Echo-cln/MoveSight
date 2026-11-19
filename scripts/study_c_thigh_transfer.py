"""Evaluate ankle-independent parallel-depth against source labels and two independent optical systems."""

import argparse
import zlib
from pathlib import Path

import numpy as np
from compare_c_optical_knees import SIDES
from fetch_c_yao_depth import CACHE, EVIDENCE, load_clip
from study_c_external_depth import calibrate
from study_c_grouped_floor import score
from study_c_rotation_order import OUT, legs, sources
from study_c_side_camera_squat import WINDOWS, camera, optical, source_files, streak
from study_c_side_pushups import read, sha256, write_json

from movesight.coaching.vertical_depth import (
    classify_depth,
    vertical_depth,
    vertical_excursion,
)

LABELS = ("pass", "fail")
ANCHORS = ("midpoint", "anterior", "posterior")


def consensus(votes):
    answers = set(votes)
    return answers.pop() if len(answers) == 1 else "unknown"


def rate(f):
    return classify_depth(f, 0.0, 0.075)


def optical_parallel(front, rear, knees, up, hz):
    # Native metric coordinates point upward. Missing markers cannot establish an all-rep shallow result.
    reference = {}
    for anchor, hip in zip(ANCHORS, ((front + rear) / 2, front, rear), strict=True):
        valid = np.isfinite(hip).all(axis=(1, 2)) & np.isfinite(knees).all(axis=(1, 2))
        if not valid.all():
            reference[anchor] = {
                "verdict": "unknown",
                "reason": "missing_optical_marker",
            }
            continue
        length = np.median(np.linalg.norm(hip - knees, axis=2), axis=0)
        if not (length > 0).all():
            reference[anchor] = {"verdict": "unknown", "reason": "degenerate_thigh"}
            continue
        signed = (hip[:, :, up] - knees[:, :, up]) / length
        duration = streak((signed <= 0).all(axis=1), hz)
        shallow = (signed > 0.075).all()
        verdict = "pass" if duration >= 100 else "fail" if shallow else "unknown"
        reference[anchor] = {
            "verdict": verdict,
            "lowest_height_over_thigh": signed.min(axis=0).tolist(),
            "bilateral_parallel_ms": duration,
        }
    return reference


def native_feature(ids, xyz):
    return vertical_depth(ids, xyz.tolist(), thigh_only=True)


def ui_trials():
    order = read(OUT / "ui_reviewed.json")["selection"]["chosen"]
    rows = []
    for panel in ("reviewed", "confirmation"):
        for (form, person, rep), files in sorted(sources(panel, False, False).items()):
            pos, ang = [np.loadtxt(p, delimiter=",") for p in files[:2]]
            xyz = legs(pos, ang, order)
            marks = np.loadtxt(files[2], delimiter=",").reshape(-1, 39, 3)
            marks[(marks == 0).all(axis=2)] = np.nan
            front, rear, knee = [marks[:, [s[i] - 1 for s in SIDES]] for i in range(3)]
            ref = optical_parallel(front, rear, knee, 2, 100)
            feats = []
            for s in (0, 1):
                hip_y, knee_y = xyz[:, s, 1], xyz[:, s + 2, 1]
                rows_y = [
                    (float(h - k), float(h)) if np.isfinite([h, k]).all() else None
                    for h, k in zip(hip_y, knee_y, strict=True)
                ]
                feats.append(
                    vertical_excursion(
                        range(len(xyz)), rows_y, thigh_only=True, min_thigh=2.0
                    )
                )
            rows.append(
                {
                    "group": person,
                    "trial": [form, rep],
                    "registration": panel,
                    "reference": ref,
                    "truth": consensus(r["verdict"] for r in ref.values()),
                    "features": feats,
                    "prediction": consensus(rate(f) for f in feats),
                    "input": "reconstructed Kinect vertical coordinates",
                }
            )
    return rows


def capital_trials(side_study):
    rows = []
    selected = read(side_study)
    for p in selected["people"]:
        person = p["person"]
        seconds = WINDOWS[person]
        cam_path, opt_path = source_files(person, False)
        cam, marks = camera(cam_path, person, seconds), optical(opt_path, seconds)
        canvases = [
            tuple(map(int, size.split("x")))
            for size in p["compatible_candidate_canvases"]
        ]
        for rep in (r for r in selected["repetitions"] if r["group"] == person):
            lo, hi = rep["first"], rep["last"]
            a, b = rep["optical_frames"]
            front, rear, knee = [
                np.stack([marks[s + k][a : b + 1] for s in "LR"], axis=1)
                for k in ("ASI", "PSI", "KNE")
            ]
            ref = optical_parallel(front, rear, knee, 1, 120)
            f = {}
            for w, h in canvases:
                if rep["side"] not in ("left_side", "right_side"):
                    continue
                s = int(rep["side"] == "right_side")
                points = cam[lo : hi + 1, [11 + s, 13 + s]].copy()
                points[:, :, :2] /= (w, h)
                f[f"{w}x{h}"] = native_feature(range(lo, hi + 1), points)
            rows.append(
                {
                    "group": person,
                    "frames": [lo, hi],
                    "optical_frames": [a, b],
                    "reference": ref,
                    "truth": consensus(r["verdict"] for r in ref.values()),
                    "features": f,
                    "prediction": consensus(rate(v) for v in f.values()),
                }
            )
    return rows


def yao_trials():
    rows = []
    hashes = set()
    for partition, files in read(EVIDENCE / "yao_members.json").items():
        if partition not in ("development", "confirmation"):
            continue
        for name, meta in files.items():
            raw = (CACHE / name).read_bytes()
            if f"{zlib.crc32(raw):08x}" != meta["crc32"] or len(raw) != meta["bytes"]:
                raise ValueError("Changed registered clip")
            ids, pose, code, truth = load_clip(name)
            visibility = [
                np.median(np.minimum(pose[:, 23 + s, 3], pose[:, 25 + s, 3]))
                for s in (0, 1)
            ]
            s = int(visibility[1] > visibility[0])
            near = pose[:, [23 + s, 25 + s]][:, :, [0, 1, 3]]
            feat = native_feature(ids.tolist(), near)
            digest = sha256(CACHE / name)
            if digest in hashes:
                raise ValueError("Repeated external file")
            hashes.add(digest)
            rows.append(
                {
                    "trial": name,
                    "sha256": digest,
                    "group": code,
                    "partition": partition,
                    "truth": truth,
                    "side": ("left", "right")[s],
                    "feature": feat,
                    "prediction": rate(feat),
                }
            )
    # Every threshold fit excludes the complete numeric code, including both folders.
    for group in sorted({r["group"] for r in rows}):
        cut = calibrate([r for r in rows if r["group"] != group])
        for row in (r for r in rows if r["group"] == group):
            row["out_of_code_limits"] = cut
            row["out_of_code"] = classify_depth(row["feature"], cut["low"], cut["high"])
    return rows


def summary(rows, key="prediction"):
    return score([r["truth"] for r in rows], [r[key] for r in rows], LABELS)


def run(side, out):
    if out.exists():
        raise FileExistsError(out)
    result = {}
    for name, rows in (
        ("yao_retrospective", yao_trials()),
        ("capital_phone", capital_trials(side)),
        ("ui_kinect", ui_trials()),
    ):
        table = {
            "rows": rows,
            "fixed_rule": summary(rows),
            "by_group": {
                g: summary([r for r in rows if r["group"] == g])
                for g in sorted({r["group"] for r in rows})
            },
        }
        if name == "yao_retrospective":
            table["grouped_refits"] = summary(rows, "out_of_code")
            table["original_splits"] = {
                k: summary([r for r in rows if r["partition"] == k])
                for k in ("development", "confirmation")
            }
        print(
            name,
            len(rows),
            table["fixed_rule"]["confusion"],
            table["fixed_rule"]["macro_f1"],
        )
        result[name] = table
    write_json(out, result)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--side-study", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    run(args.side_study, args.out)
