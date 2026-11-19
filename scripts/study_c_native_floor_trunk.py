"""Test an independently trained shoulder/hip/ankle supplement on frozen floor repetitions."""

import argparse
from collections import Counter
from dataclasses import replace
from itertools import groupby, pairwise
from math import acos, atan2, degrees, dist, hypot, isfinite
from pathlib import Path
from statistics import median

from report_c_effectiveness import summarize
from study_c_floor_knee_axis import EVIDENCE
from study_c_grouped_floor import fit, predict
from study_c_upper_arm import CONFIG, clips, floor, landmarks_valid

from movesight.coaching._core.geometry import pixel_point, projected_hip_drop
from movesight.coaching._core.rules.floor_range import percentile

PLAN = floor.ROOT / "configs/c_native_floor_and_cached_depth.json"


def measured_depth(points, pixels, width):
    z = [p.z * width for p in points]
    if not all(isfinite(v) for v in z) or max(z) - min(z) <= 1e-6:
        return None
    a, h, b = [(*xy, height) for xy, height in zip(pixels, z, strict=True)]
    u = [x - y for x, y in zip(a, h, strict=True)]
    v = [x - y for x, y in zip(b, h, strict=True)]
    cosine = sum(x * y for x, y in zip(u, v, strict=True)) / (hypot(*u) * hypot(*v))
    return (
        degrees(atan2(-u[2], hypot(*u[:2]))),
        degrees(atan2(v[2], hypot(*v[:2]))),
        degrees(acos(max(-1.0, min(1.0, cosine)))),
    )


def trunk_features(pairs, rules, include_depth=False):
    if not pairs or len({(p.view, p.meta.width, p.meta.height) for p, _ in pairs}) != 1:
        return None
    view = pairs[0][0].view
    if view not in floor.SIDES:
        return None
    phases = [name for name, _ in groupby(m.phase for _, m in pairs)]
    if phases != ["lowering", "turning", "rising"]:
        return None
    side = floor.SIDES.index(view)
    sections = {name: [] for name in phases}
    times = []
    for p, m in pairs:
        points = [p.landmarks[j + side] for j in (11, 23, 27)]
        if p.tracking_status != "tracked" or not landmarks_valid(points, rules):
            continue
        sh, hip, ankle = [pixel_point(j, p.meta.width, p.meta.height) for j in points]
        if any(q is None for q in (sh, hip, ankle)):
            continue
        dx, dy = ankle[0] - sh[0], ankle[1] - sh[1]
        if min(dist(sh, hip), dist(hip, ankle)) < rules.min_reference_length_px or abs(
            dx
        ) < 2 * abs(dy):
            continue
        drop = projected_hip_drop(sh, hip, ankle, rules.min_reference_length_px)
        if drop is None:
            continue
        torso_pitch = degrees(atan2(hip[1] - sh[1], abs(hip[0] - sh[0])))
        body_pitch = degrees(atan2(dy, abs(dx)))
        extra = (
            measured_depth(points, (sh, hip, ankle), p.meta.width)
            if include_depth
            else ()
        )
        if extra is None:
            continue
        sections[m.phase].append((drop, torso_pitch, body_pitch, *extra))
        times.append(p.meta.t_ms)
    if len(times) < 0.75 * len(pairs) or not all(sections.values()):
        return None
    bounds = [pairs[0][0].meta.t_ms, *times, pairs[-1][0].meta.t_ms]
    if max(b - a for a, b in pairwise(bounds)) > min(100, rules.max_gap_ms):
        return None
    whole = [item for section in sections.values() for item in section]
    values = []
    for start in range(0, len(whole[0]), 3):
        for k in phases:
            values.extend(
                median(x[j] for x in sections[k]) for j in range(start, start + 3)
            )
        for q in (0.1, 0.9):
            values.extend(
                percentile((x[j] for x in whole), q) for j in range(start, start + 3)
            )
    return [round(x, 8) for x in values]


def series(rows, name):
    return [
        (
            r["reference"],
            r[name],
            (r["time_ms"][1] - r["time_ms"][0]) / 1000,
            r["group"],
        )
        for r in rows
    ]


def attach_depth(pairs, capture):
    output = []
    for pose, motion in pairs:
        mark = capture["frames"][str(pose.meta.frame_id)]
        if mark["t_ms"] != pose.meta.t_ms:
            raise ValueError("Depth landmarks are on a different source frame")
        joints = list(pose.landmarks)
        for j in (11, 12, 23, 24, 27, 28):
            if joints[j] is not None and mark["pose"]:
                x, y, z, _, _ = mark["pose"][j]
                if (
                    hypot(
                        (x - joints[j].x) * pose.meta.width,
                        (y - joints[j].y) * pose.meta.height,
                    )
                    > 2
                ):
                    raise ValueError("Depth and baseline anchors differ")
                joints[j] = replace(joints[j], z=z)
        output.append((replace(pose, landmarks=tuple(joints)), motion))
    return output


def study(out, depth_cache=None):
    if out.exists():
        raise FileExistsError(out)
    cfg = floor.load_config(CONFIG)
    src = EVIDENCE / "floor_supplement.json"
    prior = {(r["clip"], r["first"], r["last"]): r for r in floor.read(src)["rows"]}
    rows = []
    for _, key, _, clip, frames, reps, offset in clips():
        capture = None
        if (
            depth_cache is not None
            and clip.get("source_sha256")
            and (depth_cache / (key + ".json")).exists()
        ):
            capture = floor.read(depth_cache / (key + ".json"))
            if (
                capture["source"] != clip["source_sha256"]
                or capture["model"] != floor.MODEL_SHA
                or capture["roi"] != clip["roi"]
                or capture.get("format") != "image_xy_z_visibility_presence"
            ):
                raise ValueError("Unexpected raw landmark depth source")
        ctx = floor.SetContext(
            key,
            "set",
            1,
            "pushup",
            "manual",
            "pushup_side_v1",
            floor.CHECKS,
            cfg.digest(),
            "offline",
        )
        for i, rep in enumerate(reps, 1):
            first, last = rep["first"], rep["last"]
            r = prior.pop((key, first, last))
            _, pairs, close = floor.rep_inputs(
                frames, clip, first - offset, last - offset, ctx, cfg, i
            )
            _, baseline = floor.evaluate_checks(pairs, close, ctx, cfg.rules)
            if baseline.verdict != r["baseline_trunk"] or rep["trunk"] != r["trunk"]:
                raise ValueError("Original trunk decision or reference changed")
            if (
                depth_cache is not None
                and r["cohort"] == "mendeley"
                and capture is None
            ):
                raise ValueError("Missing required Mendeley landmark capture")
            measured = attach_depth(pairs, capture) if capture is not None else pairs
            rows.append(
                {
                    **{
                        k: r[k]
                        for k in (
                            "clip",
                            "first",
                            "last",
                            "cohort",
                            "group",
                            "time_ms",
                            "trunk",
                        )
                    },
                    "features": {
                        "trunk": trunk_features(
                            measured, cfg.rules, include_depth=depth_cache is not None
                        )
                    },
                    "geometry": baseline.verdict,
                    "original": r["trunk_final"],
                    "reference": {
                        "straight": "pass",
                        "sag": "fail",
                        "pike": "fail",
                        "unknown": "unknown",
                    }[r["trunk"]],
                }
            )
    if prior or len(rows) != 138:
        raise ValueError("Frozen item list changed")
    train = [r for r in rows if r["cohort"] == "mendeley"]
    people = sorted({r["group"] for r in train})
    folds = {}
    for g in [*people, "all"]:
        selected = [r for r in train if r["group"] != g]
        folds[g] = fit(selected, "trunk", 1.0)
        if not folds[g]:
            raise ValueError("Training fold lacked a required class")
    for r in rows:
        model = folds.get(r["group"], folds["all"])
        label, probability = predict(r, "trunk", model)
        candidate = (
            "unknown"
            if label == "unknown" or probability < 0.5
            else ("pass" if label == "straight" else "fail")
        )
        r.update(
            {
                "candidate": candidate,
                "subtype_prediction": label,
                "probability": round(probability, 7),
            }
        )
        for old in ("geometry", "original"):
            r[old + "_plus_native"] = candidate if r[old] == "unknown" else r[old]
    fields = (
        "geometry",
        "original",
        "candidate",
        "geometry_plus_native",
        "original_plus_native",
    )
    panels = {
        "mendeley": train,
        "mendeley_excluding_021": [r for r in train if r["group"] != "mendeley/21"],
        "mmfit": [r for r in rows if r["cohort"] == "mmfit"],
    }
    summaries = {
        k: {field: summarize(series(batch, field)) for field in fields}
        for k, batch in panels.items()
    }
    subtypes = {
        t: {
            field: dict(Counter(r[field] for r in train if r["trunk"] == t))
            for field in fields
        }
        for t in ("straight", "sag", "pike", "unknown")
    }
    floor.write_json(
        out,
        {
            "plan_sha256": floor.sha256(
                PLAN
                if depth_cache is None
                else floor.ROOT / "configs/c_floor_landmark_depth.json"
            ),
            "input_sha256": floor.sha256(src),
            "fields": fields,
            "training_groups": people,
            "excluded_person_models": folds,
            "metrics": summaries,
            "subtypes": subtypes,
            "rows": rows,
        },
    )
    for field, x in summaries["mendeley"].items():
        print(field, x["macro_f1"], x["confusion"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--depth-cache", type=Path, help="Use measured z from the full-joint captures"
    )
    args = parser.parse_args()
    study(args.out, args.depth_cache)
