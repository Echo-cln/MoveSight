"""Check shallow push-ups against both the image vertical and the wrist-to-ankle support line."""

import argparse
from itertools import groupby
from math import dist
from pathlib import Path
from statistics import median

from prepare_c_floor_unused_windows import EVIDENCE, inventory
from report_c_effectiveness import summarize
from study_c_side_pushups import ROOT, load_config, read, sha256, write_json
from study_c_upper_arm import CONFIG, clips, floor, landmarks_valid

from movesight.coaching._core.geometry import pixel_point
from movesight.coaching._core.rules.floor_range import (
    arm_observation,
    percentile,
    supported,
    supported_cycle,
)

PLAN = ROOT / "configs/c_floor_support_line_range.json"
REFERENCE = EVIDENCE / "floor_sustained_trunk.json"
MMFIT = EVIDENCE / "floor_supplement.json"
INDEX = EVIDENCE / "floor_unused_index.json"
REVIEW = EVIDENCE / "floor_unused_review.json"


def support_observation(pose, ids, rules, arm):
    if arm is None:
        return None
    sh, el, ankle = ids
    joints = [pose.landmarks[i] for i in (sh, el, el + 2, ankle)]
    if not landmarks_valid(joints, rules):
        return None
    points = [pixel_point(j, pose.meta.width, pose.meta.height) for j in joints]
    if any(p is None for p in points):
        return None
    shoulder, elbow, wrist, foot = points
    dx, dy = foot[0] - wrist[0], foot[1] - wrist[1]
    span = dist(foot, wrist)
    length = arm[2]
    if span < 2 * length or abs(dx) < 2 * abs(dy):
        return None
    # Orient the unit normal towards the support surface for either facing direction.
    sign = 1.0 if dx > 0 else -1.0
    nx, ny = -sign * dy / span, sign * dx / span
    arm_component = (elbow[0] - shoulder[0]) * nx + (elbow[1] - shoulder[1]) * ny
    above_support = (wrist[0] - shoulder[0]) * nx + (wrist[1] - shoulder[1]) * ny
    return arm_component / length, above_support, length


def arm_summary(sections):
    if len(sections) != 3 or any(s is None for s in sections):
        return None
    lowering, turning, rising = sections
    whole = lowering + turning + rising
    floor_height = median(v[1] for v in turning)
    length = median(v[2] for v in whole)
    return [
        median(v[0] for v in turning),
        percentile((v[0] for v in whole), 0.1),
        (median(v[1] for v in lowering[: (len(lowering) + 1) // 2]) - floor_height)
        / length,
        (median(v[1] for v in rising[len(rising) // 2 :]) - floor_height) / length,
    ]


def arm_evidence(pairs, closed, rules):
    samples = supported_cycle(pairs, closed, rules)
    if samples is None:
        return None, None
    pieces = [
        (phase, list(part))
        for phase, part in groupby(samples, key=lambda s: s[1].phase)
    ]
    if [p for p, _ in pieces] != ["lowering", "turning", "rising"]:
        return None, None
    side = int(samples[0][0].view == "right_side")
    ids = (11 + side, 13 + side, 27 + side)
    canvas, support = [], []
    for _, part in pieces:
        times = [p.meta.t_ms for p, _ in part]
        arms = [arm_observation(p, ids, rules) for p, _ in part]
        ground = [
            support_observation(p, ids, rules, a)
            for (p, _), a in zip(part, arms, strict=True)
        ]
        canvas.append(supported(arms, times, rules))
        support.append(supported(ground, times, rules))
    return arm_summary(canvas), arm_summary(support)


def sustained_high_arm(values):
    return values is not None and min(values[:2]) >= 0.5 and min(values[2:]) >= 0.10


def evidence_rows():
    history = read(REFERENCE)["panels"]
    locked = {
        (k, r["clip"], *r["frames"]): r for k, p in history.items() for r in p["rows"]
    }
    locked.update(
        {
            ("mmfit", r["clip"], r["first"], r["last"]): {
                "person": r["group"],
                "range": r["range"],
                "range_held": r["range_final"],
            }
            for r in read(MMFIT)["rows"]
            if r["cohort"] == "mmfit"
        }
    )
    for panel, code, _, clip, frames, labels, base in clips():
        group = "mmfit" if panel == "mmfit" else "original"
        for ref in labels:
            a, b = ref["first"], ref["last"]
            row = locked.pop((group, code, a, b))
            if row["range"] != ref["range"]:
                raise ValueError("Original range reference changed")
            yield group, code, clip, frames, a, b, base, row
    sources, _ = inventory()
    idx = {r["alias"]: r for r in read(INDEX)["rows"]}
    review = read(REVIEW)
    if review["index_sha256"] != sha256(INDEX):
        raise ValueError("Prior blind review index changed")
    for ref in review["rows"]:
        if ref["first"] is None:
            continue
        code = idx[ref["alias"]]["clip"]
        clip, _, frames = sources[code]
        a, b = ref["first"], ref["last"]
        row = locked.pop(("unused", code, a, b))
        if row["alias"] != ref["alias"] or row["range"] != ref["range"]:
            raise ValueError("Prior blind labels changed")
        yield "unused", code, clip, frames, a, b, 0, row
    if locked:
        raise ValueError("Missing original repetitions")


def evaluate(group, code, clip, frames, a, b, offset, row, cfg):
    ctx = floor.SetContext(
        code,
        "set",
        1,
        "pushup",
        "manual",
        "pushup_side_v1",
        floor.CHECKS,
        cfg.digest(),
        "offline",
    )
    _, pairs, closed = floor.rep_inputs(
        frames, clip, a - offset, b - offset, ctx, cfg, 1
    )
    raw, _ = floor.evaluate_checks(pairs, closed, ctx, cfg.rules)
    vertical, support = arm_evidence(pairs, closed, cfg.rules)
    prior = row["range_held"]
    if raw.verdict != "unknown" and raw.verdict != prior:
        raise ValueError(
            "The registered earlier fallback should preserve definite base decisions"
        )
    v = sustained_high_arm(vertical)
    both = v and sustained_high_arm(support)
    return {
        "panel": group,
        "person": row["person"],
        "clip": code,
        "frames": [a, b],
        "duration_seconds": (pairs[-1][0].meta.t_ms - pairs[0][0].meta.t_ms) / 1000,
        "truth": "fail" if row["range"] == "shallow" else row["range"],
        "base": raw.verdict,
        "base_reason": raw.reason_code,
        "prior": prior,
        "vertical": vertical,
        "support_normal": support,
        "corroborated_shallow": both,
        "previously_rejected_only": "fail" if prior == "unknown" and both else prior,
        "both_axes": "fail" if raw.verdict == "unknown" and both else prior,
        "vertical_only": "fail" if raw.verdict == "unknown" and v else prior,
    }


def table(rows):
    return {
        method: summarize(
            [(r["truth"], r[method], r["duration_seconds"], r["person"]) for r in rows]
        )
        for method in (
            "prior",
            "previously_rejected_only",
            "both_axes",
            "vertical_only",
        )
    }


def run(out):
    if out.exists():
        raise FileExistsError(out)
    cfg = load_config(CONFIG)
    rows = [evaluate(*args, cfg) for args in evidence_rows()]
    groups = {
        g: [r for r in rows if r["panel"] == g] for g in ("original", "unused", "mmfit")
    }
    if [len(g) for g in groups.values()] != [132, 28, 6]:
        raise ValueError("Incomplete range test population")
    summary = {g: table(v) for g, v in groups.items()}
    write_json(
        out,
        {
            "plan_sha256": sha256(PLAN),
            "source_sha256": {
                p.name: sha256(p) for p in (REFERENCE, MMFIT, INDEX, REVIEW)
            },
            "tables": summary,
            "repetitions": rows,
        },
    )
    for g, methods in summary.items():
        for method, s in methods.items():
            print(g, method, s["macro_f1"], s["confusion"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    run(parser.parse_args().out)
