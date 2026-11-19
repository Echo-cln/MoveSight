"""Measure side RGB at the independently expert-rated FMS squat keyframe."""

import argparse
from collections import Counter
from math import hypot, isfinite
from pathlib import Path

from fetch_c_fms_keyframes import PLAN
from study_c_grouped_floor import score
from study_c_side_pushups import MODEL_SHA, ROOT, load_config, read, sha256, write_json

EVIDENCE = ROOT / "docs/C/evidence/effectiveness"
INDEX = EVIDENCE / "fms_expert_index.json"
MEASUREMENTS = EVIDENCE / "fms_keyframe_pose.json"
JOINTS = (11, 12, 23, 24, 25, 26, 27, 28)


def select_participant(detections):
    def area(pose):
        visible = [
            pose[i]
            for i in (11, 12, 23, 24, 27, 28)
            if 0 <= pose[i].x <= 1 and 0 <= pose[i].y <= 1
        ]
        if len(visible) < 3:
            return 0.0
        return (max(p.x for p in visible) - min(p.x for p in visible)) * (
            max(p.y for p in visible) - min(p.y for p in visible)
        )

    return max(detections, key=area, default=None)


def legs(points, size, rules):
    w, h = size
    observations = []
    for side in (0, 1):
        hip, knee = (points.get(str(j + side)) for j in (23, 25))
        if hip is None or knee is None:
            observations.append(
                {"value": None, "confidence": None, "reason": "missing_leg"}
            )
            continue
        confidence = min(hip[2], hip[3], knee[2], knee[3])
        dx, dy = (knee[0] - hip[0]) * w, (knee[1] - hip[1]) * h
        length = hypot(dx, dy)
        valid = all(
            all(isfinite(x) for x in point)
            and min(point[:2]) >= 0
            and max(point[:2]) <= 1
            and point[2] >= rules.min_visibility
            and point[3] >= rules.min_presence
            for point in (hip, knee)
        )
        value = dy / length if valid and length >= 5 else None
        observations.append(
            {
                "value": value,
                "confidence": confidence,
                "reason": None if value is not None else "unobservable_leg",
            }
        )
    side = max(
        (0, 1),
        key=lambda s: (
            observations[s]["confidence"]
            if observations[s]["confidence"] is not None
            else -1
        ),
    )
    return observations, side


def capture(cache, model_path, index, out):
    import mediapipe as mp
    import numpy as np
    from PIL import Image

    if out.exists():
        raise FileExistsError(out)
    if sha256(model_path) != MODEL_SHA:
        raise ValueError("Detector differs from the registered Lite release")
    rules = load_config(ROOT / "configs/experimental_shoulder_travel.json").rules
    options = mp.tasks.vision.PoseLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=str(model_path)),
        running_mode=mp.tasks.vision.RunningMode.IMAGE,
        num_poses=3,
    )
    rows = []
    with mp.tasks.vision.PoseLandmarker.create_from_options(options) as detector:
        manifest = read(index)
        members = (
            manifest["selected_keyframes"]
            if "selected_keyframes" in manifest
            else manifest["first_episode_per_person"]
        )
        for member in members:
            if member["status"] != "paired":
                continue
            path = cache / "images" / member["image"]
            hsh = sha256(path)
            if hsh != member["image_sha256"]:
                raise ValueError("Changed source image")
            with Image.open(path) as image:
                size = list(image.size)
                pixels = np.ascontiguousarray(image.convert("RGB"))
            result = detector.detect(
                mp.Image(image_format=mp.ImageFormat.SRGB, data=pixels)
            )
            pose = select_participant(result.pose_landmarks)
            pts = (
                {}
                if pose is None
                else {
                    str(j): [
                        float(z)
                        for z in (
                            pose[j].x,
                            pose[j].y,
                            pose[j].visibility,
                            pose[j].presence,
                        )
                    ]
                    for j in JOINTS
                }
            )
            obs, s = legs(pts, size, rules)
            rows.append(
                {
                    "person": member["person"],
                    "image": member["image"],
                    "image_sha256": hsh,
                    "width_height": size,
                    "people_detected": len(result.pose_landmarks),
                    "joints_xy_visibility_presence": pts,
                    "legs": obs,
                    "primary_side": s,
                }
            )
    write_json(
        out,
        {
            "plan_sha256": read(index)["plan_sha256"],
            "index_sha256": sha256(index),
            "model_sha256": MODEL_SHA,
            "mediapipe": mp.__version__,
            "rows": rows,
        },
    )


def decide(v, offset, width=0.075):
    if v is None or offset is None:
        return "unknown"
    if v <= offset:
        return "pass"
    return "fail" if v > offset + width else "unknown"


def metrics(rows, field):
    return score(
        [r["reference"] for r in rows], [r[field] for r in rows], ("pass", "fail")
    )


def fit_offset(rows):
    if not {"pass", "fail"}.issubset(r["reference"] for r in rows) or not all(
        r["person"] <= "s10" for r in rows
    ):
        return None

    def rank(off):
        m = score(
            [r["reference"] for r in rows],
            [decide(r["primary_height"], off) for r in rows],
            ("pass", "fail"),
        )
        return m["macro_f1"], -m["classes"]["fail"]["fp"], -abs(off), -off

    return max((i / 40 for i in range(-20, 21)), key=rank)


def evaluate(index, observations, out):
    if out.exists():
        raise FileExistsError(out)
    data = read(index)
    readings = read(observations)
    if readings["index_sha256"] != sha256(index) or readings["plan_sha256"] != sha256(
        PLAN
    ):
        raise ValueError("Capture and source manifest mismatch")
    labels = {r["image"]: r for r in data["expert_inventory"]}
    available = {r["image"]: r for r in readings["rows"]}
    comparisons = []
    for source in data["first_episode_per_person"]:
        if source["status"] != "paired":
            continue
        shot = available.pop(source["image"])
        ref = labels[source["image"]]
        if (
            source["person"] != shot["person"]
            or source["image_sha256"] != shot["image_sha256"]
        ):
            raise ValueError("Cross-person or cross-image expert pair")
        obs = shot["legs"]
        votes = [decide(o["value"], 0.0) for o in obs]
        s = shot["primary_side"]
        comparisons.append(
            {
                **ref,
                "primary_height": obs[s]["value"],
                "primary_side": s,
                "primary": votes[s],
                "left": votes[0],
                "right": votes[1],
                "bilateral": votes[0] if votes[0] == votes[1] else "unknown",
            }
        )
    if available or len(comparisons) != len(readings["rows"]):
        raise ValueError("Unused or duplicate camera observation")
    dev = [r for r in comparisons if r["person"] <= "s10"]
    held = [r for r in comparisons if r["person"] > "s10"]
    offset = fit_offset(dev)
    for r in comparisons:
        r["offset_prediction"] = decide(r["primary_height"], offset)
    groups = {"all_paired": comparisons, "development": dev, "held_people": held}
    result = {
        k: {
            field: metrics(rows, field)
            for field in ("primary", "left", "right", "bilateral", "offset_prediction")
        }
        for k, rows in groups.items()
    }
    write_json(
        out,
        {
            "plan_sha256": sha256(PLAN),
            "index_sha256": sha256(index),
            "capture_sha256": sha256(observations),
            "source": "Xing et al. (2025) doi:10.1371/journal.pone.0313707, one certified FMS expert, floor squat m01/r02 on an actual side keyframe.",
            "unit": "One original side RGB image per paired person. Time, sustained depth and corrections per minute are undefined.",
            "inventory_counts": dict(
                Counter(r["expert_hip_height"] for r in labels.values())
            ),
            "source_people": len(data["first_episode_per_person"]),
            "pairing": dict(
                Counter(r["status"] for r in data["first_episode_per_person"])
            ),
            "development_people": [r["person"] for r in dev],
            "held_people": [r["person"] for r in held],
            "calibrated_offset": offset,
            "metrics": result,
            "rows": comparisons,
        },
    )
    for block, m in result.items():
        for key in ("primary", "offset_prediction"):
            print(block, key, m[key]["macro_f1"], m[key]["confusion"])


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    sp = ap.add_subparsers(dest="mode", required=True)
    c = sp.add_parser("capture")
    c.add_argument("--cache", type=Path, required=True)
    c.add_argument("--model", type=Path, required=True)
    e = sp.add_parser("evaluate")
    e.add_argument("--measurements", type=Path, default=MEASUREMENTS)
    for p in (c, e):
        p.add_argument("--index", type=Path, default=INDEX)
        p.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    if args.mode == "capture":
        capture(args.cache, args.model, args.index, args.out)
    else:
        evaluate(args.index, args.measurements, args.out)
