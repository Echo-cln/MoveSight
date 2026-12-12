"""Integration boundary from the original application and schema2 to handoff."""
from copy import deepcopy
from dataclasses import asdict
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from movesight.application.storage import Store
from movesight.handoff.catalog import load_action, project_root
from movesight.handoff.fixtures42 import make_trace
from movesight.handoff.video import import_legacy_jsonl, import_pose_rows
from movesight.handoff.workflow import compare_inputs
from movesight.motion.synthetic import demo_context, demo_poses


def pose_rows(trace):
    result = []
    for frame in trace["frames"]:
        result.append({
            "meta": {"session_id": "session-2", "schema_version": "2.0.0",
                     "width": trace["width"], "height": trace["height"],
                     "frame_id": frame["frame_id"], "t_ms": frame["t_ms"],
                     "captured_mono_ns": 818_000_000 + frame["t_ms"] * 1_000_000},
            "landmarks": frame["landmarks"], "view_source": "manual",
            "tracking_status": "tracked", "view": "left_side", "view_confidence": None,
            "reason_codes": [],
        })
    return result


class LegacyPoseTests(unittest.TestCase):
    def setUp(self):
        self.action = load_action("bodyweight_squat")
        self.camera = {"view": "side", "facing": "left", "visible_side": "left"}

    def test_application_sqlite_round_trip_preserves_raw_identity_and_rep_metadata(self):
        ctx = demo_context()
        poses = list(demo_poses(ctx))
        with TemporaryDirectory() as folder:
            store = Store(folder)
            try:
                for pose in poses:
                    store.pose(ctx.session_id, pose)
                cursor = store.db.execute(
                    "SELECT data FROM poses WHERE session=? AND t_ms BETWEEN ? AND ? ORDER BY t_ms",
                    (ctx.session_id, poses[2].meta.t_ms, poses[-2].meta.t_ms))
                source = {"session_id": ctx.session_id, "set_id": ctx.set_id, "context_rev": ctx.context_rev,
                          "rep_id": "example-completed-rep"}
                imported = import_pose_rows((json.loads(data) for (data,) in cursor), self.action,
                                            source=source, phases=[], **self.camera)
            finally:
                store.close()
        self.assertEqual(imported["source"]["original_session_id"], ctx.session_id)
        self.assertEqual(imported["source"]["rep_id"], source["rep_id"])
        self.assertEqual(imported["source"]["kind"], "imported")
        stamps = [(p.meta.frame_id, p.meta.t_ms, p.meta.captured_mono_ns) for p in poses[2:-1]]
        self.assertEqual([(f["frame_id"], f["t_ms"], f["captured_mono_ns"])
                          for f in imported["frames"]], stamps)
        self.assertTrue(all(f["view"] == "left_side" for f in imported["frames"]))

    def test_valid_and_missing_observations_reach_comparator(self):
        reference = make_trace(self.action["action_id"])
        original = pose_rows(reference)
        trace = import_pose_rows(original, self.action, **self.camera, phases=reference["phases"], source={})
        result = compare_inputs(self.action, trace, reference, allow_provisional=True)[0]
        self.assertEqual(result["score"], 100)
        for mutation, code in (
            ({"view": "unknown"}, "UNSUPPORTED_VIEW"),
            ({"view_source": "unknown"}, "UNSUPPORTED_VIEW"),
            ({"view_source": "estimated", "view_confidence": None}, "UNCERTAIN_VIEW"),
            ({"view_source": "estimated", "view_confidence": .1}, "UNCERTAIN_VIEW"),
            ({"tracking_status": "low_quality", "reason_codes": ["LOW_VISIBILITY"]}, "LOW_QUALITY"),
            ({"tracking_status": "no_person"}, "NO_PERSON"),
        ):
            with self.subTest(fields=mutation):
                index = reference["phases"][2]["start_frame"]
                rows = list(original)
                rows[index] = {**rows[index], **mutation}
                imported = import_pose_rows(rows, self.action, **self.camera, phases=reference["phases"], source={})
                frame = imported["frames"][index]
                self.assertEqual(len(original), len(imported["frames"]))
                self.assertEqual(imported["source"]["pose_gate"]["masked_frames_by_reason"][code], 1)
                self.assertEqual(frame["landmarks"], [None] * 33)
                self.assertIn(code, frame["reason_codes"])
                self.assertIsNotNone(rows[index]["landmarks"][25])
                report = compare_inputs(self.action, imported, reference, allow_provisional=True)[0]
                self.assertIsNone(report["score"])
                self.assertIsNone(report["provisional_score"])

    def test_front_oblique_and_both_sides_are_checked_without_reflection(self):
        row = asdict(next(demo_poses(demo_context())))
        for original in ("front", "oblique", "right_side"):
            with self.subTest(view=original), self.assertRaisesRegex(ValueError, "camera"):
                import_pose_rows([dict(row, view=original)], self.action, **self.camera, phases=[], source={})
        cases = [
            ("bodyweight_squat", "right_side", "side", "left", "right"),
            ("bodyweight_squat", "left_side", "side", "right", "left"),
            ("dumbbell_lateral_raise", "front", "front", "front", "both"),
            ("dumbbell_shoulder_press", "oblique", "oblique", "front", "both"),
        ]
        for key, raw, view, facing, visible in cases:
            with self.subTest(action=key, view=raw):
                imported = import_pose_rows([dict(row, view=raw)], load_action(key),
                                            view=view, facing=facing, visible_side=visible, phases=[], source={})
                self.assertEqual(imported["frames"][0]["landmarks"][25], row["landmarks"][25])
                self.assertEqual(imported["frames"][0]["landmarks"][26], row["landmarks"][26])
                self.assertEqual(imported["facing"], facing)
                self.assertEqual(imported["visible_side"], visible)

    def test_public_schema_and_selected_session_cannot_be_overridden(self):
        rows = [asdict(p) for p in demo_poses(demo_context())]
        for path, value in [
            (("meta", "schema_version"), "1.0.1"), (("meta", "session_id"), "other-session"),
            (("meta", "frame_id"), 0), (("meta", "t_ms"), 0), (("meta", "width"), 100),
            (("meta", "captured_mono_ns"), -1), (("tracking_status",), "bad_status"),
            (("view",), "side"), (("view_confidence",), 4), (("view_source",), "unchecked"),
        ]:
            with self.subTest(path=path), self.assertRaises(ValueError):
                changed = deepcopy(rows[:2])
                target = changed[1]["meta"] if path[0] == "meta" else changed[1]
                target[path[-1]] = value
                import_pose_rows(changed, self.action, **self.camera, source={}, phases=[])
        with self.assertRaises(ValueError):
            import_pose_rows(rows, self.action, **self.camera, source={"session_id": "other"}, phases=[])

    def test_replay_envelope_rejected_before_flattening_different_sets(self):
        mixed = project_root() / "examples/schema2_input_stream.jsonl"
        with self.assertRaisesRegex(ValueError, "one completed rep"):
            import_legacy_jsonl(mixed, self.action, **self.camera, phases=[])

    def test_strict_jsonl_null_presence_and_uncertain_point(self):
        row = asdict(next(demo_poses(demo_context())))
        row["landmarks"][25]["visibility"] = .55
        row["landmarks"][26]["presence"] = None
        with TemporaryDirectory() as root:
            path = Path(root) / "trace.jsonl"
            path.write_text(json.dumps(row), encoding="utf-8")
            trace = import_legacy_jsonl(path, self.action, **self.camera, phases=[])
            self.assertIsNone(trace["frames"][0]["landmarks"][25])
            self.assertNotIn("presence", trace["frames"][0]["landmarks"][26])
            path.write_text('{"meta":{},"meta":{}}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "DUPLICATE_JSON_KEY"):
                import_legacy_jsonl(path, self.action, **self.camera, phases=[])
