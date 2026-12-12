"""Local frame export must not guess a source, a frame or a time."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from movesight.handoff.catalog import load_action
from movesight.handoff.fixtures42 import make_trace
from movesight.handoff.io import file_hash, load_json
from movesight.handoff.replay import export_pairs
from movesight.handoff.workflow import compare_inputs


class ReplayTests(unittest.TestCase):
    def test_source_hash_before_decode_and_no_output_for_invalid_input(self):
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            video, other = folder / "test.mp4", folder / "other.mp4"
            video.write_bytes(b"source")
            other.write_bytes(b"other")
            key = "bodyweight_squat"
            trace = make_trace(key)
            trace["source"] = {"kind":"video", "sha256":file_hash(video)}
            report = compare_inputs(load_action(key), trace, trace)[0]
            with patch("movesight.handoff.replay._decode_selected") as decoder:
                for wrong in ((other, video), (video, other)):
                    with self.assertRaises(ValueError):
                        export_pairs(report, *wrong, folder / "wrong")
                self.assertFalse((folder / "wrong").exists())
                decoder.assert_not_called()
                export_pairs(report, video, video, folder / "ok")
                self.assertEqual(decoder.call_count, 2)
                row, = load_json(folder / "ok/index.json")["pairs"]
                self.assertEqual(row["user"]["frame_id"], row["reference"]["frame_id"])
                self.assertIn("容差内", row["metric"])
                with self.assertRaises(FileExistsError):
                    export_pairs(report, video, video, folder / "ok")

    def test_missing_motion_cannot_generate_replay(self):
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            video = folder / "test.mp4"
            video.write_bytes(b"source")
            key = "bodyweight_squat"
            trace = dict(make_trace(key), phases=[], frames=[])
            trace["source"] = {"kind":"video", "sha256":file_hash(video)}
            report = compare_inputs(load_action(key), trace, trace, auto_phases=True)[0]
            with self.assertRaisesRegex(ValueError, "No fully compared"):
                export_pairs(report, video, video, folder / "result")
            self.assertFalse((folder / "result").exists())
