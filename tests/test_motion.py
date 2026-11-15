"""B's synthetic behavior tests: these are not accuracy measurements."""
from __future__ import annotations

import io
import json
import math
import random
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import asdict, replace
from pathlib import Path

from movesight.contracts import AnalysisContext, Boundary, ContractError, EventLedger, Landmark
from movesight.contracts.validation import validate_pair
from movesight.motion import BaselineMotionEngine, CycleRule, MotionConfig, joint_angle_2d
from movesight.motion.__main__ import main
from movesight.motion.synthetic import demo_context, demo_poses, synthetic_pose


class MotionTests(unittest.TestCase):
    def setUp(self):
        self.context = demo_context()
        self.engine = BaselineMotionEngine()
        self.engine.reset(self.context)
        self.ledger = EventLedger()
        self.results = []

    def feed(self, pose, context=None):
        context = context or self.context
        result = self.engine.process(pose, context)
        validate_pair(pose, result, AnalysisContext(context.context_rev, context))
        for event in result.rep_events:
            self.assertTrue(self.ledger.accept(event))
        self.results.append(result)
        return result

    def sequence(self, context=None, scenario="complete", offset=0, frame_offset=0):
        context = context or self.context
        for pose in demo_poses(context, scenario):
            self.feed(replace(pose, meta=replace(pose.meta, t_ms=pose.meta.t_ms + offset,
                                               frame_id=pose.meta.frame_id + frame_offset)), context)

    def closures(self):
        return [e for r in self.results for e in r.rep_events if e.event_type == "rep.closed"]

    def active(self):
        for pose in list(demo_poses(self.context))[:8]:
            self.feed(pose)
        self.assertIsNotNone(self.results[-1].state.active_rep_id)

    def boundary(self, reason="pause", t=None, frame=None):
        last = self.results[-1].state.meta
        return Boundary(self.context.context_rev, self.context.set_id,
                        last.t_ms if t is None else t,
                        last.frame_id if frame is None else frame, reason)

    def test_two_actions_complete_and_all_phases(self):
        for exercise in ("squat", "pushup"):
            with self.subTest(exercise=exercise):
                self.setUp()
                self.context = demo_context(exercise)
                self.engine.reset(replace(self.context, session_id=f"new-{exercise}"))
                self.context = replace(self.context, session_id=f"new-{exercise}")
                self.sequence()
                self.assertEqual(self.engine.completed_reps, 1)
                self.assertEqual({r.state.phase for r in self.results},
                                 {"unknown", "ready", "lowering", "turning", "rising"})
                events = [e for r in self.results for e in r.rep_events]
                self.assertEqual([e.event_type for e in events], ["rep.started", "rep.closed"])
                self.assertEqual(events[0].rep_id, events[1].rep_id)
                self.assertEqual((events[1].start_ms, events[1].end_ms), (500, 1300))
                self.assertEqual(events[1].completed_index, 1)
                self.assertTrue(all(r.state.candidate_confidence is None for r in self.results))

    def test_shallow_cycles_count_without_quality_claims(self):
        for exercise in ("squat", "pushup"):
            with self.subTest(exercise=exercise):
                self.setUp()
                self.context = demo_context(exercise)
                self.engine = BaselineMotionEngine()
                self.engine.reset(self.context)
                self.sequence(scenario="shallow")
                self.assertEqual(self.closures()[0].status, "completed")
                self.assertEqual(self.engine.completed_reps, 1)

    def test_short_motion_is_incomplete_not_completed(self):
        for i, angle in enumerate([170] * 4 + [145, 140, 90, 110, 170]):
            self.feed(synthetic_pose(angle, i * 100, i, self.context))
        self.assertEqual(self.engine.completed_reps, 0)
        self.assertEqual(self.closures()[0].reason_code, "TOO_SHORT")
        self.assertEqual(self.closures()[0].status, "incomplete")

    def test_ready_pose_required_before_mid_rep_input(self):
        for i, angle in enumerate([90, 90, 110, 130, 170, 170]):
            self.feed(synthetic_pose(angle, i * 100, i, self.context))
        self.assertEqual(self.engine.attempt_count, 0)
        self.assertEqual(self.engine.completed_reps, 0)

    def test_noise_at_start_threshold_never_starts(self):
        for i, angle in enumerate([170] * 4 + [149, 151] * 10):
            self.feed(synthetic_pose(angle, i * 40, i, self.context))
        self.assertEqual(self.engine.attempt_count, 0)

    def test_pause_aborts_once_and_requires_new_revision(self):
        self.active()
        events = self.engine.flush(self.boundary(), self.context)
        self.assertEqual(len(events), 1)
        self.assertTrue(self.ledger.accept(events[0]))
        self.assertEqual((events[0].status, events[0].reason_code), ("aborted", "PAUSED"))
        self.assertEqual(self.engine.flush(self.boundary(), self.context), ())
        with self.assertRaises(ContractError):
            self.engine.reset(self.context)
        with self.assertRaises(ContractError):
            self.engine.process(synthetic_pose(170, 900, 9, self.context), self.context)
        resumed = replace(self.context, context_rev=2)
        self.engine.reset(resumed)
        self.sequence(resumed, offset=1000, frame_offset=10)
        self.assertEqual(self.engine.completed_reps, 1)
        self.assertEqual(self.closures()[-1].attempt_index, 2)

    def test_resume_keeps_completed_count_and_sequence(self):
        self.sequence()
        self.engine.flush(self.boundary(), self.context)
        resumed = replace(self.context, context_rev=2)
        self.engine.reset(resumed)
        self.sequence(resumed, offset=2000, frame_offset=20)
        self.assertEqual(self.engine.completed_reps, 2)
        self.assertEqual(self.closures()[-1].completed_index, 2)
        self.assertEqual(self.closures()[-1].attempt_index, 2)

    def test_new_set_resets_counts_and_rejects_old_results(self):
        self.sequence()
        self.engine.flush(self.boundary("switch_set"), self.context)
        new = replace(self.context, set_id="set2", exercise_id="pushup", context_rev=2)
        self.engine.reset(new)
        with self.assertRaises(ContractError):
            self.engine.process(synthetic_pose(170, 2000, 20, self.context), self.context)
        self.sequence(new, offset=2000, frame_offset=20)
        self.assertEqual(self.engine.completed_reps, 1)
        self.assertEqual(self.closures()[-1].attempt_index, 1)

    def test_long_unsampled_gap_aborts_at_last_observation(self):
        self.active()
        result = self.feed(synthetic_pose(170, 2000, 25, self.context))
        event = result.rep_events[0]
        self.assertEqual((event.status, event.reason_code), ("aborted", "TRACKING_GAP"))
        self.assertEqual((event.end_ms, event.end_frame_id, event.meta.source_t_ms), (700, 7, 2000))
        self.assertEqual(self.engine.completed_reps, 0)

    def test_missing_person_long_gap_does_not_count(self):
        self.active()
        for t, n in ((800, 8), (1300, 13)):
            pose = synthetic_pose(170, t, n, self.context)
            result = self.feed(replace(pose, landmarks=(None,) * 33, tracking_status="no_person"))
            self.assertFalse(result.state.can_count)
            self.assertEqual(result.state.phase, "unknown")
        self.assertEqual(self.closures()[0].status, "aborted")

    def test_short_missing_gap_preserves_attempt_until_valid_evidence(self):
        self.active()
        pose = synthetic_pose(90, 800, 8, self.context)
        result = self.feed(replace(pose, tracking_status="low_quality"))
        self.assertFalse(result.state.can_count)
        self.assertEqual(result.rep_events, ())
        self.assertIsNotNone(result.state.active_rep_id)
        for t, angle in ((900, 90), (1000, 105), (1100, 130), (1200, 160), (1300, 170)):
            self.feed(synthetic_pose(angle, t, t // 100, self.context))
        self.assertEqual(self.engine.completed_reps, 1)

    def test_locked_side_cannot_be_replaced_by_visible_opposite_side(self):
        self.active()
        pose = synthetic_pose(170, 800, 8, self.context)
        points = list(pose.landmarks)
        for i in (23, 25, 27):
            points[i] = None
        result = self.feed(replace(pose, landmarks=tuple(points)))
        self.assertFalse(result.state.can_count)
        self.assertEqual(self.engine.completed_reps, 0)

    def test_visibility_presence_bounds_and_view_gates(self):
        base = synthetic_pose(170, 0, 0, self.context)
        cases = [replace(base, view="front"), replace(base, view="unknown")]
        for field, value in (("visibility", .1), ("presence", .1), ("x", 1.1)):
            points = tuple(None if p is None else replace(p, **{field: value}) for p in base.landmarks)
            cases.append(replace(base, landmarks=points))
        for pose in cases:
            with self.subTest(pose=pose):
                engine = BaselineMotionEngine()
                engine.reset(self.context)
                result = engine.process(pose, self.context)
                self.assertFalse(result.state.can_count)
                self.assertEqual(result.rep_events, ())

    def test_bad_time_frame_and_session_are_rejected_without_advancing(self):
        pose = synthetic_pose(170, 100, 1, self.context)
        self.feed(pose)
        invalid = [pose, replace(pose, meta=replace(pose.meta, frame_id=2, t_ms=90)),
                   replace(pose, meta=replace(pose.meta, frame_id=0, t_ms=200)),
                   replace(pose, meta=replace(pose.meta, session_id="other"))]
        for bad in invalid:
            with self.assertRaises(ContractError):
                self.engine.process(bad, self.context)
        self.feed(synthetic_pose(170, 200, 2, self.context))
        self.assertEqual(self.engine.attempt_count, 0)

    def test_flush_bad_boundary_does_not_close_attempt(self):
        self.active()
        for boundary in (self.boundary(t=600), replace(self.boundary(), context_rev=2),
                         replace(self.boundary(), last_frame_id=None), self.boundary(frame=6)):
            with self.assertRaises(ContractError):
                self.engine.flush(boundary, self.context)
        self.assertEqual(len(self.engine.flush(self.boundary("stop"), self.context)), 1)

    def test_no_frame_stop_creates_no_fake_event(self):
        self.assertEqual(self.engine.flush(Boundary(1, self.context.set_id, 0, None, "stop"), self.context), ())

    def test_reset_cannot_erase_active_rep_or_change_same_set(self):
        self.active()
        with self.assertRaises(ContractError):
            self.engine.reset(replace(self.context, context_rev=2))
        self.engine.flush(self.boundary(), self.context)
        with self.assertRaises(ContractError):
            self.engine.reset(replace(self.context, context_rev=2, exercise_id="pushup"))

    def test_timed_out_continuous_attempt_is_incomplete(self):
        self.engine = BaselineMotionEngine(MotionConfig(max_cycle_ms=1000))
        self.engine.reset(self.context)
        self.active()
        for i in range(8, 16):
            self.feed(synthetic_pose(90, i * 100, i, self.context))
        self.assertEqual(self.closures()[0].reason_code, "CYCLE_TIMEOUT")
        self.assertEqual(self.closures()[0].status, "incomplete")

    def test_skipped_ids_and_irregular_pts_keep_source_identity(self):
        for i, pose in enumerate(demo_poses(self.context)):
            self.feed(replace(pose, meta=replace(pose.meta, frame_id=i * 3,
                                                t_ms=pose.meta.t_ms + i * 3 + (i % 3) * 7)))
        self.assertEqual(self.engine.completed_reps, 1)
        event = self.closures()[0]
        self.assertEqual((event.start_frame_id, event.end_frame_id), (15, 39))
        self.assertEqual((event.start_ms, event.end_ms), (529, 1346))

    def test_gap_while_ready_requires_a_fresh_start_position(self):
        for pose in list(demo_poses(self.context))[:4]:
            self.feed(pose)
        for i, angle in enumerate((140, 90, 110, 140, 170), 20):
            self.feed(synthetic_pose(angle, i * 100, i, self.context))
        self.assertEqual(self.engine.attempt_count, 0)

    def test_ended_session_cannot_be_resumed(self):
        self.engine.flush(Boundary(1, self.context.set_id, 0, None, "stop"), self.context)
        with self.assertRaises(ContractError):
            self.engine.reset(replace(self.context, context_rev=2))
        self.engine.reset(replace(self.context, session_id="new-session"))

    def test_late_pre_pause_frames_cannot_enter_resumed_state(self):
        self.sequence()
        self.engine.flush(self.boundary(t=1500, frame=15), self.context)
        resumed = replace(self.context, context_rev=2)
        self.engine.reset(resumed)
        for t, n in ((1400, 20), (2000, 14)):
            with self.assertRaises(ContractError):
                self.engine.process(synthetic_pose(170, t, n, resumed), resumed)
        self.assertEqual(self.engine.completed_reps, 1)

    def test_seeded_noise_keeps_event_lifecycle_and_count_balance(self):
        rng = random.Random(11)
        for i in range(1500):
            self.feed(synthetic_pose(rng.uniform(60, 175), i * 100, i, self.context))
        events = self.engine.flush(self.boundary("stop"), self.context)
        for event in events:
            self.ledger.accept(event)
        completed = sum(e.status == "completed" for e in self.closures())
        self.assertEqual(self.engine.completed_reps, completed)
        self.assertEqual(self.engine.attempt_count, len(self.closures()) + len(events))


class GeometryTests(unittest.TestCase):
    def test_pixel_corrected_angle_in_landscape_and_portrait(self):
        ctx = demo_context()
        for width, height in ((640, 480), (480, 640), (1920, 1080)):
            for angle in (30, 90, 120, 170):
                pose = synthetic_pose(angle, 0, 0, ctx, width, height)
                a, b, c = (pose.landmarks[i] for i in (23, 25, 27))
                self.assertAlmostEqual(joint_angle_2d(a, b, c, width, height), angle, places=8)

    def test_degenerate_nonfinite_and_bad_dimensions_are_unknown(self):
        p = Landmark(.5, .5, 0, 1, None)
        q = replace(p, x=.8)
        self.assertIsNone(joint_angle_2d(p, p, q, 640, 480))
        self.assertIsNone(joint_angle_2d(replace(p, x=math.nan), p, q, 640, 480))
        self.assertIsNone(joint_angle_2d(q, p, q, 0, 480))

    def test_bad_configuration_is_rejected(self):
        for factory in (lambda: CycleRule(100, 150, 165), lambda: MotionConfig(max_gap_ms=0),
                        lambda: MotionConfig(min_cycle_ms=40000), lambda: MotionConfig(visibility_min=2)):
            with self.assertRaises(ValueError):
                factory()


class OfflineRunnerTests(unittest.TestCase):
    def run_cli(self, args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(args)
        return code, [json.loads(x) for x in out.getvalue().splitlines()], err.getvalue()

    def test_demos_and_stop_midway(self):
        for exercise in ("squat", "pushup"):
            for scenario in ("complete", "shallow", "stop_midway"):
                code, rows, error = self.run_cli(["--demo", exercise, "--scenario", scenario])
                self.assertEqual((code, error), (0, ""))
                self.assertTrue(rows[0]["synthetic"])
                self.assertEqual(rows[-1]["completed_reps"], int(scenario != "stop_midway"))
                if scenario == "stop_midway":
                    self.assertEqual(rows[-2]["events"][0]["status"], "aborted")

    def test_reads_pose_jsonl_and_refuses_output_overwrite(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            ctx = demo_context()
            (root / "context.json").write_text(json.dumps(asdict(ctx)), encoding="utf-8")
            (root / "poses.jsonl").write_text("\n".join(json.dumps(asdict(p)) for p in demo_poses(ctx)), encoding="utf-8")
            args = ["--poses", str(root / "poses.jsonl"), "--context", str(root / "context.json")]
            code, rows, error = self.run_cli(args)
            self.assertEqual((code, error), (0, ""))
            self.assertEqual(rows[-1]["completed_reps"], 1)
            (root / "keep.jsonl").write_text("keep", encoding="utf-8")
            code, _, _ = self.run_cli(args + ["--output", str(root / "keep.jsonl")])
            self.assertEqual(code, 1)
            self.assertEqual((root / "keep.jsonl").read_text(), "keep")


if __name__ == "__main__":
    unittest.main()
