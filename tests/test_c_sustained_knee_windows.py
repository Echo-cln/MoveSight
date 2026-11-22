"""Regression checks for signed 100-ms windows and partial independent squat references."""

import sys
import unittest
from importlib.util import find_spec
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from confirm_c_knee_opposite_sides import align_heights, consistent_mask
from confirm_c_sumedipose_pilot import complete_records
from fetch_c_sumedipose_frontal import real_grid
from screen_c_sumedipose_motion_phase import motion_phase
from study_c_knee_frontal_motion_gate import phase_slice
from study_c_knee_new_front_training import standing_reference
from study_c_knee_normal_window_loss import camera_windows, disposition, objective


class NormalWindowStudyTests(unittest.TestCase):
    def test_standing_reference_preserves_mirror_and_requires_four_observed_standing_frames(
        self,
    ):
        x = np.ones((24, 50))
        x[5:19, 0] = 4
        x[5:19, -1] = 0.6
        x[11] = np.nan
        centered = standing_reference(x)
        self.assertEqual(centered[0, 0], 0)
        self.assertEqual(centered[9, 0], 3)
        np.testing.assert_allclose(centered[:, 10:20], centered[:, :10] * x[:, 40:])
        np.testing.assert_allclose(centered[:, 20:], x[:, 20:])
        mir = np.r_[-np.ones(40), np.ones(10)]
        np.testing.assert_allclose(standing_reference(x * mir), centered * mir)
        x[3:] = np.nan
        self.assertTrue(np.isnan(standing_reference(x)).all())

    def test_independent_height_alignment_recovers_a_clock_and_rejects_flat_motion(
        self,
    ):
        frame = np.arange(260)
        height = np.sin(frame * 0.06) + 0.33 * np.cos(frame * 0.13 + 0.8)
        index = np.rint(np.arange(66) * 100 / 30).astype(int)
        recovered, quality = align_heights(height[index + 7], height)
        np.testing.assert_array_equal(recovered, index)
        self.assertTrue(quality["accepted"])
        self.assertEqual(quality["best_lag_100hz"], 7)
        self.assertIn(7, quality["candidate_lags_100hz"])
        coverage = quality["coverage_at_all_lags"]
        self.assertEqual(len(coverage["paired_samples"]), 101)
        self.assertEqual(coverage["paired_samples"][57], len(index))
        self.assertEqual(coverage["camera_fraction"][57], 1)
        _, flat = align_heights(np.ones(66), height)
        self.assertFalse(flat["accepted"])

    def test_clock_uncertainty_requires_the_same_observed_side_at_all_offsets(self):
        time = np.arange(6)
        label = np.array([-1, -1, -1, 1, 1, 1])
        query = {"accepted": True, "candidate_lags_100hz": [-1, 1]}
        np.testing.assert_array_equal(
            consistent_mask(time, query, label), [0, -1, 0, 0, 1, 0]
        )
        np.testing.assert_array_equal(
            consistent_mask(time, {**query, "accepted": False}, label), np.zeros(6)
        )

    def test_unseen_frames_break_support_and_reflection_reverses_the_two_scores(self):
        t = np.rint(np.arange(11) * 1000 / 30).astype(int)
        x = np.broadcast_to(np.arange(11)[:, None], (11, 50)).astype(float).copy()
        original = camera_windows(x, t)
        self.assertTrue(original["complete"])
        reflected = x.copy()
        reflected[:, :40] *= -1
        np.testing.assert_allclose(
            camera_windows(reflected, t)["features"], original["features"][:, ::-1]
        )
        x[4] = np.nan
        missing = camera_windows(x, t)
        self.assertTrue(missing["enough"])
        self.assertFalse(missing["complete"])
        self.assertFalse(any(a <= 4 <= b for a, b in missing["bounds"]))
        self.assertEqual(
            disposition(missing, np.zeros((len(missing["bounds"]), 2)), 0)["decision"],
            "unknown",
        )

    def test_frame_recovery_uses_unique_originals_and_preserves_boundaries(self):
        actual = np.array([False, True, False, True, False, False, True])
        self.assertEqual(
            real_grid(0, 6, actual, False), {0: None, 2: None, 4: None, 6: 6}
        )
        self.assertEqual(real_grid(0, 6, actual, True), {0: 1, 2: 3, 4: None, 6: 6})
        self.assertEqual(real_grid(2, 5, actual, True), {2: 3, 4: None})

    def test_loaded_phase_excludes_setup_and_obscured_phase_boundaries(self):
        h = np.array([100.0, 100, 99, 95, 88, 77, 60, 76, 82, 88, 95, 100, 100])
        t = np.rint(np.arange(len(h)) * 1000 / 30).astype(int)
        feet = np.zeros((len(h), 2))
        feet[:2, 1] = 120
        self.assertEqual(
            motion_phase(h, feet, np.zeros(2), 100, 0, 6, 12), ([4, 9], True)
        )
        feet[6, 0] = 61
        self.assertEqual(
            motion_phase(h, feet, np.zeros(2), 100, 0, 6, 12), ([4, 9], False)
        )
        self.assertEqual(phase_slice(h[:, None], t), slice(4, 10))
        h[5] = np.nan
        self.assertIsNone(phase_slice(h[:, None], t))

    def test_anatomical_conflicts_and_sustained_source_intervals(self):
        t = np.array([0, 33, 67, 100, 133, 167, 200])
        cam = camera_windows(np.ones((len(t), 50)), t)
        np.testing.assert_array_equal(cam["bounds"], [[0, 3], [1, 4], [2, 5], [3, 6]])
        both = np.array([[0, 3], [0, 3], [-3, -2], [3, 0]], dtype=float)
        self.assertEqual(disposition(cam, both, 1)["decision"], "unknown")
        both[-1] = [-2, -3]
        self.assertEqual(
            disposition(cam, both, 1)["windows_ms"],
            [{"ms": [0, 100, 133], "more_flexed": "right"}],
        )
        both[0] = [3, 3]
        self.assertEqual(disposition(cam, both, 1)["decision"], "unknown")
        self.assertEqual(disposition(cam, both, 3)["decision"], "pass")

    @unittest.skipUnless(
        find_spec("scipy"), "SciPy is required for the offline fitting loss"
    )
    def test_gradient_matches_finite_differences_with_unequal_normal_cycle_sizes(self):
        rng = np.random.default_rng(11)
        train = (
            rng.normal(size=(6, 3)),
            rng.normal(size=(6, 3)),
            np.repeat(1 / 6, 6),
            rng.normal(size=(9, 3)),
            np.array([2, 7]),
            np.array([0.4, 0.6]),
        )
        theta = np.array([0.7, -1.2, 0.2, -0.1])
        for mode in ("whole_normal", "mean_normal"):
            _, grad = objective(theta, train, mode)
            delta = np.eye(4) * 1e-5
            estimate = [
                (
                    objective(theta + d, train, mode)[0]
                    - objective(theta - d, train, mode)[0]
                )
                / 2e-5
                for d in delta
            ]
            np.testing.assert_allclose(grad, estimate, atol=1e-8)

    def test_truncated_world_source_keeps_only_complete_consecutive_frames(self):
        one = b'{"frame_num":0,"point_ids":["LHJC"],"xyz":[[1,2,3]]}'
        two = one.replace(b":0", b":1", 1)
        data = b"[" + one + b", " + two
        self.assertEqual(len(complete_records(data[:-5])), 1)
        self.assertEqual(len(complete_records(data + b"]")), 2)
        with self.assertRaises(ValueError):
            complete_records(b"[" + two + b"]")
