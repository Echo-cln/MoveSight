"""Select unused floor-video intervals by joint visibility and replay frozen visual readings."""

from argparse import ArgumentParser
from collections import defaultdict
from itertools import groupby
from pathlib import Path

from study_c_floor_motion import PANELS, floor, load_panel
from study_c_late_floor import CONFIG, EVIDENCE, LABELS, SOURCES
from study_c_upper_arm import landmarks_valid, upper_arm


def panels():
    labels, sources = floor.locked_inputs(LABELS, SOURCES)
    poses = floor.load_poses(EVIDENCE / "floor_poses.jsonl.gz", labels, sources)
    return labels, sources, poses


def screen():
    labels, sources, poses = panels()
    rules = floor.load_config(CONFIG).rules

    def valid(point):
        x, y, visibility, presence = point
        return (
            0 <= x <= 1
            and 0 <= y <= 1
            and rules.min_visibility <= visibility <= 1
            and rules.min_presence <= presence <= 1
        )

    previous = defaultdict(set)
    for panel in PANELS:
        old, _, _ = load_panel(panel)
        for key, clip in old.items():
            for rep in clip["reps"]:
                previous[key].update(range(rep["first"], rep["last"] + 2))
    rows = []
    eligible = []
    for key, clip in sorted(labels.items()):
        for rep in clip["reps"]:
            previous[key].update(range(rep["first"], rep["last"] + 2))
        frames = poses[key]
        last = clip["reps"][-1]
        side, _, _ = floor.side_and_turn(frames[last["first"] : last["last"] + 1], clip, rules)
        missing = {}
        for i, _, _, _, points in frames:
            if i in previous[key] or not points:
                continue

            if all(valid(points[j + side]) for j in (11, 13, 27)):
                missing[i] = not valid(points[15 + side])
        for _, chunk in groupby(enumerate(missing), key=lambda kv: kv[1] - kv[0]):
            ids = [i for _, i in chunk]
            if len(ids) >= 8:
                item = {
                    "clip": key,
                    "person": sources[key]["person_group"],
                    "first": ids[0],
                    "last": ids[-1],
                    "usable_frames": len(ids),
                    "wrist_missing": sum(missing[i] for i in ids),
                    "side": floor.SIDES[side],
                    "missing_frames": [i for i in ids if missing[i]],
                }
                rows.append(item)
                if item["wrist_missing"] and item["person"] != 5:
                    eligible.append(item)
    selected = []
    for person in sorted({r["person"] for r in eligible}):
        p = [r for r in eligible if r["person"] == person]
        selected.extend(sorted(p, key=lambda r: (-r["wrist_missing"], r["clip"], r["first"]))[:2])
    return {"considered_clips": len(labels), "possible_windows": rows, "selected": selected}


def score(path):
    labels, sources, poses = panels()
    cfg = floor.load_config(CONFIG)
    refs = floor.read(path)
    held = []
    inventory = floor.read(EVIDENCE / "wrist_screen.json")
    used = defaultdict(set)
    for q in refs["reps"]:
        key = q["clip"]
        c = labels[key]
        options = (
            inventory["possible_windows"] if sources[key]["person_group"] == 5 else inventory["selected"]
        )
        indices = set(range(q["first"], q["last"] + 1))
        if (
            not q["first"] < q["bottom"] < q["last"]
            or used[key] & indices
            or not any(
                w["clip"] == key and w["first"] <= q["first"] and w["last"] >= q["last"] for w in options
            )
        ):
            raise ValueError("Review repetition outside distinct, previously unused source windows")
        used[key].update(indices)
        ctx = floor.SetContext(
            key, "set", 1, "pushup", "manual", "pushup_side_v1", floor.CHECKS, cfg.digest(), "offline"
        )
        details, pairs, close = floor.rep_inputs(poses[key], c, q["first"], q["last"], ctx, cfg, 1)
        check, _ = floor.evaluate_checks(pairs, close, ctx, cfg.rules)
        a = upper_arm(pairs, cfg.rules)
        offset = floor.SIDES.index(details["side"])
        missing = sum(not landmarks_valid([p.landmarks[15 + offset]], cfg.rules) for p, _ in pairs)
        alternative = (
            "fail"
            if check.verdict == "unknown" and missing and a["status"] == "candidate_shallow"
            else check.verdict
        )
        held.append(
            {
                "clip": key,
                "person": sources[key]["person_group"],
                "first": q["first"],
                "last": q["last"],
                "reference": q["range"],
                "current": check.verdict,
                "reason": check.reason_code,
                "side": details["side"],
                "wrist_missing": missing,
                "diagnostic": a,
                "wrist_limited": alternative,
            }
        )
    return held


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--labels", type=Path)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    if args.out.exists():
        p.error("Use a new output file")
    result = score(args.labels) if args.labels else screen()
    floor.write_json(args.out, result)
    print(result if args.labels else result["selected"])
