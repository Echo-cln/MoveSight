"""IO and legacy-adapter regressions using temporary, synthetic local files."""
from __future__ import annotations

from contextlib import redirect_stderr
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from movesight.handoff.catalog import load_action, project_root
from movesight.handoff.cli import _save_report, main
from movesight.handoff.io import load_json, phases_from_file, write_json
from movesight.handoff.trace import validate_trace
from movesight.handoff.video import import_legacy_jsonl


class IOTests(unittest.TestCase):
    def test_exclusive_write_preserves_existing_file(self):
        with TemporaryDirectory() as root:
            path = Path(root) / "report.json"
            write_json(path, {"first": 1})
            with self.assertRaises(FileExistsError):
                write_json(path, {"replacement": 2})
            self.assertEqual(load_json(path), {"first": 1})
            write_json(path, {"replacement": 2}, overwrite=True)
            self.assertEqual(load_json(path), {"replacement": 2})

    def test_nonfinite_json_rejected_before_writing(self):
        with TemporaryDirectory() as root:
            path = Path(root) / "bad.json"
            with self.assertRaises(ValueError):
                write_json(path, {"bad": float("nan")})
            self.assertFalse(path.exists())
            path.write_text('{"bad":Infinity}')
            with self.assertRaises(ValueError):
                load_json(path)

    def test_phase_template_must_be_filled_with_integer_frames(self):
        with TemporaryDirectory() as root:
            path = Path(root) / "phases.json"
            write_json(path, {"phases": [{"id": "hold", "start_frame": None, "end_frame": None}]})
            with self.assertRaises(ValueError):
                phases_from_file(path)
            write_json(path, [{"id": "hold", "start_frame": 3, "end_frame": 7}], overwrite=True)
            self.assertEqual(phases_from_file(path)[0]["start_frame"], 3)

    def test_report_cannot_overwrite_json_with_same_named_sidecar(self):
        with TemporaryDirectory() as root:
            for suffix in (".md", ".svg"):
                path = Path(root) / ("report" + suffix)
                with self.assertRaises(ValueError):
                    _save_report(path, {})
                self.assertFalse(path.exists())

    def test_annotate_array_payload_fails_cleanly(self):
        with TemporaryDirectory() as root:
            trace, phases, out = (Path(root) / name for name in ("trace.json", "phases.json", "out.json"))
            write_json(trace, [])
            write_json(phases, [{"id": "hold", "start_frame": 0, "end_frame": 1}])
            with redirect_stderr(StringIO()):
                result = main(["annotate", "--trace", str(trace), "--annotations", str(phases), "--out", str(out)])
            self.assertEqual(result, 1)
            self.assertFalse(out.exists())


class LegacyAdapterTests(unittest.TestCase):
    def original_rows(self):
        path = Path(__file__).with_name("pose33_synthetic.jsonl")
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]

    def invoke(self, root, rows):
        path = Path(root) / "poses.jsonl"
        path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
        action = load_action("bodyweight_squat")
        return import_legacy_jsonl(path, action, view="side", facing="left", visible_side="left", phases=[])

    def test_original_poseframe_presence_null_and_source_ids_preserved(self):
        rows = self.original_rows()
        original_ids = [r["meta"]["frame_id"] for r in rows]
        for row in rows:
            for point in row["landmarks"]:
                if point is not None:
                    point["presence"] = None
        with TemporaryDirectory() as root:
            trace = self.invoke(root, rows)
        validate_trace(trace)
        self.assertEqual([f["frame_id"] for f in trace["frames"]], original_ids)
        self.assertEqual(trace["source"]["original_schema"], "2.0.0")
        self.assertTrue(all("presence" not in p for f in trace["frames"] for p in f["landmarks"] if p is not None))

    def test_legacy_no_person_is_not_recycled_visible_pose(self):
        rows = self.original_rows()
        rows[0]["tracking_status"] = "no_person"
        with TemporaryDirectory() as root:
            trace = self.invoke(root, rows)
        self.assertEqual(trace["frames"][0]["landmarks"], [None] * 33)

    def test_mixed_sessions_and_camera_side_rejected(self):
        for mutate in (lambda rows: rows[1]["meta"].update(session_id="another-session"),
                       lambda rows: rows[0].update(view="right_side")):
            rows = self.original_rows()
            mutate(rows)
            with TemporaryDirectory() as root, self.assertRaises(ValueError):
                self.invoke(root, rows)

    def test_malformed_legacy_landmark_is_valueerror(self):
        rows = self.original_rows()
        rows[0]["landmarks"][23] = []
        with TemporaryDirectory() as root, self.assertRaises(ValueError):
            self.invoke(root, rows)


if __name__ == "__main__":
    unittest.main()
