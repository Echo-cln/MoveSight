"""Test a wrist-independent range cue without altering any runtime rule."""

from argparse import ArgumentParser
from collections import Counter
from itertools import groupby, pairwise
from math import dist, isfinite
from pathlib import Path
from statistics import median

import study_c_mmfit_floor as mm
from study_c_floor_motion import PANELS, floor, load_panel
from study_c_late_floor import CONFIG, EVIDENCE, LABELS, SOURCES

from movesight.coaching._core.rules.side_view import _observe


def landmarks_valid(points, rules):
    return all(
        p is not None
        and all(isfinite(v) for v in (p.x, p.y, p.visibility))
        and 0 <= p.x <= 1
        and 0 <= p.y <= 1
        and rules.min_visibility <= p.visibility <= 1
        and (p.presence is None or rules.min_presence <= p.presence <= 1)
        for p in points
    )


def upper_arm(pairs, rules):
    if not pairs or len({(p.view, p.meta.width, p.meta.height) for p, _ in pairs}) != 1:
        return {"status": "inconsistent_view"}
    observations = []
    for pose, motion in pairs:
        if pose.view not in floor.SIDES or pose.tracking_status != "tracked":
            return {"status": "no_side_pose"}
        side = floor.SIDES.index(pose.view)
        points = [pose.landmarks[j + side] for j in (11, 13, 27)]
        if not landmarks_valid(points, rules):
            return {"status": "missing_shoulder_elbow_ankle"}
        shoulder, elbow, ankle = [(p.x * pose.meta.width, p.y * pose.meta.height) for p in points]
        length = dist(shoulder, elbow)
        if length < rules.min_reference_length_px or abs(ankle[0] - shoulder[0]) < 2 * abs(
            ankle[1] - shoulder[1]
        ):
            return {"status": "projection"}
        observations.append(
            (
                motion.phase,
                pose.meta.t_ms,
                ankle[1] - shoulder[1],
                length,
                (elbow[1] - shoulder[1]) / length,
            )
        )
    if any(not 0 < b[1] - a[1] <= rules.stable_window_ms for a, b in pairwise(observations)):
        return {"status": "time_gap"}
    groups = [(phase, list(rows)) for phase, rows in groupby(observations, key=lambda v: v[0])]
    if [k for k, _ in groups] != ["lowering", "turning", "rising"]:
        return {"status": "incomplete_cycle"}
    down, bottom, up = [rows for _, rows in groups]
    starts = [r for r in down if r[1] <= (down[0][1] + down[-1][1]) / 2]
    ends = [r for r in up if r[1] >= (up[0][1] + up[-1][1]) / 2]
    if any(len(s) < rules.min_valid_samples for s in (starts, bottom, ends)):
        return {"status": "insufficient_edge_or_turn"}
    scale = median(r[3] for r in observations)
    lowest = median(r[2] for r in bottom)
    travel = [(median(r[2] for r in s) - lowest) / scale for s in (starts, ends)]
    vertical = min(r[4] for r in observations)
    match = vertical >= 0.5 and all(0.10 <= v <= 0.50 for v in travel)
    return {
        "status": "candidate_shallow" if match else "does_not_match",
        "minimum_vertical_fraction": round(vertical, 4),
        "descent_ascent": [round(v, 4) for v in travel],
    }


def clips():
    for panel in (*PANELS, "late"):
        if panel == "late":
            labels, sources = floor.locked_inputs(LABELS, SOURCES)
            poses = floor.load_poses(EVIDENCE / "floor_poses.jsonl.gz", labels, sources)
        else:
            labels, sources, poses = load_panel(panel)
        for k, c in labels.items():
            if c["variant"] == "palms_toes_floor":
                yield panel, k, sources[k]["person_group"], c, poses[k], c["reps"], 0
    labels, windows = mm.locked_windows()
    _, poses = mm.load_window_poses(mm.DEFAULT_POSES, windows, mm.pose_identity(labels))
    for k, (_, s, c, w, _) in windows.items():
        if c["status"] == "primary":
            yield "mmfit", k, s["person"], c, poses[k], w["reps"], w["first"]


def study(out):
    cfg = floor.load_config(CONFIG)
    rows = []
    for panel, key, person, c, frames, reps, base in clips():
        ctx = floor.SetContext(
            key, "set", 1, "pushup", "manual", "pushup_side_v1", floor.CHECKS, cfg.digest(), "offline"
        )
        for index, ref in enumerate(reps, 1):
            detail, pairs, closed = floor.rep_inputs(
                frames, c, ref["first"] - base, ref["last"] - base, ctx, cfg, index
            )
            check, _ = floor.evaluate_checks(pairs, closed, ctx, cfg.rules)
            arm = upper_arm(pairs, cfg.rules)
            near = floor.SIDES.index(detail["side"])
            wrist_missing = sum(not landmarks_valid([p.landmarks[15 + near]], cfg.rules) for p, _ in pairs)
            obs = [_observe(i, p, m, "pushup_range", cfg.rules) for i, (p, m) in enumerate(pairs)]
            far_wrist_valid = sum(landmarks_valid([p.landmarks[16 - near]], cfg.rules) for p, _ in pairs)
            matched = check.verdict == "unknown" and arm["status"] == "candidate_shallow"
            rows.append(
                {
                    "panel": panel,
                    "clip": key,
                    "person": person,
                    "rep": index,
                    "first": ref["first"],
                    "last": ref["last"],
                    "visual_bottom": ref["bottom"],
                    "reference": ref["range"],
                    "current": check.verdict,
                    "current_reason": check.reason_code,
                    "diagnostic": arm,
                    "alternative": "fail" if matched else check.verdict,
                    "wrist_limited": "fail" if matched and wrist_missing else check.verdict,
                    "near_wrist_missing": wrist_missing,
                    "far_wrist_valid": far_wrist_valid,
                    "frames": len(pairs),
                    "arm_invalid": dict(Counter(r.reason for r in obs if r.reason)),
                }
            )
    tables = {}
    for panel in ("late", "older_mendeley", "mmfit"):
        group = [
            r for r in rows if (r["panel"] in PANELS if panel == "older_mendeley" else r["panel"] == panel)
        ]
        tables[panel] = {
            m: {
                k: dict(Counter(r[m] for r in group if r["reference"] == k))
                for k in ("pass", "shallow", "unknown")
            }
            for m in ("current", "alternative", "wrist_limited")
        }
    floor.write_json(out, {"config": cfg.digest(), "reps": len(rows), "tables": tables, "rows": rows})
    print(
        len(rows),
        [
            (r["panel"], r["clip"], r["reference"], r["near_wrist_missing"])
            for r in rows
            if r["alternative"] != r["current"]
        ],
        flush=True,
    )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    if a.out.exists():
        p.error("Use a new output file")
    study(a.out)
