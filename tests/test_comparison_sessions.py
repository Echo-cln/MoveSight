"""Post-training review against real SQLite tables, without a camera or vision SDK."""
from copy import deepcopy
from dataclasses import replace
import json
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from xml.etree import ElementTree

from movesight.application.comparison import Busy, ComparisonService
from movesight.application.storage import Store
from movesight.contracts import (CheckResult, EventMeta, FrameMeta, Landmark, PoseFrame,
                                QualityEvent, RepEvent, SCHEMA_VERSION, validate)
from movesight.handoff.fixtures42 import make_trace


class ComparisonSessionTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = Store(folder.name)
        self.addCleanup(self.store.close)
        self.controller = SimpleNamespace(current=None, model="unused-model")
        self.service = ComparisonService(self.store, self.controller)
        self.sid, self.group, self.rep = "session-7", "set-1-1", "squat-rep-7"
        self.session = {
            "id": self.sid, "status": "completed", "input_kind": "camera", "quality_count": True,
            "plan": [{"exercise": "pushup", "view": "right_side", "sets": 1, "target": 1},
                     {"exercise": "squat", "view": "left_side", "sets": 1, "target": 1}],
            "recording": {"status": "disabled"}, "configuration": {"training": {}},
        }
        self.store.save_session(self.sid, self.session)
        self.reference = dict(make_trace("bodyweight_squat"), phases=[])
        self.request = {
            "action_id": "bodyweight_squat", "allow_provisional": True,
            "user": {"session_id": self.sid, "set_id": self.group, "rep_id": self.rep,
                     "view": "side", "visible_side": "left", "facing": "left"},
            "reference": {"trace": self.reference},
        }
        # The saved exercise occurs late in the session. Neither original clock
        # is equal to the file's compact (frame index, presentation time).
        self.frames = [dict(frame, frame_id=200+3*i, t_ms=10000+100*i)
                       for i, frame in enumerate(self.reference["frames"])]
        first, last = self.frames[0], self.frames[-1]
        end_ms = last["t_ms"]
        meta = EventMeta(SCHEMA_VERSION, "close-7", self.sid, self.group, 2, end_ms,
                         end_ms * 1_000_000, "motion")
        self.closed = RepEvent(meta, "rep.closed", self.rep, "squat", 1, "completed",
                               first["t_ms"], end_ms, first["frame_id"], last["frame_id"], 1, None)
        start = replace(self.closed, event_type="rep.started", status="started",
                        meta=replace(meta, event_id="start-7", source_t_ms=first["t_ms"]),
                        end_ms=None, end_frame_id=None, completed_index=None)
        # A 100-point reference self-match must never overwrite C's final fail.
        check = CheckResult("squat_depth", "fail", "SHALLOW", first["t_ms"], end_ms, .9, "medium", ())
        quality = QualityEvent(replace(meta, event_id="quality-7", producer="coaching"),
                               self.rep, "squat_side_v1", "final", 1, "fail", (check,))
        for event in (start, self.closed, quality):
            validate(event)
        self.store.events(self.sid, [start, self.closed, quality])
        self.before = self.store.record(self.sid)
        self.assertEqual(self.before["summary"]["fail"], 1)
        self.assertEqual(self.before["summary"]["credited"], 0)

    def assert_training_unchanged(self):
        stored = self.store.record(self.sid)
        stored.pop("reference_comparisons", None)
        self.assertEqual(stored, self.before)

    def save_poses(self, samples, *, unknown=None):
        for frame in samples:
            t = frame["t_ms"]
            meta = FrameMeta(SCHEMA_VERSION, self.sid, frame["frame_id"], t,
                             self.reference["width"], self.reference["height"], 1_000_000 + t*1_000_000)
            points = tuple(Landmark(**p) if p else None for p in frame["landmarks"])
            missing = frame["frame_id"] == unknown
            pose = PoseFrame(meta, points, "tracked", "unknown" if missing else "left_side",
                             "unknown" if missing else "manual", None, ())
            validate(pose)
            self.store.pose(self.sid, pose)

    def media_trace(self, frames):
        return dict(self.reference, frames=frames, source={"kind": "video", "path": "test.mp4"})

    def add_recording(self):
        video = self.store.root / "media" / f"{self.sid}.mp4"
        video.touch()
        lead = dict(self.frames[0], frame_id=197, t_ms=9900)
        tail = dict(self.frames[-1], frame_id=self.closed.end_frame_id+3, t_ms=self.closed.end_ms+100)
        encoded = []
        for i, frame in enumerate([lead, *self.frames, tail]):
            pts = frame["t_ms"] - lead["t_ms"]
            self.store.index(self.sid, i, pts, frame["frame_id"], frame["t_ms"])
            encoded.append(dict(frame, frame_id=i, t_ms=pts))
        self.session.update(recording={"status": "ready", "video_relative_path": f"media/{video.name}",
                                       "encoded_frames": len(encoded), "source_origin_ms": lead["t_ms"],
                                       "index_available": True})
        self.store.save_session(self.sid, self.session)
        self.before = self.store.record(self.sid)
        return video, self.media_trace(encoded)

    def test_original_video_has_priority_over_recording_and_sampled_pose(self):
        self.add_recording()
        self.save_poses(self.frames[:2])
        uploaded = self.store.root / "uploads" / "training.mp4"
        uploaded.touch()
        self.store.add_upload("u-1", uploaded.name, "uploads/training.mp4")
        self.session.update(input_kind="video", configuration={"training": {"upload_id": "u-1"}})
        self.store.save_session(self.sid, self.session)
        self.before = self.store.record(self.sid)
        # Adjacent frames fail exactly one of the two window predicates.
        frames = [dict(self.frames[0], frame_id=199, t_ms=10000), *self.frames,
                  dict(self.frames[-1], t_ms=self.closed.end_ms+1)]
        with patch("movesight.application.comparison.extract_video",
                   return_value=(self.media_trace(frames), {"decoded_frames": len(frames)})) as extract:
            report = self.service.run(self.request)["report"]
        extract.assert_called_once()
        self.assertEqual(extract.call_args.args[0], uploaded)
        self.assertEqual(report["post_training"]["link"]["evidence_source"], "original_upload")
        self.assertEqual(report["post_training"]["link"]["sample_count"], len(self.frames))
        self.assertEqual(report["score"], 100)
        self.assert_training_unchanged()

    def test_deleted_upload_uses_recording_index_and_restores_source_frame_addresses(self):
        self.session.update(input_kind="video", configuration={"training": {"upload_id": "deleted"}})
        path, recorded = self.add_recording()
        with patch("movesight.application.comparison.extract_video", return_value=(recorded, {})) as extract:
            report = self.service.run(self.request)["report"]
        self.assertEqual(extract.call_args.args[0], path)
        link = report["post_training"]["link"]
        self.assertEqual(link["evidence_source"], "recording_index")
        self.assertEqual(link["sample_count"], len(self.frames))
        self.assertEqual(report["provenance"]["user_source"]["kind"], "imported")
        expected = {f["frame_id"]: f["t_ms"] for f in self.frames}
        pairs = [pair for p in report["phases"] for pair in p["alignment"]]
        self.assertTrue(pairs)
        for pair in pairs:
            self.assertEqual(expected[pair["user_frame_id"]], pair["user_t_ms"])
        self.assertEqual(report["score"], 100)
        self.assert_training_unchanged()

    def test_unmatched_recording_time_or_count_never_becomes_a_report(self):
        _, recorded = self.add_recording()
        wrong_time = deepcopy(recorded)
        wrong_time["frames"][5]["t_ms"] += 8
        for bad in (wrong_time, dict(recorded, frames=recorded["frames"][:-1])):
            with self.subTest(count=len(bad["frames"])), self.assertRaises(ValueError), \
                    patch("movesight.application.comparison.extract_video", return_value=(bad, {})):
                self.service.run(self.request)
        self.assertEqual(self.store.comparisons(self.sid), [])
        self.assert_training_unchanged()

    def test_recording_index_requires_consistent_source_clock_and_increasing_ids(self):
        _, recorded = self.add_recording()
        row = self.store.recording_index(self.sid)[5]
        fid, time = row["source_frame_id"], row["source_t_ms"]
        # Encoded frame numbers and PTS are still intact in both corruptions.
        for source_id, source_time in ((fid, time+20), (fid-3, time)):
            with self.store.db:
                self.store.db.execute(
                    "UPDATE recording_index SET source_frame_id=?,source_t_ms=? WHERE session=? AND frame_index=5",
                    (source_id, source_time, self.sid))
            with self.subTest(frame=source_id, t_ms=source_time), self.assertRaises(ValueError), \
                    patch("movesight.application.comparison.extract_video", return_value=(recorded, {})):
                self.service.run(self.request)
        self.assertEqual(self.store.comparisons(self.sid), [])
        self.assert_training_unchanged()

    def test_pose_only_review_persists_separately_and_keeps_original_quality(self):
        self.save_poses(self.frames)
        result = self.service.run(self.request)
        rid, report = result["report_id"], result["report"]
        self.assertEqual(report["score"], 100)
        self.assertFalse(report["post_training"]["affects_live_counts"])
        link = report["post_training"]["link"]
        self.assertEqual(link["evidence_source"], "sampled_pose")
        self.assertEqual(link["event_id"], self.closed.meta.event_id)
        self.assertEqual(link["context_rev"], self.closed.meta.context_rev)
        self.assertEqual(link["rep_id"], self.rep)
        self.assertEqual(link["set_id"], self.group)
        self.assertEqual(json.loads(self.store.comparison(rid, "json")), report)
        self.assertIn("徒手深蹲", self.store.comparison(rid, "md"))
        ElementTree.fromstring(self.store.comparison(rid, "svg"))
        summary, = self.store.record(self.sid)["reference_comparisons"]
        self.assertEqual(summary["report_id"], rid)
        self.assert_training_unchanged()
        self.store.delete_session(self.sid)
        self.assertIsNone(self.store.comparison(rid, "json"))

    def test_sparse_gapped_and_unconfirmed_pose_windows_withhold_full_score(self):
        for mode, samples, unknown in (
            ("too_short", self.frames[:5], None),
            ("time_gap", self.frames[:20]+self.frames[24:], None),
            ("uncertain_camera", self.frames, self.frames[26]["frame_id"]),
        ):
            with self.subTest(mode=mode):
                with self.store.db:
                    self.store.db.execute("DELETE FROM poses WHERE session=?", (self.sid,))
                self.save_poses(samples, unknown=unknown)
                report = self.service.run(self.request)["report"]
                self.assertIn("SAMPLED_POSE_INSUFFICIENT", report["reason_codes"])
                self.assertIsNone(report["provisional_score"])
                self.assertIsNone(report["score"])
                self.assert_training_unchanged()

    def test_wrong_group_exercise_camera_cycle_or_no_evidence_cannot_change_counts(self):
        with self.assertRaises(ValueError):
            self.service.run(self.request)
        self.save_poses(self.frames)
        for body in [
            {**self.request, "action_id": "standard_push_up"},
            {**self.request, "action_id": "goblet_squat"},
            {**self.request, "cycle": 2},
            {**self.request, "all_cycles": True},
            *[{**self.request, "user": {**self.request["user"], key: value}}
              for key, value in (("set_id", "set-0-1"), ("session_id", "other"),
                                 ("rep_id", "another-rep"), ("visible_side", "right"))],
        ]:
            with self.subTest(action=body["action_id"], user=body["user"]), self.assertRaises(ValueError):
                self.service.run(body)
        self.assertEqual(self.store.comparisons(self.sid), [])
        self.assert_training_unchanged()

    def test_unfinished_or_ambiguous_repetitions_are_not_selected(self):
        self.save_poses(self.frames)
        for i, status in enumerate(("incomplete", "aborted"), start=2):
            event = replace(self.closed, meta=replace(self.closed.meta, event_id=f"close-{status}"),
                            rep_id=f"rejected-{i}", attempt_index=i, status=status,
                            reason_code="TRACKING_GAP", completed_index=None)
            validate(event)
            self.store.events(self.sid, (event,))
            self.before = self.store.record(self.sid)
            user = {**self.request["user"], "rep_id": event.rep_id}
            with self.subTest(status=status), self.assertRaises(ValueError):
                self.service.run({**self.request, "user": user})
            self.assert_training_unchanged()
        # Simulate an inconsistent old event log. Do not select the first match.
        duplicate = replace(self.closed, meta=replace(self.closed.meta, event_id="second-close"))
        self.store.events(self.sid, (duplicate,))
        self.before = self.store.record(self.sid)
        with self.assertRaises(ValueError):
            self.service.run(self.request)
        self.assertEqual(self.store.comparisons(self.sid), [])
        self.assert_training_unchanged()

    def test_two_candidate_cycles_cannot_silently_replace_one_completed_rep(self):
        frames = [dict(frame, frame_id=200+i, t_ms=10000+40*i)
                  for i, frame in enumerate(self.frames * 2)]
        # Use a full-frame recording, not the sparse-pose path.
        media = self.store.root / "uploads" / "training.mp4"
        media.touch()
        self.store.add_upload("u-2", media.name, "uploads/training.mp4")
        self.session.update(input_kind="video", configuration={"training": {"upload_id": "u-2"}})
        self.store.save_session(self.sid, self.session)
        self.before = self.store.record(self.sid)
        with patch("movesight.application.comparison.extract_video", return_value=(self.media_trace(frames), {})):
            with self.assertRaisesRegex(ValueError, "多个候选"):
                self.service.run(self.request)
        self.assertEqual(self.store.comparisons(self.sid), [])
        self.assert_training_unchanged()

    def test_active_training_returns_busy_and_releases_review_lock(self):
        self.save_poses(self.frames)
        self.controller.current = SimpleNamespace(thread=SimpleNamespace(is_alive=lambda: True))
        with self.assertRaises(Busy):
            self.service.run(self.request)
        self.assertEqual(self.store.comparisons(self.sid), [])
        self.controller.current = None
        self.assertEqual(self.service.run(self.request)["report"]["status"], "compared")
        self.assert_training_unchanged()

    def test_nearby_rest_is_allowed_only_for_a_unique_peak_in_the_recorded_rep(self):
        from movesight.application.comparison import _video_window
        from movesight.handoff.catalog import load_action
        action = load_action("standard_push_up")
        trace = dict(make_trace("standard_push_up"), phases=[])
        link = dict(event_id="x", start_frame_id=17, end_frame_id=45, start_ms=680, end_ms=1800)
        selected = _video_window(action, trace, {"attempts":[]}, link, automatic=True)
        self.assertGreater(len(selected), 29)
        self.assertTrue(680 <= link["rest_context"]["peak_ms"] <= 1800)
        outside = dict(event_id="x", start_frame_id=30, end_frame_id=46, start_ms=1200, end_ms=1840)
        self.assertEqual(_video_window(action, trace, {"attempts":[]}, outside, automatic=True),
                         trace["frames"][30:47])
        neighbor = {"meta":{"event_id":"before"}, "start_ms":0, "end_ms":679}
        current = {k:v for k,v in link.items() if k != "rest_context"}
        self.assertEqual(_video_window(action, trace, {"attempts":[neighbor]}, current, automatic=True),
                         trace["frames"][17:46])
        self.assertEqual(_video_window(action, trace, {"attempts":[]}, current, automatic=False),
                         trace["frames"][17:46])
