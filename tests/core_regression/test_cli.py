"""Exercise the actual demo/export/replay boundaries, not just isolated DTOs."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from movesight.coaching._core.__main__ import main
from movesight.coaching._core.config import CoachingConfig, config_from_dict
from movesight.coaching._core.demo import (
    build_stream, execute_stream, experimental_config, replay_stream, run_demo,
)
from movesight.coaching._core.errors import ContractError
from movesight.coaching._core.io import loads


class DeveloperWorkflowTests(unittest.TestCase):
    def test_full_demo_exports_and_replays_same_final_counts(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / "demo"
            first = run_demo(experimental_config(), "all", out)
            second = replay_stream(out/"input_stream.jsonl", Path(temp)/"replay")
            self.assertEqual(first["counts"], second["counts"])
            self.assertEqual(first["rep_results"], second["rep_results"])
            self.assertEqual(first["counts"], {
                "completed_count": 12, "incomplete_count": 0, "aborted_count": 1,
                "pass_count": 4, "fail_count": 6, "unknown_count": 2,
                "not_scored_count": 1, "pending_quality_count": 0})
            self.assertFalse(first["actual_audio_played"])
            self.assertTrue((out/"predictions.csv").is_file())

    def test_safe_demo_has_no_fitness_corrections(self):
        result = execute_stream(build_stream(CoachingConfig(), "all"), fake_delivery=True)
        final = [q for q in result["qualities"] if q.stage == "final"]
        self.assertEqual(sum(q.overall == "unknown" for q in final), 12)
        self.assertEqual(sum(q.overall == "not_scored" for q in final), 1)
        self.assertEqual(result["feedbacks"], [])

    def test_simulated_live_has_fake_voice_receipts_and_replays(self):
        with tempfile.TemporaryDirectory() as temp:
            first = Path(temp)/"fake_live"
            summary = run_demo(experimental_config(), "squat_shallow", first, simulate_live=True)
            acks = [json.loads(line) for line in (first/"feedback_delivery.jsonl").read_text().splitlines()]
            self.assertEqual([a["status"] for a in acks if a["channel"] == "voice"],
                             ["started", "completed"])
            self.assertFalse(summary["actual_audio_played"])
            replay = replay_stream(first/"input_stream.jsonl", Path(temp)/"replay")
            self.assertEqual(replay["counts"], summary["counts"])

    def test_demo_cli_runs_without_installed_camera_or_ui_dependencies(self):
        with tempfile.TemporaryDirectory() as temp, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(["demo", "--scenario", "squat_pass", "--out", temp]), 0)

    def test_existing_run_and_source_trace_are_not_overwritten(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp)
            run_demo(experimental_config(), "squat_pass", out)
            before = (out/"input_stream.jsonl").read_bytes()
            with self.assertRaises(ValueError):
                replay_stream(out/"input_stream.jsonl", out)
            with self.assertRaises(ValueError):
                run_demo(experimental_config(), "squat_pass", out)
            self.assertEqual((out/"input_stream.jsonl").read_bytes(), before)

    def test_json_rejects_ambiguous_keys_and_nonfinite_values(self):
        for text in ('{"x":1,"x":2}', '{"x":NaN}', '{"x":Infinity}'):
            with self.assertRaises(ContractError):
                loads(text)

    def test_config_rejects_typo_and_invalid_unknown_band(self):
        with self.assertRaises(ValueError):
            config_from_dict({"rulez": {}})
        with self.assertRaises(ValueError):
            config_from_dict({"rules": {"squat_depth_pass_max_deg": 140,
                                        "squat_depth_fail_min_deg": 100}})

    def test_trace_can_bind_ds_full_session_hash_without_hashing_wrong_scope(self):
        rows = build_stream(experimental_config(), "squat_pass")
        team_hash = "a" * 64
        rows[0]["session_config_hash"] = team_hash
        for row in rows:
            if row["kind"] == "context":
                row["context"]["config_hash"] = team_hash
            elif row["kind"] == "frame":
                row["pose"]["analysis"]["set_context"]["config_hash"] = team_hash
                row["motion"]["state"]["analysis"]["set_context"]["config_hash"] = team_hash
        result = execute_stream(rows)
        self.assertEqual(result["qualities"][-1].overall, "pass")


if __name__ == "__main__":
    unittest.main()
