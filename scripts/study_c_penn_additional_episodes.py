"""Evaluate previously unused Penn cycles on spatial geometry and explicit clock assumptions."""

import argparse
import gzip
import json
from pathlib import Path

from capture_c_floor_contours import all_segments
from capture_c_floor_relative_depth import load_depths
from capture_c_penn_posture_calibration import EPISODE_PLAN
from replay_c_grouped_range import public_final
from study_c_external_floor_panels import EVIDENCE, LABEL, floor
from study_c_floor_causal_posture import FROZEN
from study_c_floor_relative_depth import fit, predict, predictors
from study_c_penn_floor import PENN, capture, confusion, identity

SOURCE = EVIDENCE / "penn_episode_sources.json"
REVIEW = EVIDENCE / "penn_episode_review.json"
POSES = EVIDENCE / "penn_episode_joints.jsonl.gz"


def readings(poses, review, source):
    tracks, depths = {}, {}
    refs = floor.read(review)
    pending = {
        (k, i)
        for k, m in refs["clips"].items()
        for r in m["reps"]
        for i in range(r["first"], r["last"] + 1)
    }
    with gzip.open(poses, "rt", encoding="utf8") as fp:
        head = json.loads(next(fp))
        if (
            any(
                head.get(k) != v
                for k, v in identity(review, source, EPISODE_PLAN).items()
            )
            or head["model_sha256"] != floor.MODEL_SHA
        ):
            raise ValueError("Unexpected clock-free capture provenance")
        for line in fp:
            key, i, w, h, points, _ = json.loads(line)
            if (key, i) not in pending or len(points) not in (0, len(PENN)):
                raise ValueError("Absent or duplicate image or detector joints")
            pending.remove((key, i))
            tracks[key, i] = (i, i, w, h, dict(zip(PENN, [p[:4] for p in points])))
            depths[key, i] = i, dict(zip(PENN, [p[4] for p in points]))
    if pending:
        raise ValueError("Incomplete reviewed episode")
    return refs["clips"], tracks, depths


def timed(key, clip, frames, fps, cfg):
    first, last = frames[0][0], frames[-1][0]
    # The only extra time is the close boundary after the final observed image.
    # Neither this boundary nor any placeholder is sent through as a pose.
    native = [None] * (first)
    native.extend(
        (i, round((i - 1) * 1000 / fps), w, h, pts) for i, _, w, h, pts in frames
    )
    native.append((last + 1, round(last * 1000 / fps)))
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
    detail, pairs, close = floor.rep_inputs(native, clip, first, last, ctx, cfg, 1)
    result = public_final(ctx, pairs, close, cfg, "pushup_trunk_control")
    return {
        "decision": result.verdict,
        "reason": result.reason_code,
        "turn": detail["measured_turn_frame"],
        "source_frames": [first, last],
    }


def evaluate(poses, out):
    manual, tracks, depths = readings(poses, REVIEW, SOURCE)
    fields = ("person", "label", "held_18", "duration_seconds")
    refs = {
        (r["clip"], *r["frames"]): {k: r[k] for k in fields}
        for r in floor.read(FROZEN)["floor"]["rows"]
    }
    tr = predictors(
        all_segments(), load_depths(EVIDENCE / "floor_relative_depths.jsonl.gz"), refs
    )
    trained = fit(tr, "xyz")
    cfg = floor.load_config(floor.ROOT / "configs/experimental_phase_floor_trunk.json")
    results = []
    for key, info in manual.items():
        for rep in info["reps"]:
            a, b = rep["first"], rep["last"]
            frames = [tracks[key, i] for i in range(a, b + 1)]
            ref = {
                (key, a, b): {
                    "person": key,
                    "label": rep["trunk"],
                    "held_18": "unknown",
                }
            }
            features = predictors([("penn", key, info, frames, key)], depths, ref)[0]
            prediction = predict(features, "xyz", trained)
            p = prediction["probabilities"]
            alert = p["sag"] is not None and max(p["sag"], p["pike"]) >= 0.80
            rpm = {}
            for fps in (24, 25, 30):
                prior = timed(key, info, frames, fps, cfg)
                rpm[str(fps)] = {
                    **prior,
                    "relative_depth": "fail" if alert else prior["decision"],
                }
            results.append(
                {
                    "clip": key,
                    "frames": [a, b],
                    "bottom": rep["bottom"],
                    "label": rep["trunk"],
                    "truth": LABEL[rep["trunk"]],
                    "possible_scene_overlap": info.get("possible_scene_overlap"),
                    "spatial": prediction["decisions"]["standalone"],
                    "probabilities": p,
                    "assumed_rates": rpm,
                }
            )
    tables = {}
    for name, rows in (
        ("all", results),
        (
            "without_flagged_scenes",
            [r for r in results if not r["possible_scene_overlap"]],
        ),
    ):
        measures = [
            {
                "label": r["label"],
                "spatial": {"decision": r["spatial"]},
                **{
                    fps: {"decision": r["assumed_rates"][fps]["relative_depth"]}
                    for fps in ("24", "25", "30")
                },
            }
            for r in rows
        ]
        tables[name] = {
            k: confusion(measures, k) for k in ("spatial", "24", "25", "30")
        }
    floor.write_json(
        out,
        {
            "plan_sha256": floor.sha256(EPISODE_PLAN),
            "source_sha256": floor.sha256(SOURCE),
            "review_sha256": floor.sha256(REVIEW),
            "poses_sha256": floor.sha256(poses),
            "native_rate": None,
            "training_people": trained[2],
            "rows": results,
            "tables": tables,
        },
    )
    print("episodes", len(results), tables, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("task", choices=("capture", "evaluate"))
    p.add_argument("--cache", type=Path)
    p.add_argument("--model", type=Path)
    p.add_argument("--poses", type=Path, default=POSES)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    if a.out.exists():
        raise FileExistsError(a.out)
    if a.task == "capture":
        if not a.cache or not a.model:
            p.error("capture requires the selected source directory and Lite model")
        capture(
            a.cache,
            a.model,
            a.out,
            review=REVIEW,
            sources_path=SOURCE,
            plan=EPISODE_PLAN,
        )
    else:
        evaluate(a.poses, a.out)
