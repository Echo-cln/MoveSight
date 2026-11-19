"""Audit anatomically inverted detections and compare ordinal depth features on existing FMS images."""

import argparse
from pathlib import Path

import numpy as np
from confirm_c_fms_depth import MODEL, fit_band
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from study_c_fms_keyframe_depth import EVIDENCE, decide, metrics
from study_c_side_pushups import ROOT, load_config, read, sha256, write_json

PLAN = ROOT / "configs/c_fms_posture_features.json"


def geometry(shot, rules):
    s = shot["primary_side"]
    coords = []
    size = np.asarray(shot["width_height"])
    for j in (11, 23, 25, 27):
        p = shot["joints_xy_visibility_presence"].get(str(j + s))
        if p is None or not (
            0 <= min(p[:2]) <= max(p[:2]) <= 1
            and p[2] >= rules.min_visibility
            and p[3] >= rules.min_presence
        ):
            return False, None
        coords.append(np.asarray(p[:2]) * size)
    shoulder, hip, knee, ankle = coords
    if shoulder[1] - hip[1] >= 5 and knee[1] - ankle[1] >= 5:
        return True, None
    trunk, thigh, shin = hip - shoulder, knee - hip, ankle - knee
    trunk_length, thigh_length, shin_length = map(np.linalg.norm, (trunk, thigh, shin))
    if min(trunk_length, thigh_length, shin_length) < 5:
        return False, None
    return False, [
        float(v)
        for v in (
            thigh[1] / thigh_length,
            shin[1] / shin_length,
            (thigh @ shin) / (thigh_length * shin_length),
            -np.sign(thigh[0]) * trunk[0] / trunk_length,
            np.log(shin_length / thigh_length),
        )
    ]


def grade(training, test, band=None):
    people = {r["person"] for r in training}
    if people & {r["person"] for r in test}:
        raise ValueError("A test person occurs in the calibration data")
    if band is None:
        valid_heights = [
            {**r, "primary_height": None if r["inverted"] else r["primary_height"]}
            for r in training
        ]
        band = fit_band(valid_heights, [0.0, 0.025, 0.05, 0.075])
    rows = [
        {
            **r,
            "band": band,
            "raw_geometry": decide(r["primary_height"], **band),
            "geometry": decide(None if r["inverted"] else r["primary_height"], **band),
        }
        for r in test
    ]
    complete = [
        r for r in training if r["features"] is not None and r["reference"] != "unknown"
    ]
    matrix = [r["features"] for r in complete]
    scale = StandardScaler().fit(matrix)
    for name, label, fail in (
        ("binary", "reference", "fail"),
        ("ordinal", "expert_hip_height", "Higher"),
    ):
        model = LogisticRegression(C=1.0, class_weight="balanced", max_iter=500).fit(
            scale.transform(matrix), [r[label] for r in complete]
        )
        error = list(model.classes_).index(fail)
        for r in rows:
            value = None
            if r["features"] is not None:
                value = float(
                    model.predict_proba(scale.transform([r["features"]]))[0, error]
                )
            result = r["geometry"]
            if value is not None:
                result = "unknown"
                if value >= 0.55:
                    result = "fail"
                elif value <= 0.45:
                    result = "pass"
            r[name] = result
            r[name + "_error_probability"] = value
    return rows


def run(out):
    if out.exists():
        raise FileExistsError(out)
    rules = load_config(ROOT / "configs/experimental_expert_squat_depth.json").rules
    groups = []
    for camera, score in (
        ("fms_keyframe_pose", "fms_expert_depth"),
        ("fms_confirmation_pose", "fms_confirmed_depth"),
    ):
        archive = {r["image"]: r for r in read(EVIDENCE / (camera + ".json"))["rows"]}
        records = []
        for r in read(EVIDENCE / (score + ".json"))["rows"]:
            item = archive.pop(r["image"])
            inv, features = geometry(item, rules)
            records.append(
                {
                    **{
                        k: r[k]
                        for k in (
                            "image",
                            "person",
                            "expert_hip_height",
                            "reference",
                            "primary_height",
                        )
                    },
                    "inverted": inv,
                    "features": features,
                }
            )
        if archive:
            raise ValueError("Incomplete image roster")
        groups.append(records)
    dev, test = groups
    all_rows = dev + test
    if (len(dev), len(test), len({r["person"] for r in all_rows})) != (25, 20, 45):
        raise ValueError("Each subject must contribute only one image")
    fixed = read(MODEL)
    if [r["person"] for r in dev] != fixed["people"]:
        raise ValueError("Primary height threshold has different training participants")
    cross = grade(dev, test, fixed["models"]["fitted_band"])
    leave = []
    for q in all_rows:
        leave += grade([r for r in all_rows if r["person"] != q["person"]], [q])
    blocks = {}
    for name, rows in (
        ("first25_to_reviewed20", cross),
        ("leave_person_out_45", leave),
    ):
        blocks[name] = {
            "metrics": {
                k: metrics(rows, k)
                for k in ("raw_geometry", "geometry", "binary", "ordinal")
            },
            "rows": rows,
        }
        print(
            name,
            [
                (k, m["macro_f1"], m["confusion"])
                for k, m in blocks[name]["metrics"].items()
            ],
        )
    write_json(
        out,
        {
            "plan_sha256": sha256(PLAN),
            "frozen_band_sha256": sha256(MODEL),
            "development_people": [r["person"] for r in dev],
            "original_confirmation_people": [r["person"] for r in test],
            "blocks": blocks,
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    run(parser.parse_args().out)
