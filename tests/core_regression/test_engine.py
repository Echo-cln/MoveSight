"""Lifecycle tests driven by synthetic A/B messages, never real video labels."""
from dataclasses import replace
from math import cos, pi, sin
import unittest

from movesight.coaching._core.contracts.reference import (
    AnalysisContext,
    Boundary, EventMeta, FrameMeta, Landmark, MotionFrame, MotionResult,
    PoseFrame, RepEvent, SetContext,
)
from movesight.coaching._core.config import CoachingConfig, PROFILES
from movesight.coaching._core.engine import RuleBasedCoachingEngine
from movesight.coaching._core.errors import ContractError
from movesight.coaching._core.runtime import FakeClock, SequentialIds


class Harness:
    def __init__(self, *, experimental=True, profile="squat_side_demo_v1", config=None):
        self.config = config or CoachingConfig()
        self.config = replace(self.config, rules=replace(
            self.config.rules, experimental_rules_enabled=experimental))
        self.clock = FakeClock()
        self.engine = RuleBasedCoachingEngine(self.config, self.clock, SequentialIds("test"))
        exercise, checks = PROFILES[profile]
        self.context = SetContext("session", "set", 1, exercise, "manual", profile,
                                  checks, self.config.digest(), "offline")
        self.engine.reset(self.context)

    def start(self, rid="r1", *, at=0, frame=0, attempt=1, source_at=None):
        source_at = at if source_at is None else source_at
        return RepEvent(EventMeta("1.0.1", "start-"+rid, "session", "set",
                                  self.context.context_rev, source_at,
                                  source_at*1_000_000, "motion"),
                        "rep.started", rid, self.context.exercise_id, attempt,
                        "started", at, None, frame, None, None, None)

    def close(self, start, *, at=400, frame=4, status="completed", count=1):
        return replace(start, meta=replace(start.meta, event_id="close-"+start.rep_id,
                                           source_t_ms=at, emitted_mono_ns=at*1_000_000),
                       event_type="rep.closed", status=status, end_ms=at,
                       end_frame_id=frame, completed_index=count if status == "completed" else None,
                       reason_code=None if status == "completed" else "PAUSED")

    def frame(self, fid, t_ms, *, active=None, count=0, phase="turning", angle=100,
              events=(), context=None):
        ctx = context or self.context
        meta = FrameMeta("1.0.1", ctx.session_id, fid, t_ms,
                         640, 360, t_ms*1_000_000)
        points = [None]*33
        center, radius = (320, 180), 70
        coords = ((250, 180), center,
                  (320+radius*cos(pi-angle*pi/180), 180+radius*sin(pi-angle*pi/180)))
        for index, (x, y) in zip((23, 25, 27), coords):
            points[index] = Landmark(x/640, y/360, 0., .95, .95)
        pose = PoseFrame(meta, tuple(points), "tracked", "left_side", "manual", None, (), AnalysisContext(ctx))
        state = MotionFrame(meta, ctx.set_id, ctx.exercise_id, phase, 0, active,
                            count, True, (), None, None, AnalysisContext(ctx))
        return pose, MotionResult(state, tuple(events))

    def send(self, pair, context=None):
        self.clock.set_ns(max(self.clock.now_ns(), pair[0].meta.t_ms*1_000_000 + 1_000_000))
        return self.engine.process(*pair, context or self.context)

    def complete(self, *, rid="r1", at=0, frame=0, attempt=1, before=0, angle=100):
        start = self.start(rid, at=at, frame=frame, attempt=attempt)
        self.send(self.frame(frame, at, active=rid, count=before, phase="lowering",
                             angle=angle, events=(start,)))
        for i in range(1, 4):
            self.send(self.frame(frame+i, at+i*100, active=rid, count=before, angle=angle))
        close = self.close(start, at=at+400, frame=frame+4, count=before+1)
        pair = self.frame(frame+4, at+400, count=before+1, phase="ready", events=(close,))
        return self.send(pair), start, close, pair


class EngineTests(unittest.TestCase):
    def assertCode(self, code, action):
        with self.assertRaises(ContractError) as caught:
            action()
        self.assertEqual(caught.exception.code, code)

    def test_same_frame_and_context_mismatches_do_not_initialize_a_rep(self):
        h = Harness()
        start = h.start()
        pose, motion = h.frame(0, 0, active="r1", events=(start,))
        wrong = replace(motion, state=replace(motion.state, meta=replace(pose.meta, frame_id=9)))
        self.assertCode("FRAME_MISMATCH", lambda: h.send((pose, wrong)))
        wrong_context = replace(h.context, context_rev=2)
        self.assertCode("CONTEXT_MISMATCH", lambda: h.send((pose, motion), wrong_context))
        self.assertEqual(h.engine.open_rep_ids, ())
        h.send((pose, motion))
        self.assertEqual(h.engine.open_rep_ids, ("r1",))

    def test_future_capture_is_rejected_before_start_is_consumed(self):
        h=Harness()
        pose,motion=h.frame(0,0,active="r1",events=(h.start(),))
        future=replace(pose.meta,captured_mono_ns=10_000_000_000)
        self.assertCode("FUTURE_CAPTURE",lambda:h.send((replace(pose,meta=future),
            replace(motion,state=replace(motion.state,meta=future)))))
        self.assertEqual(h.engine.open_rep_ids,())
        h.send((pose,motion))
        self.assertEqual(h.engine.open_rep_ids,("r1",))

    def test_future_motion_emission_is_rejected_before_start_is_consumed(self):
        h=Harness()
        start=h.start()
        future=replace(start,meta=replace(start.meta,emitted_mono_ns=10_000_000_000))
        self.assertCode("FUTURE_EVENT",lambda:h.send(h.frame(0,0,active="r1",events=(future,))))
        self.assertEqual(h.engine.open_rep_ids,())
        h.send(h.frame(0,0,active="r1",events=(start,)))
        self.assertEqual(h.engine.open_rep_ids,("r1",))

    def test_close_requires_start(self):
        h = Harness()
        close = h.close(h.start())
        self.assertCode("ORPHAN_REP_CLOSE", lambda: h.send(
            h.frame(4, 400, count=1, phase="ready", events=(close,))))
        self.assertEqual(h.engine.open_rep_ids, ())

    def test_completed_rep_has_one_final_and_replay_is_idempotent(self):
        h = Harness()
        result, _, close, pair = h.complete()
        finals = [q for q in result.quality_events if q.stage == "final"]
        self.assertEqual(len(finals), 1)
        self.assertEqual(finals[0].overall, "pass")
        self.assertEqual(h.send(pair), result)
        repeated_later = h.send(h.frame(5, 500, count=1, phase="ready", events=(close,)))
        self.assertEqual(repeated_later.quality_events, ())
        self.assertEqual(h.engine.open_rep_ids, ())

    def test_unknown_required_check_prevents_unqualified_overall_pass(self):
        h = Harness(profile="squat_side_v1")
        result, *_ = h.complete()
        q = result.quality_events[-1]
        self.assertEqual(q.overall, "unknown")
        self.assertEqual([(c.check_id, c.verdict) for c in q.checks],
                         [("squat_depth", "pass"), ("squat_torso_control", "unknown")])

    def test_shallow_completed_cycle_can_fail_without_changing_b_count(self):
        h = Harness(profile="squat_side_v1")
        result, _, close, pair = h.complete(angle=145)
        self.assertEqual(result.quality_events[-1].overall, "fail")
        self.assertEqual(close.status, "completed")
        self.assertEqual(pair[1].state.completed_reps, 1)
        self.assertEqual(result.quality_events[-1].checks[1].verdict, "unknown")

    def test_late_close_does_not_claim_the_delivery_frame_is_the_source(self):
        h=Harness()
        start=h.start()
        h.send(h.frame(0,0,active="r1",angle=145,events=(start,)))
        for i in range(1,4): h.send(h.frame(i,i*100,active="r1",angle=145))
        close=h.close(start,at=400,frame=4)
        result=h.send(h.frame(5,500,count=1,phase="ready",events=(close,)))
        self.assertEqual(len(result.feedback_events),1)
        feedback=result.feedback_events[0]
        self.assertEqual(feedback.meta.source_t_ms,400)
        self.assertIsNone(feedback.source_frame_id)
        self.assertEqual(feedback.source_event_ids,(result.quality_events[0].meta.event_id,))

    def test_default_safe_rules_return_unknown_and_no_error_instruction(self):
        h = Harness(experimental=False)
        result, *_ = h.complete(angle=145)
        self.assertEqual(result.quality_events[-1].overall, "unknown")
        self.assertEqual(result.quality_events[-1].checks[0].reason_code, "RULE_NOT_VALIDATED")
        self.assertEqual(result.feedback_events, ())

    def test_conflicting_batch_is_rejected_before_any_state_commit(self):
        h = Harness()
        start = h.start()
        conflict = replace(start, rep_id="another-rep")
        self.assertCode("EVENT_ID_CONFLICT", lambda: h.send(
            h.frame(0, 0, active="r1", events=(start, conflict))))
        self.assertEqual(h.engine.open_rep_ids, ())
        h.send(h.frame(0, 0, active="r1", events=(start,)))
        self.assertEqual(h.engine.open_rep_ids, ("r1",))

    def test_conflicting_duplicate_frame_keeps_last_good_frame(self):
        h = Harness()
        good = h.frame(0, 0, active="r1", events=(h.start(),))
        first = h.send(good)
        bad = h.frame(0, 0, active="r1", angle=145, events=(h.start(),))
        self.assertCode("FRAME_PAYLOAD_CONFLICT", lambda: h.send(bad))
        self.assertEqual(h.send(good), first)

    def test_flush_does_not_invent_bs_missing_close(self):
        h = Harness()
        start = h.start()
        h.send(h.frame(0, 0, active="r1", events=(start,)))
        boundary = Boundary(1, "set", 100, 0, "pause")
        self.assertCode("MISSING_REP_CLOSE", lambda: h.engine.flush((), boundary, h.context))
        self.assertEqual(h.engine.open_rep_ids, ("r1",))
        closed = h.close(start, at=100, frame=0, status="aborted")
        h.clock.set_ns(closed.meta.emitted_mono_ns)
        result = h.engine.flush((closed,), boundary, h.context)
        self.assertEqual(result.quality_events[0].overall, "not_scored")
        self.assertEqual(h.engine.open_rep_ids, ())
        self.assertEqual(h.engine.flush((closed,), boundary, h.context), result)

    def test_reset_will_not_silently_erase_open_evidence(self):
        h = Harness()
        h.send(h.frame(0, 0, active="r1", events=(h.start(),)))
        h.engine.reset(h.context)
        self.assertEqual(h.engine.open_rep_ids, ("r1",))
        self.assertCode("UNFLUSHED_REPS", lambda: h.engine.reset(replace(h.context, context_rev=2)))

    def test_stop_finalizes_evidence_but_never_queues_old_instruction(self):
        h = Harness()
        start = h.start()
        h.send(h.frame(0, 0, active="r1", phase="lowering", angle=145, events=(start,)))
        for i in range(1, 4):
            h.send(h.frame(i, i*100, active="r1", angle=145))
        close = h.close(start, at=400, frame=3)
        h.clock.set_ns(close.meta.emitted_mono_ns)
        result = h.engine.flush((close,), Boundary(1, "set", 400, 3, "stop"), h.context)
        self.assertEqual(result.quality_events[0].overall, "fail")
        self.assertEqual(result.feedback_events, ())
        self.assertCode("CONTEXT_STOPPED", lambda: h.send(h.frame(4, 500, count=1)))

    def test_future_flush_close_does_not_stop_the_context_or_consume_evidence(self):
        h=Harness()
        start=h.start()
        h.send(h.frame(0,0,active="r1",events=(start,)))
        close=h.close(start,at=100,frame=0,status="aborted")
        boundary=Boundary(1,"set",100,0,"pause")
        self.assertCode("FUTURE_EVENT",lambda:h.engine.flush((close,),boundary,h.context))
        self.assertEqual(h.engine.open_rep_ids,("r1",))
        h.clock.set_ns(close.meta.emitted_mono_ns)
        result=h.engine.flush((close,),boundary,h.context)
        self.assertEqual(result.quality_events[0].overall,"not_scored")
        self.assertEqual(h.engine.open_rep_ids,())

    def test_same_set_resume_preserves_b_attempt_and_completed_sequences(self):
        h = Harness()
        h.complete()
        h.engine.flush((), Boundary(1, "set", 500, 4, "pause"), h.context)
        h.context = replace(h.context, context_rev=2)
        h.engine.reset(h.context)
        bad_start = h.start("r2", at=600, frame=5, attempt=1)
        self.assertCode("ATTEMPT_INDEX_MISMATCH", lambda: h.send(
            h.frame(5, 600, active="r2", count=1, events=(bad_start,))))
        result, _, close, _ = h.complete(rid="r2", at=600, frame=5, attempt=2, before=1)
        self.assertEqual(close.completed_index, 2)
        self.assertEqual(result.quality_events[-1].overall, "pass")

    def test_control_boundary_remains_input_watermark_after_resume(self):
        h = Harness()
        h.complete()
        h.engine.flush((), Boundary(1, "set", 800, 8, "pause"), h.context)
        h.context = replace(h.context, context_rev=2)
        h.engine.reset(h.context)
        self.assertCode("FRAME_BEFORE_CONTROL_BOUNDARY", lambda: h.send(
            h.frame(6, 600, count=1, phase="ready")))
        h.send(h.frame(9, 900, count=1, phase="ready"))

    def test_long_observation_gap_produces_unknown_not_a_pass(self):
        h = Harness()
        start = h.start()
        h.send(h.frame(0, 0, active="r1", phase="lowering", events=(start,)))
        for fid, t_ms in ((1, 100), (2, 1000), (3, 1100)):
            h.send(h.frame(fid, t_ms, active="r1"))
        close = h.close(start, at=1200, frame=4)
        result = h.send(h.frame(4, 1200, count=1, phase="ready", events=(close,)))
        self.assertEqual(result.quality_events[-1].overall, "unknown")
        self.assertEqual(result.quality_events[-1].checks[0].reason_code, "TRACKING_GAP")

    def test_stop_without_any_frame_is_valid(self):
        h = Harness()
        result = h.engine.flush((), Boundary(1, "set", 0, None, "stop"), h.context)
        self.assertEqual(result.quality_events, ())
        self.assertEqual(result.feedback_events, ())

    def test_bounded_buffer_overflow_is_explicit_unknown(self):
        config = CoachingConfig()
        config = replace(config, engine=replace(config.engine, max_samples_per_rep=2))
        h = Harness(config=config)
        result, *_ = h.complete()
        self.assertEqual(result.quality_events[-1].overall, "unknown")
        self.assertEqual(result.quality_events[-1].checks[0].reason_code, "EVIDENCE_BUFFER_LIMIT")

    def test_first_observation_already_over_duration_budget_does_not_crash(self):
        config = CoachingConfig()
        config = replace(config, engine=replace(config.engine, max_rep_duration_ms=50))
        h = Harness(config=config)
        start = h.start(source_at=100)
        h.send(h.frame(0, 100, active="r1", events=(start,)))
        close = h.close(start, at=200, frame=1)
        result = h.send(h.frame(1, 200, count=1, phase="ready", events=(close,)))
        self.assertEqual(result.quality_events[-1].checks[0].reason_code, "EVIDENCE_BUFFER_LIMIT")

    def test_completed_index_requires_integer_not_bool_or_float(self):
        for invalid_index in (True, 1.0):
            with self.subTest(invalid_index=invalid_index):
                h = Harness()
                start = h.start()
                h.send(h.frame(0, 0, active="r1", events=(start,)))
                close = h.close(start, at=100, frame=1, count=invalid_index)
                self.assertCode("INVALID_NUMBER", lambda: h.send(
                    h.frame(1, 100, count=1, phase="ready", events=(close,))))
                self.assertEqual(h.engine.open_rep_ids, ("r1",))

    def test_new_event_id_cannot_refinalize_an_already_closed_rep(self):
        h = Harness()
        _, _, closed, _ = h.complete()
        second = replace(closed, meta=replace(closed.meta, event_id="new-close-id"))
        self.assertCode("REP_ALREADY_CLOSED", lambda: h.send(
            h.frame(5, 500, count=1, phase="ready", events=(second,))))
        accepted = h.send(h.frame(5, 500, count=1, phase="ready"))
        self.assertEqual(accepted.quality_events, ())


if __name__ == "__main__":
    unittest.main()
