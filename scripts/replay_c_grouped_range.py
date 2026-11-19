"""Replay the full-fit grouped floor models through C's public API."""

import argparse
from dataclasses import replace
from pathlib import Path

from study_c_grouped_floor import predict, score, truth_binary, vector
from study_c_side_pushups import ROOT, read, write_json
from study_c_upper_arm import clips, floor

from movesight.coaching._boundary import to_public
from movesight.coaching._core.rules.floor_range import range_vector
from movesight.coaching._core.rules.floor_trunk import trunk_vector
from movesight.coaching._core.rules.side_view import _observe
from movesight.coaching._core.runtime import FakeClock, SequentialIds
from movesight.coaching.engine import RuleBasedCoachingEngine
from movesight.coaching.registry import definitions
from movesight.contracts import models as dto


def public_final(ctx, pairs, close, cfg, check_id="pushup_range"):
    ctx, close = to_public(ctx), to_public(close)
    close = replace(
        close,
        start_frame_id=pairs[0][0].meta.frame_id,
        end_frame_id=pairs[-1][0].meta.frame_id + 1,
    )
    start = replace(
        close,
        event_type="rep.started",
        status="started",
        end_ms=None,
        end_frame_id=None,
        completed_index=None,
        meta=replace(
            close.meta,
            event_id=close.rep_id + "-start",
            source_t_ms=close.start_ms,
            emitted_mono_ns=close.start_ms * 1000000,
        ),
    )
    clock = FakeClock()
    engine = RuleBasedCoachingEngine(cfg, clock, SequentialIds(ctx.session_id))
    engine.reset(ctx)
    for i, (p, m) in enumerate(pairs):
        pose, motion = to_public(p), to_public(m)
        clock.set_ns(pose.meta.captured_mono_ns)
        if pose.tracking_status == "no_person":
            motion = replace(motion, can_count=False, reason_codes=("NO_PERSON",))
        engine.process(pose, dto.MotionResult(motion, (start,) if i == 0 else ()), ctx)
    clock.set_ns(close.meta.emitted_mono_ns)
    boundary = dto.Boundary(
        ctx.context_rev, ctx.set_id, close.end_ms, close.end_frame_id, "stop"
    )
    (final,) = engine.flush((close,), boundary, ctx).quality_events
    if final.stage != "final" or engine.open_rep_ids:
        raise ValueError("Missing closed-cycle result")
    return next(c for c in final.checks if c.check_id == check_id)


def run(features, fit_file, out, task="range"):
    if out.exists():
        raise FileExistsError(out)
    rows = {(r["clip"], r["first"]): r for r in read(features)}
    if task not in ("range", "trunk"):
        raise ValueError("Unsupported floor task")
    check = "pushup_range" if task == "range" else "pushup_trunk_control"
    expected_version = "1.6.0" if task == "range" else "1.7.0"
    normal = "pass" if task == "range" else "straight"
    cfg = floor.load_config(ROOT / f"configs/experimental_grouped_floor_{task}.json")
    version = definitions(cfg)[check].check_version
    if version != expected_version:
        raise ValueError("Unexpected assessment definition")
    model = read(fit_file)["full_models"][task]
    results = []
    for panel, key, _, clip, frames, reps, base in clips():
        for i, label in enumerate(reps, 1):
            row = rows[key, label["first"]]
            ctx = floor.SetContext(
                f"{key}-{i}",
                "set",
                1,
                "pushup",
                "manual",
                "pushup_side_v1",
                floor.CHECKS,
                cfg.digest(),
                "offline",
            )
            detail, pairs, close = floor.rep_inputs(
                frames, clip, label["first"] - base, label["last"] - base, ctx, cfg, 1
            )
            side = floor.SIDES.index(detail["side"])
            if task == "range":
                x = range_vector(
                    pairs, cfg.rules, _observe, (11 + side, 13 + side, 27 + side)
                )
                original = vector(row, "full_arm") or vector(row, "arm")
            else:
                x = trunk_vector(pairs, cfg.rules, _observe)
                original = vector(row, "trunk")
            if x != original:
                raise ValueError(
                    f"Research and portable features differ: {key} {label['first']}"
                )
            proposed, p = predict(row, task, model["models"])
            expected = row["baseline_" + task]
            if expected == "unknown" and p >= model["threshold"]:
                expected = truth_binary([proposed], normal)[0]
            if expected == "shallow":
                expected = "fail"
            c = public_final(ctx, pairs, close, cfg, check)
            if c.verdict != expected:
                raise ValueError(
                    f"Public replay differs: {key} {label['first']} {c.verdict} {expected}"
                )
            results.append(
                {
                    "panel": panel,
                    "cohort": row["cohort"],
                    "group": row["group"],
                    "clip": key,
                    "first": label["first"],
                    "truth": row[task],
                    "baseline": row["baseline_" + task],
                    "public_final": c.verdict,
                    "reason": c.reason_code,
                    "evidence_ms": [c.start_ms, c.end_ms],
                    "check_version": version,
                }
            )
    if len(results) != len(rows):
        raise ValueError("Replay cohort differs from the registered study")
    tables = {}
    for cohort in sorted({r["cohort"] for r in results}):
        selected = [r for r in results if r["cohort"] == cohort]
        tables[cohort] = score(
            truth_binary([r["truth"] for r in selected], normal),
            [r["public_final"] for r in selected],
            ("pass", "fail"),
        )
    write_json(
        out,
        {
            "config": cfg.digest(),
            "scope": "all-person fit on development data and external controls; scores here are implementation checks",
            "cohorts": tables,
            "repetitions": results,
        },
    )
    print("Public replay matched", len(results), "outcomes")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--features", type=Path, required=True)
    p.add_argument("--fit", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--task", choices=("range", "trunk"), default="range")
    args = p.parse_args()
    run(args.features, args.fit, args.out, args.task)
