"""Evaluate the frozen depth rule on full author-segmented, expert-rated FMS Kinect episodes."""

import argparse
from collections import Counter
from itertools import pairwise
from math import hypot, isfinite
from pathlib import Path
from statistics import median

from fetch_c_fms_timed_pilot import EVIDENCE, PLAN
from replay_c_grouped_range import public_final
from report_c_effectiveness import summarize
from study_c_fms_keyframe_depth import decide
from study_c_grouped_floor import score
from study_c_side_camera_squat import (
    CHECKS,
    AnalysisContext,
    EventMeta,
    FrameMeta,
    Landmark,
    MotionFrame,
    PoseFrame,
    RepEvent,
    SetContext,
    load_config,
)
from study_c_side_pushups import ROOT, read, sha256, write_json

RULE = ROOT / "configs/experimental_expert_squat_depth.json"
ADAPTER = ROOT / "configs/c_fms_kinect_adapter.json"
SOURCES = EVIDENCE / "fms_timed_sources.json"
MAPPING = {5: 11, 12: 12, 18: 23, 22: 24, 19: 25, 23: 26, 20: 27, 24: 28}
W, H = 1920, 1080


def native_data(meta, cache):
    p = cache / "trajectories" / meta["member"]["name"]
    if sha256(p) != meta["json_sha256"]:
        raise ValueError("Native trajectory no longer matches registered take")
    doc = read(p)
    frames = doc["frames"]
    ids = [f["frame_id"] for f in frames]
    times = [f["timestamp_usec"] for f in frames]
    if (
        len(ids) != doc["total_frames"]
        or ids != doc["original_frmae_num"]
        or not frames
    ):
        raise ValueError("Inconsistent native frame IDs")
    if any(b <= a for a, b in pairwise(ids)) or any(b <= a for a, b in pairwise(times)):
        raise ValueError("Nonmonotonic native episode")
    identities = set()
    for f in frames:
        if f["num_bodies"] != len(f["bodies"]):
            raise ValueError("Native body count mismatch")
        identities.update(body["body_id"] for body in f["bodies"])
    return frames, ids, times, len(identities) == 1


def points_at(frame):
    points = {}
    if len(frame["bodies"]) != 1:
        return points
    body = frame["bodies"][0]
    for native, joint in MAPPING.items():
        x, y = body["joint_position_2d_color"][native]
        conf = body["confidence_level"][native]
        if conf not in (0, 1, 2, 3):
            raise ValueError("Unsupported sensor confidence")
        if conf >= 2 and isfinite(x) and isfinite(y) and 0 <= x < W and 0 <= y < H:
            points[joint] = (x, y, conf)
    return points


def height(points, side):
    hip = points.get(23 + side)
    knee = points.get(25 + side)
    if hip is None or knee is None:
        return None
    shoulder = points.get(11 + side)
    ankle = points.get(27 + side)
    if shoulder and ankle and shoulder[1] - hip[1] >= 5 and knee[1] - ankle[1] >= 5:
        return None
    dx, dy = knee[0] - hip[0], knee[1] - hip[1]
    length = hypot(dx, dy)
    return dy / length if length >= 5 else None


def torso_diagnostic(points):
    rows = [(i, p) for i, p in enumerate(points) if 23 in p and 24 in p]
    count = len(points)
    if not rows:
        return None
    centers = {i: (p[23][1] + p[24][1]) / 2 for i, p in rows}
    k = max(1, count // 5)
    first = [v for i, v in centers.items() if i < k]
    last = [v for i, v in centers.items() if i >= count - k]
    if not first or not last:
        return None
    bottom = max(centers, key=centers.get)
    return {
        "bottom_index": bottom,
        "frame_count": count,
        "drop_from_first_fifth_px": round(centers[bottom] - median(first), 3),
        "rise_to_last_fifth_px": round(centers[bottom] - median(last), 3),
    }


def replay(meta, points, ids, us, side, cfg):
    person = "fms-" + meta["person"]
    rep_id = person + "-m01-e2"
    context = SetContext(
        person,
        "side",
        1,
        "squat",
        "manual",
        "squat_side_v1",
        CHECKS,
        cfg.digest(),
        "offline",
    )
    joined = AnalysisContext(context)
    times = [round(t / 1000) for t in us]
    side_name = ("left_side", "right_side")[side]
    pairs = []
    for i, t, p in zip(ids, times, points, strict=True):
        source = FrameMeta("1.0.1", person, i, t, W, H, t * 1000000)
        landmarks = [None] * 33
        for j, (x, y, _) in p.items():
            landmarks[j] = Landmark(x / W, y / H, 0.0, 1.0, None)
        pose = PoseFrame(
            source,
            tuple(landmarks),
            "tracked" if p else "no_person",
            side_name,
            "manual",
            None,
            (),
            joined,
        )
        motion = MotionFrame(
            source,
            "side",
            "squat",
            "unknown",
            times[0],
            rep_id,
            0,
            bool(p),
            (),
            None,
            None,
            joined,
        )
        pairs.append((pose, motion))
    end = times[-1] + 1
    event = EventMeta(
        "1.0.1", rep_id + "-close", person, "side", 1, end, end * 1000000, "motion"
    )
    close = RepEvent(
        event,
        "rep.closed",
        rep_id,
        "squat",
        1,
        "completed",
        times[0],
        end,
        ids[0],
        ids[-1] + 1,
        1,
        None,
    )
    res = public_final(context, pairs, close, cfg, "squat_depth")
    return {
        "decision": res.verdict,
        "reason": res.reason_code,
        "evidence_ms": [res.start_ms, res.end_ms],
    }


def run(cache, out):
    if out.exists():
        raise FileExistsError(out)
    cfg = load_config(RULE)
    registered = read(SOURCES)
    if registered["plan_sha256"] != sha256(PLAN):
        raise ValueError("Changed episode selection")
    rows = []
    cross_clock = []
    for r in registered["rows"]:
        frames, ids, us, identity = native_data(r, cache)
        points = [points_at(f) if identity else {} for f in frames]
        if r["task"] == "trunk_expert":
            idx = r["frame_in_episode"] - 1
            orig = r["frame_in_take"]
            cross_clock.append(
                {
                    "person": r["person"],
                    "image": r["image"],
                    "reference": r["reference"],
                    "side_ids": [ids[0], ids[-1]],
                    "side_us": [us[0], us[-1]],
                    "native_missing_ids": ids[-1] - ids[0] + 1 - len(ids),
                    "no_single_body_frames": sum(f["num_bodies"] != 1 for f in frames),
                    "single_identity": identity,
                    "front_take_id": orig,
                    "side_id_at_front_episode_index": ids[idx]
                    if 0 <= idx < len(ids)
                    else None,
                    "side_us_at_front_take_id": us[ids.index(orig)]
                    if orig in ids
                    else None,
                    "frame_match": "unverified_cross_camera_time",
                }
            )
            continue
        side_scores = []
        results = []
        episode_index, original = r["source_frame_indices"]
        matched = 0 < episode_index <= len(ids) and ids[episode_index - 1] == original
        for side in (0, 1):
            curve = [height(p, side) for p in points]
            strength = [
                min(p[23 + side][2], p[25 + side][2])
                for p in points
                if 23 + side in p and 25 + side in p
            ]
            side_scores.append((sum(v is not None for v in curve), sum(strength)))
            result = replay(r, points, ids, us, side, cfg)
            result.update(
                {
                    "keyframe": decide(curve[episode_index - 1], 0.15, 0.0)
                    if matched
                    else "unknown",
                    "heights": curve,
                }
            )
            results.append(result)
        near = max((0, 1), key=lambda s: side_scores[s])
        item = {
            "person": r["person"],
            "reference": r["reference"],
            "expert": r["expert_hip_height"],
            "image": r["image"],
            "episode_index_one_based": episode_index,
            "take_frame": original,
            "exact_native_keyframe_match": matched,
            "ids": ids,
            "timestamp_usec": us,
            "duration_seconds": (us[-1] - us[0]) / 1e6,
            "identity_constant": identity,
            "points_per_side": side_scores,
            "primary_side": near,
            "hip_travel": torso_diagnostic(points),
            "anatomical_sides": results,
        }
        for output, key in [("cycle", "decision"), ("keyframe", "keyframe")]:
            left, right = (p[key] for p in results)
            item[output] = {
                "left": left,
                "right": right,
                "primary": results[near][key],
                "consensus": left if left == right else "unknown",
            }
        rows.append(item)
    stats = {}
    for mode in ("cycle", "keyframe"):
        stats[mode] = {}
        for side in ("left", "right", "primary", "consensus"):
            if mode == "cycle":
                series = [
                    (r["reference"], r[mode][side], r["duration_seconds"], r["person"])
                    for r in rows
                ]
                stats[mode][side] = summarize(series)
            else:
                stats[mode][side] = score(
                    [r["reference"] for r in rows],
                    [r[mode][side] for r in rows],
                    ("pass", "fail"),
                )
        print(
            mode,
            stats[mode]["primary"]["macro_f1"],
            stats[mode]["primary"]["confusion"],
        )
    if (
        Counter(r["reference"] for r in rows) != {"pass": 4, "fail": 4}
        or len(cross_clock) != 8
    ):
        raise ValueError("Incomplete two-task roster")
    write_json(
        out,
        {
            "plan_sha256": sha256(PLAN),
            "adapter_sha256": sha256(ADAPTER),
            "source_sha256": sha256(SOURCES),
            "rule_sha256": sha256(RULE),
            "metrics": stats,
            "rows": rows,
            "pushup_side_clock_audit": cross_clock,
        },
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cache", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    run(a.cache, a.out)
