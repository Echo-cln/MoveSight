"""Acceptance-preview integration: actual B+C, fake source only for device tests."""
from dataclasses import replace
from time import monotonic_ns
import unittest

from movesight.contracts import FramePacket, ReadResult, Landmark
from movesight.motion.synthetic import demo_poses
from movesight.preview.session import Options, PreviewSession
from movesight.preview.worker import PreviewWorker


def feed(session, *, scenario="complete", offset=0, frame_offset=0, view="left_side"):
    for pose in demo_poses(session.context, scenario):
        yield replace(pose, view=view, meta=replace(pose.meta,
                      t_ms=pose.meta.t_ms + offset, frame_id=pose.meta.frame_id + frame_offset,
                      captured_mono_ns=monotonic_ns()))


class SessionTests(unittest.TestCase):
    def test_complete_geometry_reaches_c_pass_and_fail_in_both_exercises(self):
        for exercise in ("squat", "pushup"):
            for bad in (False, True):
                with self.subTest(exercise=exercise, bad=bad):
                    session = PreviewSession("full-geometry", Options(exercise, "left_side", True))
                    for pose in feed(session):
                        points = list(pose.landmarks)
                        if exercise == "squat":
                            for shoulder, hip in ((11, 23), (12, 24)):
                                h = points[hip]
                                bent = bad and pose.meta.t_ms >= 800
                                points[shoulder] = Landmark(h.x + (.25 if bent else 0), h.y-.10, 0., 1., 1.)
                        else:
                            for shoulder, hip, ankle in ((11, 23, 27), (12, 24, 28)):
                                s = points[shoulder]
                                points[hip] = Landmark(s.x + (.25 if bad else 0), s.y+.2, 0., 1., 1.)
                                points[ankle] = Landmark(s.x, s.y+.4, 0., 1., 1.)
                        for extra in (0, 50):
                            session.process(replace(pose, landmarks=tuple(points), meta=replace(pose.meta,
                                frame_id=pose.meta.frame_id*2+extra//50, t_ms=pose.meta.t_ms+extra,
                                captured_mono_ns=monotonic_ns())))
                    self.assertEqual(session.completed, 1)
                    self.assertEqual(session.last_quality.overall, "fail" if bad else "pass")
                    session.close()

    def test_both_exercises_count_and_safe_c_explicitly_abstains(self):
        for exercise in ("squat", "pushup"):
            with self.subTest(exercise=exercise):
                session = PreviewSession("test", Options(exercise, "left_side"), mode="offline")
                for pose in feed(session):
                    session.process(pose)
                self.assertEqual(session.completed, 1)
                self.assertEqual(session.attempts, 1)
                self.assertEqual(session.last_quality.overall, "unknown")
                self.assertTrue(all(c.reason_code == "RULE_NOT_VALIDATED" for c in session.last_quality.checks))
                self.assertFalse(session.coaching.open_rep_ids)
                session.close()
                session.close()  # no duplicate final / counter
                self.assertEqual(session.quality_counts["unknown"], 1)

    def test_pause_closes_open_attempt_then_resume_preserves_count(self):
        session = PreviewSession("pause", Options(view="left_side"))
        for pose in feed(session):
            session.process(pose)
        for pose in feed(session, scenario="stop_midway", offset=1500, frame_offset=15):
            session.process(pose)
        self.assertTrue(session.coaching.open_rep_ids)
        session.pause()
        self.assertEqual(session.completed, 1)
        self.assertEqual(session.last_closed.status, "aborted")
        self.assertEqual(session.last_closed.reason_code, "PAUSED")
        self.assertEqual(session.last_quality.overall, "not_scored")
        self.assertFalse(session.coaching.open_rep_ids)
        session.pause()
        session.resume()
        for pose in feed(session, offset=2600, frame_offset=26):
            session.process(pose)
        self.assertEqual(session.completed, 2)
        self.assertEqual(session.attempts, 3)
        self.assertEqual(session.context.context_rev, 2)
        session.close()

    def test_front_and_unconfirmed_view_never_count(self):
        for view in ("front", "unknown"):
            session = PreviewSession("view", Options(view=view))
            for pose in feed(session, view=view):
                session.process(pose)
            self.assertEqual(session.completed, 0)
            self.assertFalse(session.state.can_count)
            self.assertIsNone(session.last_quality)
            session.close()

    def test_stop_mid_rep_finalizes_as_not_scored(self):
        session = PreviewSession("stop", Options(view="left_side"))
        for pose in feed(session, scenario="stop_midway"):
            session.process(pose)
        session.close()
        self.assertEqual(session.completed, 0)
        self.assertEqual(session.last_quality.overall, "not_scored")
        self.assertEqual(session.last_closed.reason_code, "STOPPED")
        with self.assertRaises(RuntimeError):
            session.process(pose)

    def test_experimental_flag_is_opt_in_and_missing_trunk_still_unknown(self):
        session = PreviewSession("experiment", Options(view="left_side", experimental=True))
        self.assertTrue(session.coaching.config.rules.experimental_rules_enabled)
        self.assertFalse(session.coaching.config.feedback.enabled)
        # Sample the exact synthetic motion more densely. The rule requires
        # three actual bottom observations; the B-only fixture has only two.
        for pose in feed(session):
            for extra in (0, 50):
                session.process(replace(pose, meta=replace(pose.meta,
                    frame_id=pose.meta.frame_id * 2 + extra // 50,
                    t_ms=pose.meta.t_ms + extra, captured_mono_ns=monotonic_ns())))
        self.assertEqual(session.completed, 1)
        self.assertEqual(session.last_quality.overall, "unknown")
        checks = {c.check_id: c for c in session.last_quality.checks}
        self.assertEqual(checks["squat_depth"].verdict, "pass")
        self.assertEqual(checks["squat_torso_control"].verdict, "unknown")
        session.close()

    def test_input_gap_does_not_complete_a_rep(self):
        session = PreviewSession("gap", Options(view="left_side"))
        poses = list(feed(session))
        for pose in poses[:9]:
            session.process(pose)
        missing = replace(poses[9], tracking_status="no_person", landmarks=(None,) * 33,
                          meta=replace(poses[9].meta, t_ms=1600, captured_mono_ns=monotonic_ns()))
        session.process(missing)
        self.assertEqual(session.completed, 0)
        self.assertEqual(session.last_closed.reason_code, "TRACKING_GAP")
        self.assertEqual(session.last_quality.overall, "not_scored")
        session.close()


class WorkerTests(unittest.TestCase):
    def test_overwritten_display_snapshots_preserve_final_business_results(self):
        events, poses = [], {}
        class Source:
            def open(self, spec, sid, origin):
                session = PreviewSession(sid, Options(view="left_side"))
                self.iterator = iter(feed(session))
            def read(self):
                pose = next(self.iterator, None)
                if pose is None:
                    return ReadResult("eof", None)
                poses[pose.meta.frame_id] = pose
                return ReadResult("frame", FramePacket(pose.meta, None))
            def close(self):
                events.append("source closed")
        class Pose:
            def __init__(self, model, settings):
                pass
            def process(self, frame):
                return poses[frame.meta.frame_id]
            def close(self):
                events.append("model closed")
        worker = PreviewWorker("unused", Options(view="left_side"), video="fake",
                               realtime=False, source_factory=Source, pose_factory=Pose)
        worker.start()
        worker.thread.join(3)
        snapshot = worker.poll()  # no UI polling until ALL frames have finished
        self.assertFalse(worker.thread.is_alive())
        self.assertEqual(snapshot.status, "ended")
        self.assertEqual((snapshot.completed, snapshot.attempts), (1, 1))
        self.assertEqual(snapshot.quality_counts, (0, 0, 1, 0))
        self.assertEqual(snapshot.last_quality.overall, "unknown")
        self.assertEqual(events, ["source closed", "model closed"])

    def test_one_source_owner_and_cleanup_after_pose_error(self):
        events = []
        class Source:
            def open(self, spec, sid, origin):
                events.append(("open", spec.kind))
                session = PreviewSession(sid, Options(view="left_side"))
                self.pose = next(feed(session))
            def read(self):
                return ReadResult("frame", FramePacket(self.pose.meta, None))
            def close(self):
                events.append("source closed")
        class BrokenPose:
            def __init__(self, model, settings):
                events.append("model loaded")
            def process(self, frame):
                raise RuntimeError("inference failed")
            def close(self):
                events.append("model closed")
        worker = PreviewWorker("unused", Options(view="left_side"),
                               source_factory=Source, pose_factory=BrokenPose)
        worker.start()
        worker.thread.join(3)
        self.assertFalse(worker.thread.is_alive())
        snapshot = worker.poll()
        self.assertEqual(snapshot.status, "error")
        self.assertIn("inference failed", snapshot.detail)
        self.assertEqual(events, ["model loaded", ("open", "camera"), "source closed", "model closed"])

    def test_model_failure_never_opens_camera(self):
        events = []
        def bad_model(*args):
            raise RuntimeError("MODEL_UNAVAILABLE")
        def camera():
            events.append("camera opened")
            raise AssertionError("unexpected camera")
        worker = PreviewWorker("unused", Options(), source_factory=camera, pose_factory=bad_model)
        worker.start()
        worker.thread.join(3)
        self.assertEqual(worker.poll().status, "error")
        self.assertEqual(events, [])

    def test_headless_cli_disallows_saving_camera_images(self):
        from movesight.preview.__main__ import main
        with self.assertRaises(SystemExit) as raised:
            main(["--headless", "--camera", "0", "--max-frames", "1"])
        self.assertEqual(raised.exception.code, 2)


try:
    import PIL
except ImportError:
    PIL = None


@unittest.skipIf(PIL is None, "preview optional Pillow dependency not installed")
class RenderingTests(unittest.TestCase):
    def test_research_verdict_and_unknown_are_explicit(self):
        from movesight.preview.render import quality_label
        session = PreviewSession("labels", Options(view="left_side"))
        for pose in feed(session):
            session.process(pose)
        q = session.last_quality
        self.assertEqual(quality_label(q, False), "无法判断")
        self.assertEqual(quality_label(replace(q, overall="pass"), True), "实验性规范")
        self.assertIn("无法判断", quality_label(replace(q, overall="pass"), False))

    def test_initial_buttons_are_local_and_running_options_locked(self):
        from movesight.preview.render import buttons, render
        from movesight.preview.worker import Snapshot
        snapshot = Snapshot()
        image = render(snapshot)
        self.assertEqual(image.size, (1280, 820))
        self.assertFalse(next(b for b in buttons(snapshot, False) if b.key == "experimental").selected)
        running = buttons(replace(snapshot, status="running"), True)
        self.assertTrue(next(b for b in running if b.key == "stop").enabled)
        self.assertTrue(all(not b.enabled for b in running if b.key in ("squat", "pushup", "left_side", "experimental")))
