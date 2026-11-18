"""Run the current B and C on the continuous camera blocks containing the knee misses.

Each camera is its own offline session. The source provides real MediaPipe
landmarks and repetition intervals. Only the extent of each block comes from
those intervals. B supplies all phases and cycle events inside the block.
"""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from movesight.contracts.models import FrameMeta, Landmark, PoseFrame, SetContext
from movesight.coaching.config import load_config, PROFILES
from movesight.coaching.demo import execute_stream
from movesight.coaching.io import write_json
from movesight.coaching.public_sample import sha256
from movesight.motion.replay import replay_rows
from review_c_source_windows import load_json, TARGETS


def stream_poses(points, first, width, height, session, view):
    import math

    for frame_id, frame in enumerate(points, first):
        time_ms = round(frame_id * 1000 / 30)
        # There is no capture clock in the arrays. B replay uses this simulated
        # clock only for DTO ordering. Media times/frame IDs are source values.
        meta = FrameMeta("2.0.0", session, frame_id, time_ms, width, height,
                         1_000_000_000 + time_ms * 1_000_000)
        landmarks = tuple(Landmark(float(x), float(y), float(z), float(v), None)
                          if all(map(math.isfinite, (x, y, z, v))) and 0 <= v <= 1 else None
                          for x, y, z, v in frame)
        state = "tracked" if any(p and p.visibility > 0 for p in landmarks) else "no_person"
        yield PoseFrame(meta, landmarks, state, view, "manual", None, ())


def compare_views(out):
    import numpy as np

    root = ROOT / "data/public/rehab26"
    with (root / "Segmentation.csv").open(encoding="utf-8-sig", newline="") as handle:
        annotations = list(csv.DictReader(handle, delimiter=";"))
    frozen = load_json(TARGETS)["priority_knee_clips"]
    groups = {(t["person"], t["camera"]) for t in frozen}
    expected = {t["pose_file"]: t["pose_sha256"] for t in frozen}
    config = load_config(ROOT / "configs/experimental_projection_research.json")
    records = []
    for person, front_camera in sorted(groups):
        orientation = "0" if front_camera == 1 else "90"
        labels = [r for r in annotations if r["video_id"] == "ex6_" + person
                  and r["person_orientation"] == orientation]
        first = min(int(r["first_frame"]) for r in labels)
        last = max(int(r["last_frame"]) for r in labels)
        for camera in (front_camera, 4 - front_camera):
            stem = f"ex6_{person}_cam{camera}"
            path = root / "poses/mediapipe/ex6" / (stem + "_2d.npy")
            if sha256(path) != expected[path.relative_to(ROOT).as_posix()]:
                raise ValueError("Pose source differs from the V0.6 target")
            points = np.load(path, allow_pickle=False, mmap_mode="r")[first:last + 1]
            if points.shape != (last - first + 1, 33, 4):
                raise ValueError("Incomplete camera block")
            meta = load_json(root / "metadata" / (stem + ".json"))
            if camera == front_camera:
                view, profile = "front", "squat_front_v1"
            else:
                # Fix a side for the block using only the first 15 samples,
                # before any motion/quality result or annotation is consulted.
                left = np.nanmedian(points[:15, [23, 25, 27], 3])
                right = np.nanmedian(points[:15, [24, 26, 28], 3])
                view = "left_side" if left >= right else "right_side"
                profile = "squat_side_v1"
            session = f"recorded-{stem}-orientation-{orientation}"
            context = SetContext(session, session + "-set", 1, "squat", "manual", profile,
                                 PROFILES[profile][1], config.digest(), "offline")
            poses = stream_poses(points, first, meta["width"], meta["height"], session, view)
            # Cross the JSON replay boundary as B's exporter does (tuples
            # become JSON arrays). C intentionally validates the wire types.
            rows = [json.loads(json.dumps(r, allow_nan=False))
                    for r in replay_rows(poses, context, config.to_dict(), synthetic=False)]
            reasons = Counter(reason for row in rows if row["kind"] == "frame"
                              for reason in row["motion"]["state"]["reason_codes"])
            result = execute_stream(rows, fake_delivery=False)
            closed = [r for r in result["reps"] if r.event_type == "rep.closed"]
            finals = [q for q in result["qualities"] if q.stage == "final"]
            if (Counter(r.rep_id for r in closed) != Counter(q.rep_id for q in finals)
                    or len({q.rep_id for q in finals}) != len(finals)):
                raise ValueError("Expected one C final per closed B cycle")
            by_rep = {r.rep_id: r for r in closed}
            events = [{"rep_id": q.rep_id, "status": by_rep[q.rep_id].status,
                       "source_first_frame": by_rep[q.rep_id].start_frame_id,
                       "source_last_frame": by_rep[q.rep_id].end_frame_id, "overall": q.overall,
                       "checks": [{"check_id": c.check_id, "verdict": c.verdict, "reason": c.reason_code,
                                   "start_ms": c.start_ms, "end_ms": c.end_ms} for c in q.checks]} for q in finals]
            records.append({"person": person, "camera": camera, "relative_view": view, "orientation": orientation,
                            "first": first, "last": last, "frames": len(points), "author_repetitions_in_block": len(labels),
                            "b_motion_reasons": dict(reasons), "b_closures": dict(Counter(r.status for r in closed)),
                            "c_finals": dict(Counter(q.overall for q in finals)), "events": events})
    out.mkdir(parents=True, exist_ok=False)
    write_json(out / "views.json", {"motion_version": rows[0]["motion_version"],
               "coaching_config_sha256": config.digest(), "source_csv_sha256": sha256(root / "Segmentation.csv"),
               "pose_sha256": expected,
               "scope": "Exposed REHAB26 authors' poses, source role/view adapted locally; production B and C, offline clocks",
               "selection": "All four complete person/orientation blocks containing the five V0.6 targets, two cameras separately",
               "views": records})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    compare_views(parser.parse_args().out)
