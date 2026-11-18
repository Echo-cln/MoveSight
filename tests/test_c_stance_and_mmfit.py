"""Regression checks for partial ankle tracking and cropped-window source times."""

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from study_c_mmfit_floor import EVIDENCE, locked_windows, timestamp


class FloorWindowTests(unittest.TestCase):
    def test_public_requests_use_source_frames_and_keep_uncertain_support_separate(self):
        _, windows = locked_windows()
        cues = json.loads((EVIDENCE / "mmfit_cues.json").read_text(encoding="utf8"))
        for item in cues["windows"]:
            _, source, clip, window, _ = windows[item["window"]]
            self.assertEqual(clip["status"], item["stratum"])
            for group in item["groups"]:
                for event in group["issued"]:
                    r = window["reps"][event["rep"] - 1]
                    self.assertEqual(r["first"], event["rep_source_first"])
                    self.assertLessEqual(r["first"], event["source_frame"])
                    self.assertLessEqual(event["source_frame"], r["last"] + 1)
                    self.assertEqual(timestamp(source, event["source_frame"]), event["t_ms"])
        labels = json.loads((EVIDENCE / "mmfit_results.json").read_text(encoding="utf8"))
        self.assertNotIn(6, labels["primary"]["person_groups"])
        self.assertIn(6, labels["diagnostic"]["person_groups"])

    def test_timestamp_includes_the_video_stream_origin(self):
        source = {"start_pts": 1500, "time_base": "1/3000", "rate": "30"}
        self.assertEqual(timestamp(source, 2), 567)


class StandingReferenceTests(unittest.TestCase):
    def test_missing_ankle_interrupts_contact_without_nonfinite_percentile(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("NumPy is needed for the optical research comparison")
        from study_c_stance_reference import stance_reference

        from movesight.coaching.config import load_config

        rules = load_config(ROOT / "configs/experimental_shoulder_travel.json").rules
        xy = np.tile(
            [[[0.0, 0.0], [50.0, 0.0], [0.0, 40.0], [50.0, 40.0], [0.0, 80.0], [50.0, 80.0]]], (40, 1, 1)
        )
        xy[12:19, 4] = np.nan
        _, detail = stance_reference(xy, rules)
        self.assertEqual(detail["foot_motion_p90_ratio"], 0.0)
        self.assertEqual(detail["frames_with_both_feet_near_anchor"], 33)
        self.assertGreater(detail["maximum_unconfirmed_gap_ms"], 100)
        self.assertFalse(detail["contact_supported"])
        self.assertIsNone(stance_reference(xy[:3], rules)[0])
