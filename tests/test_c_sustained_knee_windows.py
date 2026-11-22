"""Regression checks for signed 100-ms windows and partial independent squat references."""

import sys
import unittest
from importlib.util import find_spec
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from confirm_c_sumedipose_pilot import complete_records
from study_c_knee_normal_window_loss import camera_windows, disposition, objective


class NormalWindowStudyTests(unittest.TestCase):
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
