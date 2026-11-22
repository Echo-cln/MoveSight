"""Check matched-height motion, complete-source membership, and constrained stereo fits."""

import sys
import unittest
from importlib.util import find_spec
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from c_linked_leg_trajectory import anatomy, lengths, linked_angles, objective
from prepare_c_uncounted_floor import HOME, INDEX, floor
from study_c_floor_equal_height import crossing, equal_height
from study_c_phone_pair_geometry import intrinsic
from study_c_projection_knee_ambiguity import angle, project
from study_c_uncounted_floor import POSES, loaded, panel


class LinkedTrajectories(unittest.TestCase):
    def test_real_trajectory_uses_the_same_held_cameras_and_optical_support(self):
        from study_c_phone_pair_geometry import EVIDENCE, FOCAL_ARCHIVE, LINKED

        old = floor.read(FOCAL_ARCHIVE)
        new = floor.read(EVIDENCE / "capital_phone_pair_linked_legs.json")
        self.assertEqual(new["linked_plan_sha256"], floor.sha256(LINKED))
        self.assertEqual(new["focal_archive_sha256"], floor.sha256(FOCAL_ARCHIVE))
        for first, second in zip(old["rows"], new["rows"], strict=True):
            for field in ("person", "frames", "reference"):
                self.assertEqual(first[field], second[field])
        for p, cam in new["cameras"].items():
            for a, b in zip(old["cameras"][p]["halves"], cam["halves"], strict=True):
                for canvas, fit in b["canvas_pairs"].items():
                    orig = a["canvas_pairs"][canvas]
                    self.assertEqual(fit["qualified"], orig["qualified"])
                    self.assertEqual(fit["focal_factors"], orig["focal_factors"])
                    detail = fit["linked_trajectory"]
                    self.assertLessEqual(
                        detail["accepted_bilateral_frames"], detail["eligible_frames"]
                    )
        self.assertEqual(
            new["tables"]["all_canvases"]["native_reference_active_camera_frames"], 75
        )

    def test_shoulder_height_crossing_has_direction_and_no_extrapolation(self):
        t = np.arange(21) * 50
        y = np.abs(np.arange(21) - 10) * 0.03
        values = np.column_stack((y, y + (t > 500) * 0.02, 2 * y, 3 * y, 0.1 * y))
        features, details = equal_height(t, values, 500)
        self.assertIsNone(details["reason"])
        np.testing.assert_allclose(
            features["dynamic"][12:24].reshape(4, 3), [[0.02, 0, 0]] * 4, atol=1e-12
        )
        for ids, level in (([13, 16], 0.14), ([12, 13], 0.35), ([0, 1], 0.29)):
            v, _ = crossing(ids, t, values, level)
            self.assertIsNone(v)
        short, _ = crossing([12, 13], t, values, 0.075)
        stretched, _ = crossing([12, 13], t * 2, values, 0.075)
        np.testing.assert_array_equal(short, stretched)
        self.assertIsNone(equal_height(t, [None] * len(t), 500)[0])

    def test_all_source_files_and_frozen_observations_remain_paired(self):
        index = floor.read(INDEX)
        files, movies = index["inventory"], index["movies"]
        self.assertEqual(
            (len(files), len({v["sha256"] for v in files.values()}), len(movies)),
            (48, 45, 5),
        )
        self.assertEqual(sum(len(m["shown"]) for m in movies), 846)
        clips, _, persons = panel()
        self.assertEqual(persons, {"a058a82d": "mendeley/14"})
        clips, tracks, actual = loaded(POSES)
        self.assertEqual(actual, persons)
        self.assertEqual(
            (len(tracks["a058a82d"]), len(clips["a058a82d"]["reps"])), (254, 16)
        )
        candidate = floor.read(HOME / "equal_height.json")
        self.assertEqual(len(candidate["rows"]), 16)
        for fold in candidate["folds"].values():
            self.assertNotIn("mendeley/14", fold["people"])
        for task, mode in (("range", "prior"), ("trunk", "held_18")):
            metrics = floor.read(HOME / "results.json")[task][mode]
            self.assertIsNone(metrics["macro_f1"])
            self.assertEqual(metrics["classes"]["fail"]["support"], 0)
            self.assertGreater(metrics["unknown_reference"], 0)

    def test_trajectory_objective_gradient_includes_images_bones_time_and_ankles(self):
        rng = np.random.default_rng(17)
        x = rng.normal(0, 0.3, (4, 6, 3))
        x[:, :, 2] += 4
        k = intrinsic((600, 800))
        cams = [
            k @ np.column_stack((np.eye(3), t)) for t in ([0, 0, 0], [-0.6, 0.05, 0])
        ]
        uv = [project(p, x) + rng.normal(size=(4, 6, 2)) for p in cams]
        args = (uv, cams, [170, 180], np.median(lengths(x), axis=0), {4: x[0, 4]})
        direction = rng.normal(size=x.size)
        direction /= np.linalg.norm(direction)
        eps = 1e-6
        v = x.ravel()
        plus = objective(v + eps * direction, *args)[0]
        minus = objective(v - eps * direction, *args)[0]
        self.assertAlmostEqual(
            (plus - minus) / (2 * eps), objective(v, *args)[1] @ direction, places=5
        )
        self.assertIsNone(anatomy(x)[0])

    @unittest.skipUnless(find_spec("scipy"), "Optional SciPy trajectory optimizer")
    def test_asymmetric_dynamic_skeleton_and_missing_observation(self):
        n = 60
        h = 0.70 + np.sin(np.arange(n) * 0.1) * 0.035
        world = np.zeros((n, 6, 3))
        for side, (x, length) in enumerate(((-0.17, 0.40), (0.17, 0.46))):
            world[:, side] = np.column_stack((np.full(n, x), -h, np.full(n, 5.0)))
            world[:, side + 4] = [x, 0, 5.0]
            world[:, side + 2] = np.column_stack(
                (np.full(n, x), -h / 2, 5 - np.sqrt(length**2 - (h / 2) ** 2))
            )
        k = intrinsic((720, 1080))
        cams = [
            k @ np.column_stack((np.eye(3), t)) for t in ([0, 0, 0], [-0.8, 0.02, 0.1])
        ]
        views = [np.pad(project(c, world), ((0, 0), (6, 0), (0, 0))) for c in cams]
        views[1][47, 8] = np.nan
        train, test = np.arange(30), np.arange(30, n)
        result, detail = linked_angles(*views, train, test, cams, [170, 170])
        expected = angle(world[test, :2], world[test, 2:4], world[test, 4:6])
        keep = test != 47
        self.assertEqual(detail["accepted_bilateral_frames"], 29)
        self.assertEqual(detail["anchored_ankles"], [4, 5])
        self.assertEqual([s["frames"] for s in detail["runs"]], [[30, 46], [48, 59]])
        self.assertTrue(np.isnan(result[~keep]).all())
        self.assertGreater(np.min(np.abs(np.diff(expected, axis=1))), 10)
        np.testing.assert_allclose(result[keep], expected[keep], atol=0.1, rtol=0)
