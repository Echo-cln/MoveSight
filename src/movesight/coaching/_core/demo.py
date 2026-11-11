"""Synthetic A/B adapters and an explicitly fake D delivery adapter.

Coordinates are algebraic angle fixtures, not anatomical motion recordings.
Replaying a trace is a regression harness, not D's historical video playback.
These functions never speak or open a capture device.
"""
import csv
import math
from dataclasses import asdict, replace
from pathlib import Path

from movesight.coaching._core.contracts.reference import (
    AnalysisContext, Boundary, EventMeta, FeedbackAck, FrameMeta, Landmark, MotionFrame,
    MotionResult, PoseFrame, RepEvent, SetContext,
)
from .config import CoachingConfig, PROFILES, config_from_dict
from .engine import RuleBasedCoachingEngine
from .errors import ContractError
from .io import decode, dumps, loads, write_json, write_jsonl
from .runtime import FakeClock, SequentialIds


SCENARIOS = {
    "squat_pass": ("squat_side_demo_v1", 100., 175., False, False),
    "squat_shallow": ("squat_side_demo_v1", 145., 175., False, False),
    "squat_occluded": ("squat_side_demo_v1", 145., 175., True, False),
    "squat_full_profile": ("squat_side_v1", 100., 175., False, False),
    "pushup_pass": ("pushup_side_v1", 90., 175., False, False),
    "pushup_short": ("pushup_side_v1", 140., 175., False, False),
    "pushup_alignment": ("pushup_side_v1", 90., 140., False, False),
    "pause": ("squat_side_demo_v1", 100., 175., False, True),
    "squat_torso_pass": ("squat_side_v1", 100., 0., False, False),
    "squat_torso_tilt": ("squat_side_v1", 100., 55., False, False),
    "squat_front_pass": ("squat_front_v1", 0., 0., False, False),
    "squat_front_knees": ("squat_front_v1", 40., 0., False, False),
    "squat_front_asymmetric": ("squat_front_v1", 50., 0., False, False),
}


def experimental_config() -> CoachingConfig:
    base = CoachingConfig()
    return replace(base, config_version="c-coaching-0.2.0-experimental-demo",
                   rules=replace(base.rules, experimental_rules_enabled=True),
                   feedback=replace(base.feedback, voice_enabled=True))


def synthetic_landmarks(exercise: str, range_angle: float, trunk_angle: float,
                        *, occluded: bool = False) -> tuple:
    """Generate only the joints a sample needs in a 640x360 image."""
    points = [None] * 33
    def put(index, x, y):
        points[index] = Landmark(x / 640., y / 360., 0., .95, .95)
    def limb(a, b, c, center, radius, angle):
        x, y = center
        put(a, x-radius, y)
        put(b, x, y)
        theta = math.pi - math.radians(angle)
        put(c, x+radius*math.cos(theta), y+radius*math.sin(theta))
    if exercise == "squat":
        limb(23, 25, 27, (320., 170.), 80., range_angle)
        # B's mock is allowed to use the other side while C's selected side is occluded.
        limb(24, 26, 28, (340., 165.), 75., range_angle)
        if occluded:
            points[25] = None
    else:
        limb(11, 13, 15, (260., 160.), 80., range_angle)
        put(23, 360., 160.)
        theta = math.pi - math.radians(trunk_angle)
        put(27, 360.+120.*math.cos(theta), 160.+120.*math.sin(theta))
    return tuple(points)


def build_stream(config: CoachingConfig, scenario: str = "all", *, simulate_live=False) -> list[dict]:
    names = list(SCENARIOS) if scenario == "all" else [scenario]
    if any(name not in SCENARIOS for name in names):
        raise ValueError(f"scenario must be all or one of {', '.join(SCENARIOS)}")
    rows = [{"kind": "header", "schema_version": "1.0.1", "synthetic": True,
             "id_prefix": "c-demo", "coaching_config": config.to_dict(),
             "session_config_hash": config.digest(),
             "description": "Synthetic geometry and mock B events; no actual camera or TTS"}]
    fid = 0
    for ordinal, name in enumerate(names):
        profile, angle, trunk, occluded, paused = SCENARIOS[name]
        exercise, checks = PROFILES[profile]
        ctx = SetContext("demo-session", f"demo-set-{ordinal+1}", ordinal+1,
                         exercise, "manual", profile, checks, config.digest(),
                         "live" if simulate_live else "offline")
        offset = ordinal * 3000
        rep_id, first_fid = f"demo-rep-{ordinal+1}", fid
        def meta(label, t):
            return EventMeta("1.0.1", f"b-{name}-{label}", ctx.session_id, ctx.set_id,
                             ctx.context_rev, t, 1_000_000_000+t*1_000_000, "motion")
        started = RepEvent(meta("start", offset), "rep.started", rep_id, exercise, 1,
                           "started", offset, None, fid, None, None, None)
        rows.append({"kind": "context", "now_ns": 1_000_000_000+offset*1_000_000,
                     "scenario": name, "context": asdict(ctx)})
        phases = ["lowering"]*3 + ["turning"]*3 + ["rising"]*3 + ["ready"]
        if paused:
            phases = phases[:3]
        for i, phase in enumerate(phases):
            t = offset + i*100
            finished = not paused and i == len(phases)-1
            event_tuple = (started,) if i == 0 else ()
            if finished:
                event_tuple = (RepEvent(meta("close", t), "rep.closed", rep_id, exercise, 1,
                                        "completed", offset, t, first_fid, fid, 1, None),)
            frame = FrameMeta("1.0.1", ctx.session_id, fid, t, 640, 360,
                              1_000_000_000+t*1_000_000)
            this_angle = angle if phase == "turning" else 160.
            points=synthetic_landmarks(exercise, this_angle, trunk, occluded=occluded)
            view="left_side"
            if name.startswith("squat_torso_"):
                points=list(points); hip=points[23]
                lean=math.radians(trunk if phase=="turning" else 0)
                points[11]=Landmark(hip.x+90*math.sin(lean)/640,hip.y-90*math.cos(lean)/360,0,.95,.95)
                points=tuple(points)
            elif name.startswith("squat_front_"):
                points=[None]*33; view="front"
                offset_knee=angle if phase=="turning" else 0
                right_offset=0 if name=="squat_front_asymmetric" else -offset_knee
                for joint,x,y in ((23,260,140),(24,380,140),(25,260+offset_knee,220),
                                  (26,380+right_offset,220),(27,240,320),(28,400,320)):
                    points[joint]=Landmark(x/640,y/360,0,.95,.95)
                points=tuple(points)
            pose = PoseFrame(frame, points,
                             "low_quality" if occluded else "tracked", view, "manual",
                             None, ("LOW_VISIBILITY",) if occluded else (), AnalysisContext(ctx))
            phase_start = offset + ({"lowering": 0, "turning": 300, "rising": 600, "ready": 900}[phase])
            motion = MotionResult(MotionFrame(frame, ctx.set_id, exercise, phase, phase_start,
                                               None if finished else rep_id, 1 if finished else 0,
                                               True, (), None, None, AnalysisContext(ctx)), event_tuple)
            rows.append({"kind": "frame", "now_ns": frame.captured_mono_ns,
                         "pose": asdict(pose), "motion": asdict(motion)})
            fid += 1
        if paused:
            t = offset + 300
            end = RepEvent(meta("aborted", t), "rep.closed", rep_id, exercise, 1,
                           "aborted", offset, t, first_fid, fid-1, None, "PAUSED")
            boundary = Boundary(ctx.context_rev, ctx.set_id, t, fid-1, "pause")
            rows.append({"kind": "boundary", "now_ns": 1_000_000_000+t*1_000_000,
                         "boundary": asdict(boundary), "rep_events": [asdict(end)]})
    # One ordinary shutdown boundary for the last non-paused scenario.
    if names and names[-1] != "pause":
        t = (len(names)-1)*3000+1000
        rows.append({"kind": "boundary", "now_ns": 1_000_000_000+t*1_000_000,
                     "boundary": asdict(Boundary(ctx.context_rev, ctx.set_id, t, fid-1, "stop")),
                     "rep_events": []})
    # asdict retains Python tuples; a recorded protocol stream contains JSON
    # arrays. Exercise the same decoding path for generated and loaded data.
    return loads(dumps(rows))


def _fake_ack(request, channel, status, clock, ids):
    clock.advance_ms(10)
    now = clock.now_ns()
    return FeedbackAck(EventMeta("1.0.1", ids.new("delivery"), request.meta.session_id,
                                  request.meta.set_id, request.meta.context_rev,
                                  request.meta.source_t_ms, now, "application"),
                       request.feedback_id, channel, status, None, now)


def execute_stream(rows: list[dict], *, fake_delivery: bool = False) -> dict:
    if not rows or rows[0].get("kind") != "header" or rows[0].get("schema_version") != "1.0.1":
        raise ContractError("STREAM_HEADER_REQUIRED")
    header = rows[0]
    if type(header.get("synthetic")) is not bool:
        raise ContractError("SOURCE_DECLARATION_REQUIRED")
    config = config_from_dict(header["coaching_config"])
    clock, ids = FakeClock(), SequentialIds(header.get("id_prefix", "replay"))
    delivery_ids = SequentialIds("fake-d")
    # D can record a hash of the FULL team snapshot alongside the C subset.
    # Do not compare hashes whose serialization scopes are different.
    expected_hash = header.get("session_config_hash", config.digest())
    if not isinstance(expected_hash, str) or not expected_hash:
        raise ContractError("SESSION_CONFIG_HASH_REQUIRED")
    engine = RuleBasedCoachingEngine(config, clock, ids, expected_config_hash=expected_hash)
    ctx = None
    qualities, feedbacks, deliveries, consumed, reps = [], [], [], [header], []
    for line, original in enumerate(rows[1:], 2):
        row = dict(original)
        now = row.get("now_ns")
        if type(now) is not int or now < 0:
            raise ContractError("STREAM_CLOCK_REQUIRED", str(line))
        # The generated fixture starts its next frame after any fake delivery work.
        if fake_delivery:
            row["now_ns"] = max(clock.now_ns(), now)
        clock.set_ns(row["now_ns"])
        kind = row.get("kind")
        result = None
        if kind == "context":
            ctx = decode(SetContext, row["context"])
            engine.reset(ctx)
        elif ctx is None:
            raise ContractError("CONTEXT_REQUIRED", str(line))
        elif kind == "frame":
            pose = decode(PoseFrame, row["pose"])
            motion = decode(MotionResult, row["motion"])
            result = engine.process(pose, motion, ctx)
            reps.extend(motion.rep_events)
        elif kind == "boundary":
            boundary = decode(Boundary, row["boundary"])
            events = tuple(decode(RepEvent, e) for e in row["rep_events"])
            result = engine.flush(events, boundary, ctx)
            reps.extend(events)
        elif kind == "ack":
            ack = decode(FeedbackAck, row["ack"])
            engine.on_feedback_ack(ack)
            deliveries.append(ack)
        else:
            raise ContractError("UNKNOWN_STREAM_ROW", f"line {line}: {kind}")
        consumed.append(row)
        if result is not None:
            qualities.extend(result.quality_events)
            feedbacks.extend(result.feedback_events)
            if fake_delivery:
                for request in result.feedback_events:
                    for channel in request.channels:
                        statuses = ("displayed",) if channel == "text" else ("started", "completed")
                        for status in statuses:
                            ack = _fake_ack(request, channel, status, clock, delivery_ids)
                            engine.on_feedback_ack(ack)
                            deliveries.append(ack)
                            consumed.append({"kind": "ack", "now_ns": clock.now_ns(), "ack": asdict(ack)})
    if engine.open_rep_ids:
        raise ContractError("STREAM_HAS_OPEN_REPS", str(engine.open_rep_ids))
    # Deduplication also makes aggregation robust to an exact final-frame retry.
    unique_reps = {r.meta.event_id: r for r in reps}
    unique_quality = {q.meta.event_id: q for q in qualities}
    unique_feedback = {f.meta.event_id: f for f in feedbacks}
    unique_delivery = {a.meta.event_id: a for a in deliveries}
    return {"header": header, "config": config, "input_stream": consumed,
            "reps": list(unique_reps.values()), "qualities": list(unique_quality.values()),
            "feedbacks": list(unique_feedback.values()), "deliveries": list(unique_delivery.values())}


def export_result(result: dict, output_dir: str | Path, *, origin: str) -> dict:
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    known = ("input_stream.jsonl", "quality_events.jsonl", "feedback_events.jsonl",
             "feedback_delivery.jsonl", "rep_events.jsonl", "predictions.csv", "summary.json",
             "config_snapshot.json", "manifest.json")
    if any((out / name).exists() for name in known):
        raise ValueError("Output already contains a run; choose a fresh --out directory")
    write_jsonl(out / "input_stream.jsonl", result["input_stream"])
    for file, key in (("quality_events.jsonl", "qualities"), ("feedback_events.jsonl", "feedbacks"),
                      ("feedback_delivery.jsonl", "deliveries"), ("rep_events.jsonl", "reps")):
        write_jsonl(out / file, result[key])
    write_json(out / "config_snapshot.json", result["config"].to_dict())
    final = [q for q in result["qualities"] if q.stage == "final"]
    closed = [r for r in result["reps"] if r.event_type == "rep.closed"]
    counts = {"completed_count": sum(r.status == "completed" for r in closed),
              "incomplete_count": sum(r.status == "incomplete" for r in closed),
              "aborted_count": sum(r.status == "aborted" for r in closed),
              "pass_count": sum(q.overall == "pass" for q in final),
              "fail_count": sum(q.overall == "fail" for q in final),
              "unknown_count": sum(q.overall == "unknown" for q in final),
              "not_scored_count": sum(q.overall == "not_scored" for q in final)}
    counts["pending_quality_count"] = counts["completed_count"] - sum(counts[k] for k in
                                     ("pass_count", "fail_count", "unknown_count"))
    summary = {"schema_version": "1.0.1", "synthetic": result["header"]["synthetic"],
               "origin": origin, "actual_audio_played": False,
               "experimental_rules_enabled": result["config"].rules.experimental_rules_enabled,
               "counts": counts, "quality_event_count": len(result["qualities"]),
               "feedback_request_count": len(result["feedbacks"]),
               "delivery_receipts_are_simulated": bool(result["header"]["synthetic"]),
               "rep_results": [{"rep_id": q.rep_id, "set_id": q.meta.set_id,
                                "profile": q.assessment_profile_id, "overall": q.overall,
                                "checks": [{"check_id": c.check_id, "verdict": c.verdict,
                                            "reason_code": c.reason_code} for c in q.checks]}
                               for q in final]}
    write_json(out / "summary.json", summary)
    write_json(out / "manifest.json", {
        "schema_version": "1.0.1", "source_synthetic": result["header"]["synthetic"],
        "config_hash": result["header"].get("session_config_hash", result["config"].digest()),
        "coaching_config_hash": result["config"].digest(), "coaching_version": "0.1.0",
        "source_origin": origin, "notes": "Harness output. Reanalysis must get new IDs before DB import.",
    })
    columns = ["session_id", "set_id", "rep_id", "check_id", "verdict", "start_ms", "end_ms",
               "reason_code", "stage", "profile_id", "config_hash", "synthetic", "cycle_status"]
    status_by_rep = {r.rep_id: r.status for r in closed}
    with (out / "predictions.csv").open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        for quality in final:
            # Official complete-repetition quality metrics exclude aborted/incomplete attempts.
            if quality.overall == "not_scored":
                continue
            for check in quality.checks:
                writer.writerow({"session_id": quality.meta.session_id, "set_id": quality.meta.set_id,
                                 "rep_id": quality.rep_id, "check_id": check.check_id,
                                 "verdict": check.verdict, "start_ms": check.start_ms, "end_ms": check.end_ms,
                                 "reason_code": check.reason_code, "stage": "final",
                                 "profile_id": quality.assessment_profile_id,
                                 "config_hash": result["header"].get("session_config_hash", result["config"].digest()),
                                 "synthetic": result["header"]["synthetic"],
                                 "cycle_status": status_by_rep[quality.rep_id]})
    return summary


def run_demo(config: CoachingConfig, scenario: str, output_dir: str | Path,
             *, simulate_live=False) -> dict:
    result = execute_stream(build_stream(config, scenario, simulate_live=simulate_live), fake_delivery=True)
    return export_result(result, output_dir, origin="synthetic_demo")


def replay_stream(input_path: str | Path, output_dir: str | Path) -> dict:
    input_path = Path(input_path)
    # A replay must not overwrite its only source trace.
    if input_path.resolve() == (Path(output_dir) / "input_stream.jsonl").resolve():
        raise ValueError("Replay output must be a different directory from the source trace")
    with input_path.open(encoding="utf-8-sig") as stream:
        rows = [loads(line) for line in stream if line.strip()]
    result = execute_stream(rows)
    return export_result(result, output_dir, origin="offline_protocol_replay")
