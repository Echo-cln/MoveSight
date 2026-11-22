"""Replay a real floor posture correction through C using only the Python standard library."""

import gzip
import json
from dataclasses import asdict, replace

import study_c_side_pushups as floor
from study_c_floor_tail_confirmation import locked_panel

from movesight.coaching._boundary import to_public
from movesight.coaching._core.runtime import FakeClock, SequentialIds
from movesight.coaching.engine import RuleBasedCoachingEngine
from movesight.contracts import models as dto


def make_context(clip_id, cfg):
    return floor.SetContext(
        clip_id,
        "set",
        1,
        "pushup",
        "manual",
        "pushup_side_v1",
        floor.CHECKS,
        cfg.digest(),
        "offline",
    )


def closing_input(frame, clip, last_pair):
    previous, state = last_pair
    i, t, width, height, _ = frame
    points = floor.foreground(frame, clip)
    if not points:
        return None
    meta = replace(
        previous.meta,
        frame_id=i,
        t_ms=t,
        width=width,
        height=height,
        captured_mono_ns=t * 1_000_000,
    )
    joints = [None] * 33
    for j, (x, y, visibility, presence) in points.items():
        joints[j] = floor.Landmark(x, y, 0.0, visibility, presence)
    pose = replace(
        previous, meta=meta, landmarks=tuple(joints), tracking_status="tracked"
    )
    motion = replace(
        state,
        meta=meta,
        phase="ready",
        phase_started_ms=t,
        active_rep_id=None,
        completed_reps=state.completed_reps + 1,
        can_count=True,
        reason_codes=(),
    )
    return to_public(pose), to_public(motion)


def public_closed(ctx, pairs, close, cfg, next_input=None):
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
    if next_input is None:
        boundary = dto.Boundary(
            ctx.context_rev, ctx.set_id, close.end_ms, close.end_frame_id, "stop"
        )
        result = engine.flush((close,), boundary, ctx)
    else:
        pose, motion = next_input
        if (pose.meta.t_ms, pose.meta.frame_id) != (close.end_ms, close.end_frame_id):
            raise ValueError("The closing source frame disagrees with the motion event")
        result = engine.process(pose, dto.MotionResult(motion, (close,)), ctx)
    (final,) = (q for q in result.quality_events if q.stage == "final")
    if final.stage != "final" or engine.open_rep_ids:
        raise ValueError("Missing closed-cycle result")
    return final, result.feedback_events


def public_final(ctx, pairs, close, cfg, check_id="pushup_range"):
    final, _ = public_closed(ctx, pairs, close, cfg)
    return next(c for c in final.checks if c.check_id == check_id)


def enriched_inputs(key, frames, clip, cfg, extra, depth):
    ctx = make_context(key, cfg)
    _, pairs, close = floor.rep_inputs(frames, clip, 0, len(frames) - 2, ctx, cfg, 1)
    for i, (pose, motion) in enumerate(pairs):
        frame = key, pose.meta.frame_id
        tz, zs = depth[frame]
        ta, more = extra[frame]
        if tz != ta or tz != pose.meta.t_ms:
            raise ValueError("Mismatched native observation time")
        if pose.tracking_status == "tracked":
            points = list(pose.landmarks)
            for j, z in zs.items():
                if points[j] is not None:
                    points[j] = replace(points[j], z=z / pose.meta.width)
            for j, (x, y, z, visibility, presence) in more.items():
                points[j] = floor.Landmark(
                    x, y, z / pose.meta.width, visibility, presence
                )
            pairs[i] = replace(pose, landmarks=tuple(points)), motion
    return ctx, pairs, close


SAMPLE_CLIP = "e221cf56"
SAMPLES = {"pike": (232, 256), "straight": (108, 131)}


def sample_inputs(cfg, reference="pike"):
    key, (first, last) = SAMPLE_CLIP, SAMPLES[reference]
    evidence = floor.ROOT / "docs/C/evidence/effectiveness"
    labels, sources, _ = locked_panel()
    poses = floor.load_poses(evidence / "floor_tail_poses.jsonl.gz", labels, sources)
    frames = poses[key][first : last + 2]

    def source_rows(path):
        data = {}
        with gzip.open(path, "rt", encoding="utf8") as stream:
            header = json.loads(next(stream))
            if header["model_sha256"] != floor.MODEL_SHA:
                raise ValueError("Native depth and pose model differ")
            for line in stream:
                who, i, t, aligned, values = json.loads(line)
                if who == key and first <= i <= last:
                    if values and not aligned:
                        raise ValueError("Unpaired depth capture")
                    data[who, i] = t, dict(zip(header["joints"], values))
        return data

    extra = source_rows(evidence / "ear_heel/mendeley.jsonl.gz")
    depths = source_rows(evidence / "floor_relative_depths.jsonl.gz")
    ctx, pairs, close = enriched_inputs(key, frames, labels[key], cfg, extra, depths)
    return ctx, pairs, close, closing_input(frames[-1], labels[key], pairs[-1])


if __name__ == "__main__":
    for reference, frames in SAMPLES.items():
        for profile in (
            "experimental_phase_floor_trunk",
            "experimental_chain_floor_trunk",
        ):
            cfg = floor.load_config(floor.ROOT / "configs" / (profile + ".json"))
            ctx, pairs, close, next_input = sample_inputs(cfg, reference)
            final, requests = public_closed(ctx, pairs, close, cfg, next_input)
            result = next(
                c for c in final.checks if c.check_id == "pushup_trunk_control"
            )
            print(
                json.dumps(
                    {
                        "config": profile,
                        "clip": ctx.session_id,
                        "frames": frames,
                        "visual_reference": reference,
                        "feedback_requests": [f.template_id for f in requests],
                        **asdict(result),
                    },
                    ensure_ascii=False,
                )
            )
