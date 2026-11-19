"""Guard optical timing, rigid reference geometry and wrist-independent evidence."""

import sys
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))


class CameraReferenceTests(unittest.TestCase):
    def setUp(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("Optional NumPy research dependency")
        self.np = np

    def test_missing_observation_breaks_error_duration_at_120hz(self):
        from study_c_rotation_order import band, load_config

        cfg = load_config(ROOT / "configs/experimental_shoulder_travel.json").rules
        signal = self.np.full(13, 16.0)
        times = self.np.arange(7, 20) * 1000 / 120
        self.assertEqual(band(signal, times, cfg)["sustained_ms"], 100)
        self.assertEqual(band(signal, times, cfg)["verdict"], "fail")
        signal[6] = self.np.nan
        self.assertEqual(band(signal, times, cfg)["verdict"], "unknown")
        with self.assertRaises(ValueError):
            band(signal, times[::-1], cfg)

    def test_pose_confidence_gap_cannot_become_a_small_bilateral_reference(self):
        from study_c_frontal_rgb import load_config, observed_band

        cfg = load_config(ROOT / "configs/experimental_shoulder_travel.json").rules
        values = self.np.zeros(60)
        ts = self.np.rint(self.np.arange(61) * 1000 / 30)
        values[14:24] = self.np.nan
        result = observed_band(values, ts, cfg)
        self.assertGreater(result["coverage"], cfg.min_valid_coverage)
        self.assertEqual(result["verdict"], "unknown")
        values[14:23] = 0
        self.assertEqual(observed_band(values, ts, cfg)["verdict"], "pass")

    def test_leave_one_marker_out_preserves_rigid_motion_and_ignores_missing_target(self):
        from study_c_pelvis_markers import held_marker

        np = self.np
        template = np.array([[0.0, 0.0, 0.1], [0.3, 0.0, 0.1], [0.05, 0.0, -0.1], [0.25, 0.02, -0.1]])
        rotation = np.array([[0.0, -1.0, 0.0], [1.0, 0.0, 0.0], [0.0, 0.0, 1.0]])
        frames = np.stack([template, template @ rotation + [1.0, -0.1, 0.2]])
        for j in range(4):
            missing = frames.copy()
            missing[:, j] = np.nan
            np.testing.assert_allclose(held_marker(template, missing, j), frames[:, j], atol=1.0e-12)
        flat = np.arange(12, dtype=float).reshape(4, 3)
        self.assertTrue(np.isnan(held_marker(flat, frames, 0)).all())

    def test_portable_camera_replay_reproduces_all_optical_cohorts(self):
        from study_c_frontal_rgb import EVIDENCE, read, score

        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "result.json"
            score(EVIDENCE / "frontal_poses.jsonl.gz", EVIDENCE / "frontal_optical.jsonl.gz", path)
            actual, expected = read(path), read(EVIDENCE / "frontal_results.json")
            for trial, reference in zip(actual["rows"], expected["rows"], strict=True):
                metrics = trial["current_xy"].pop("metrics")
                target = reference["current_xy"].pop("metrics")
                self.assertEqual(metrics.keys(), target.keys())
                for name, value in metrics.items():
                    self.assertAlmostEqual(value, target[name], delta=1.0e-10, msg=name)
            self.assertEqual(actual, expected)

    def test_one_cycle_clock_alias_is_rejected_even_with_perfect_correlation(self):
        try:
            import scipy.signal  # noqa: F401
        except ImportError:
            self.skipTest("Optional SciPy clock-comparison dependency")
        from study_c_dual_squat import align

        t = self.np.arange(900)
        periodic = 1.0 + 0.22 * self.np.cos(2 * self.np.pi * t / 75)
        check, _, _, _ = align(periodic, periodic)
        self.assertGreater(check["correlation"], 0.99)
        self.assertFalse(check["accepted"])
        self.assertLess(check["margin"], 0.05)


class WristEvidenceTests(unittest.TestCase):
    def test_fixed_plank_or_a_view_change_cannot_trigger_shallow_fallback(self):
        import study_c_late_floor as late
        from study_c_side_pushups import CHECKS, SetContext, rep_inputs
        from study_c_upper_arm import upper_arm

        labels, sources = late.locked_inputs(late.LABELS, late.SOURCES)
        frames = late.load_poses(late.EVIDENCE / "floor_poses.jsonl.gz", labels, sources)
        cfg = late.load_config(late.CONFIG)
        key = "b0cb41b2"
        clip = labels[key]
        rep = clip["reps"][0]
        ctx = SetContext(
            key, "set", 1, "pushup", "manual", "pushup_side_v1", CHECKS, cfg.digest(), "offline"
        )
        _, pairs, _ = rep_inputs(frames[key], clip, rep["first"], rep["last"], ctx, cfg, 1)
        self.assertEqual(upper_arm(pairs, cfg.rules)["status"], "candidate_shallow")
        frozen = [(replace(p, landmarks=pairs[0][0].landmarks), m) for p, m in pairs]
        self.assertNotEqual(upper_arm(frozen, cfg.rules)["status"], "candidate_shallow")
        p, m = pairs[-1]
        self.assertNotEqual(
            upper_arm([*pairs[:-1], (replace(p, view="front"), m)], cfg.rules)["status"],
            "candidate_shallow",
        )

    def test_unlabelled_wrist_screen_cannot_overlap_the_scored_source_cycle(self):
        from review_c_wrist_windows import EVIDENCE, score
        from study_c_side_pushups import read, write_json

        manifest = read(EVIDENCE / "wrist_review_labels.json")
        original = manifest["reps"][-1]
        manifest["reps"].append(dict(original, first=183, bottom=198, last=218))
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "wrong.json"
            write_json(path, manifest)
            with self.assertRaises(ValueError):
                score(path)
