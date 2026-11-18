"""Replay consecutive annotated cycles, preserving one C engine and timeline per clip."""
from argparse import ArgumentParser
from bisect import bisect_left
from collections import Counter, defaultdict
from dataclasses import replace
from pathlib import Path
from statistics import median

from study_c_floor_motion import LEGACY, PANELS, PROFILE, floor, load_panel
from movesight.coaching._boundary import to_public
from movesight.coaching._core.runtime import FakeClock, SequentialIds
from movesight.coaching.engine import RuleBasedCoachingEngine
from movesight.contracts import models as dto


def idle_pair(frame, clip, previous, count, onset):
    i, t, w, h, _ = frame
    pose, motion = previous
    meta = replace(pose.meta, frame_id=i, t_ms=t, width=w, height=h, captured_mono_ns=t*1_000_000)
    points = floor.foreground(frame, clip)
    joints = [None]*33
    for j, (x, y, visibility, presence) in points.items():
        joints[j] = dto.Landmark(x, y, 0., visibility, presence)
    pose = replace(pose, meta=meta, landmarks=tuple(joints), tracking_status="tracked" if points else "no_person")
    motion = replace(motion, meta=meta, phase="ready", phase_started_ms=onset, active_rep_id=None, completed_reps=count)
    return pose, motion


def replay_set(key, clip, frames, reps, cfg, ack):
    if ack not in ("displayed", "no_ack"):
        raise ValueError("Unsupported simulated text acknowledgement")
    private_ctx = floor.SetContext(key, "set", 1, "pushup", "manual", "pushup_side_v1", floor.CHECKS, cfg.digest(), "offline")
    ctx = to_public(private_ctx)
    clock = FakeClock()
    engine = RuleBasedCoachingEngine(cfg, clock, SequentialIds(key))
    engine.reset(ctx)
    active_frames, events, identities, expected = {}, defaultdict(list), {}, {}
    for index, (source_index, label) in enumerate(reps, 1):
        _, pairs, close = floor.rep_inputs(frames, clip, label["first"], label["last"], private_ctx, cfg, index)
        expected[source_index] = [(c.check_id,c.verdict,c.reason_code,c.start_ms,c.end_ms)
                                  for c in floor.evaluate_checks(pairs, close, private_ctx, cfg.rules)]
        close = to_public(close)
        identities[close.rep_id] = source_index, close.start_ms, close.end_ms
        start = replace(close, event_type="rep.started", status="started", end_ms=None, end_frame_id=None,
                        completed_index=None, meta=replace(close.meta, event_id=close.rep_id+"-start",
                        source_t_ms=close.start_ms, emitted_mono_ns=close.start_ms*1_000_000))
        # Consecutive boundary events are consumed together, closing the old rep first.
        events[start.start_frame_id].append(start)
        events[close.end_frame_id].append(close)
        for pose, motion in pairs:
            if pose.meta.frame_id in active_frames:
                raise ValueError("Overlapping annotated cycles")
            active_frames[pose.meta.frame_id] = to_public(pose), to_public(motion)

    finals, requests = {}, []
    previous, count, idle_onset = None, 0, None
    for i in range(reps[0][1]["first"], reps[-1][1]["last"]+2):
        batch = tuple(events[i])
        count += sum(e.status == "completed" for e in batch)
        if i in active_frames:
            pose, motion = active_frames[i]
            idle_onset = None
        else:
            if idle_onset is None:
                idle_onset = frames[i][1]
            pose, motion = idle_pair(frames[i], clip, previous, count, idle_onset)
        if pose.tracking_status == "no_person":
            motion = replace(motion, can_count=False, reason_codes=("NO_PERSON",))
        elif motion.phase == "ready":
            motion = replace(motion, can_count=True, reason_codes=())
        previous = pose, motion
        clock.set_ns(pose.meta.captured_mono_ns)
        result = engine.process(pose, dto.MotionResult(motion, batch), ctx)
        stages = {}
        for quality in result.quality_events:
            stages[quality.meta.event_id] = quality.stage
            if quality.stage == "final":
                idx = identities[quality.rep_id][0]
                if idx in finals:
                    raise ValueError("Duplicate final")
                finals[idx] = [(c.check_id,c.verdict,c.reason_code,c.start_ms,c.end_ms) for c in quality.checks]
        for event in result.feedback_events:
            index, start_ms, end_ms = identities[event.rep_id]
            t = event.meta.emitted_mono_ns // 1_000_000
            if event.channels != ("text",) or event.meta.source_t_ms != pose.meta.t_ms:
                raise ValueError("Unexpected offline request channel or timestamp")
            requests.append(dict(rep=index, stage=stages[event.source_event_ids[0]], check=event.dedupe_key.split(":")[-1],
                                 template=event.template_id, frame=i, t_ms=t, after_start_ms=t-start_ms,
                                 relative_to_close_ms=t-end_ms))
            if ack == "displayed":
                meta = replace(event.meta, producer="application", event_id=event.feedback_id+"-simulated-display")
                engine.on_feedback_ack(dto.FeedbackAck(meta, event.feedback_id, "text", "displayed", None, clock.now_ns()))
    if finals != expected or engine.open_rep_ids:
        raise ValueError("Public finals differ from isolated scoring or a repetition is open")
    return requests


def compare_requests(isolated, continuous, frame_times, ack, settings):
    def key(r):
        return r["rep"], r["stage"], r["check"], r["t_ms"]
    given = {key(r) for r in continuous}
    isolated_keys = {key(r) for r in isolated}
    missed = []
    for r in isolated:
        if key(r) in given:
            continue
        t = r["t_ms"]
        previous = [a for a in continuous if a["check"] == r["check"] and a["t_ms"] < t]
        reason, interval = "other", None
        prior_rep = None
        if previous:
            prior = previous[-1]
            prior_rep = prior["rep"]
            interval = t-prior["t_ms"]
            if ack == "displayed" and interval < settings.text_cooldown_ms:
                reason = "text_cooldown"
            elif ack == "no_ack":
                expiry = bisect_left(frame_times, prior["t_ms"] + settings.ttl_ms)
                if expiry == len(frame_times) or t < frame_times[expiry]:
                    reason = "pending_text_request"
                elif t < frame_times[expiry]+settings.retry_backoff_ms:
                    reason = "timeout_backoff"
        missed.append(dict(r, reason=reason, previous_rep=prior_rep, since_previous_ms=interval))
    return missed, [r for r in continuous if key(r) not in isolated_keys]


def run(output):
    configs = {name:floor.load_config(path) for name, path in (("legacy", LEGACY), ("candidate", PROFILE))}
    candidate = configs["candidate"]
    configs["travel_only"] = replace(candidate, feedback=replace(candidate.feedback, text_once_per_rep=False))
    rows, excluded = [], []
    for panel in PANELS:
        labels, sources, poses = load_panel(panel)
        for key, clip in sorted(labels.items()):
            frames = poses[key]
            reps = list(enumerate(clip["reps"], 1))
            blind = [r["last"]+1 for _,r in reps if not floor.foreground(frames[r["last"]+1],clip)]
            if blind:
                excluded.append(dict(panel=panel, clip=key, reps=len(reps), untracked_closing_frames=blind))
                continue
            times = [f[1] for f in frames[reps[0][1]["first"]:reps[-1][1]["last"]+2]]
            for name, cfg in configs.items():
                for ack in ("displayed", "no_ack"):
                    full = replay_set(key, clip, frames, reps, cfg, ack)
                    alone = [r for item in reps for r in replay_set(key, clip, frames, [item], cfg, ack)]
                    lost, added = compare_requests(alone, full, times, ack, cfg.feedback)
                    rows.append(dict(panel=panel, clip=key, profile=name, person_group=sources[key]["person_group"],
                                     variant=clip["variant"], simulated_ack=ack, reps=len(reps), frames=len(times),
                                     isolated=alone, continuous=full, suppressed=lost, added=added))

    summary = {}
    for name in configs:
        summary[name] = {}
        for ack in ("displayed", "no_ack"):
            group = [r for r in rows if r["profile"] == name and r["simulated_ack"] == ack]
            requests = [e for r in group for e in r["continuous"]]
            lead_times = [-e["relative_to_close_ms"] for e in requests if e["stage"] == "provisional"]
            summary[name][ack] = dict(sets=len(group), two_rep_sets=sum(r["reps"]==2 for r in group),
                reps=sum(r["reps"] for r in group),
                counts={k:sum(len(r[k]) for r in group) for k in ("isolated","continuous","suppressed","added")},
                suppression_reasons=dict(Counter(e["reason"] for r in group for e in r["suppressed"])),
                by_stage=dict(Counter(e["stage"] for e in requests)),
                provisional_lead_ms=(dict(minimum=min(lead_times),median=median(lead_times),maximum=max(lead_times))
                                     if lead_times else None),
                within_rep_repeated_requests=sum(sum(n-1 for n in Counter((e["rep"],e["template"])
                    for e in r["continuous"]).values()) for r in group),
                same_check_reissued_on_next_rep=sum(len({e["check"] for e in r["continuous"] if e["rep"]==1}
                    & {e["check"] for e in r["continuous"] if e["rep"]==2}) for r in group))
    output.mkdir(parents=True, exist_ok=False)
    floor.write_jsonl(output/"sets.jsonl", rows)
    floor.write_json(output/"report.json", dict(profiles={n:c.digest() for n,c in configs.items()},
                                               excluded=excluded, scenarios=summary))
    print(summary)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--out", required=True, type=Path)
    run(p.parse_args().out)
