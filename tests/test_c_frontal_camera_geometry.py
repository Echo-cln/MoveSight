"""Camera/inverse geometry and integrity of the signed knee research panels."""

import hashlib
import json
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from study_c_ankle_grounded_knees import (
    body_lengths,
    camera_rays,
    chord_changes,
    inverse,
)
from study_c_capital_upper_calibration import residuals
from study_c_endpoint_knees import endpoint_angles
from study_c_frontal_context import exchange, mean_difference, pose_features
from study_c_projection_knee_ambiguity import angle, fit_camera, intersections, project
from study_c_scan_endpoint_transfer import learned_estimates, training_targets
from study_c_scan_endpoint_transfer import residuals as native_endpoint_residuals
from study_c_single_view_endpoint_depth import (
    backproject_depth,
    depth_coordinates,
    pelvis_depth_ratio,
    projected_controls,
)

EVIDENCE = ROOT / "docs/C/evidence/effectiveness"


class FrontalCameraGeometry(unittest.TestCase):
    def test_upper_body_correspondences_recover_held_out_perspective(self):
        rng = np.random.default_rng(42)
        points = rng.uniform(-1, 1, (80, 3))
        points[:, 2] += 4
        matrix = np.array([[850, 0, 300, 20], [0, 850, 210, 17], [0, 0, 1, 0.12]])
        uv = project(matrix, points)
        fitted = fit_camera(points[:60], uv[:60])
        np.testing.assert_allclose(project(fitted, points[60:]), uv[60:], atol=1e-8)
        with self.assertRaises(ValueError):
            fit_camera(np.column_stack((points[:60, :2], np.ones(60))), uv[:60])

    def test_ray_sphere_solutions_have_identical_pixels_and_bone_length(self):
        p = np.array([[1000.0, 0, 0, 0], [0, 1000, 0, 0], [0, 0, 1, 0]])
        center, rays = camera_rays(p, np.array([[[80.0, 40.0]]]))
        parent = np.array([[0.12, 0.08, 3.0]])
        solutions = intersections(center, rays[:, 0], parent, np.array([0.42]))
        self.assertGreater(np.linalg.norm(solutions[:, 0] - solutions[:, 1]), 0.5)
        np.testing.assert_allclose(
            project(p, solutions), np.array([[[80.0, 40.0], [80.0, 40.0]]])
        )
        np.testing.assert_allclose(
            np.linalg.norm(solutions - parent[:, None], axis=2), 0.42
        )
        no_solution = intersections(
            center, rays[:, 0], np.array([[10.0, 2.0, 3.0]]), np.array([0.1])
        )
        self.assertTrue(np.isnan(no_solution).all())

    def test_grounded_inverse_recovers_front_knee_and_posterior_hip(self):
        ankle = np.array([[0.18, 0.75, 2.8], [-0.18, 0.75, 2.8]])
        knee = np.array([[0.18, 0.40, 2.45], [-0.18, 0.38, 2.51]])
        hip = np.array([[0.18, 0, 2.90], [-0.18, 0, 2.90]])
        whole = np.concatenate((hip, knee, ankle))[None]
        p = np.array([[600.0, 0, 320, 0], [0, 600, 240, 0], [0, 0, 1, 0]])
        center, rays = camera_rays(p, project(p, whole))
        actual = inverse(center, rays, ankle[None], *body_lengths(whole))
        np.testing.assert_allclose(actual[0], angle(hip, knee, ankle), atol=1e-8)

    def test_chord_returns_millimetre_difference_at_signed_gate(self):
        def leg(interior, x):
            phi = np.deg2rad(interior)
            return np.array(
                [
                    [x, 400.0, 0.0],
                    [x, 0.0, 0.0],
                    [x, 400 * np.cos(phi), 400 * np.sin(phi)],
                ]
            )

        xyz = np.stack((leg(160.0, 0.0), leg(135.0, 300.0)), axis=1).reshape(1, 6, 3)
        changed = chord_changes(xyz, np.array([1]), 8)[0]

        def length(theta):
            return 800 * np.sin(np.deg2rad(theta / 2))

        np.testing.assert_allclose(
            changed, [length(160) - length(143), length(152) - length(135)]
        )
        self.assertEqual(len(chord_changes(xyz, np.zeros(1), 8)), 0)

    def test_shoulder_and_foot_features_exchange_anatomical_sides(self):
        pts = np.array(
            [
                [120, 45],
                [80, 48],
                [121, 90],
                [78, 96],
                [130, 140],
                [70, 143],
                [130, 13],
                [70, 10],
                [129, 142],
                [69, 145],
                [135, 141],
                [72, 144],
            ],
            float,
        )
        xy = np.tile(pts, (15, 1, 1))
        z = np.tile(np.arange(12, dtype=float), (15, 1))
        indices = np.arange(12).reshape(6, 2)[:, ::-1].ravel()
        valid = np.ones_like(z, dtype=bool)
        before = pose_features(xy, valid, z)
        after = pose_features(xy[:, indices], valid[:, indices], z[:, indices])
        for method, features in before.items():
            np.testing.assert_allclose(after[method], features[:, ::-1])
            np.testing.assert_allclose(
                mean_difference(after[method]), exchange(mean_difference(features))
            )

    def test_calibration_gate_uses_unrounded_errors_and_observed_fraction(self):
        xy = np.zeros((10, 2, 2))
        proj = xy.copy()
        proj[:, :, 0] = 5.0001
        self.assertFalse(residuals(xy, proj, 100.0)["passed"])
        proj[:, :, 0] = 2
        self.assertTrue(residuals(xy, proj, 100.0)["passed"])
        proj[:3] = np.nan
        self.assertFalse(residuals(xy, proj, 100.0)["passed"])
        self.assertFalse(residuals(xy[:0], proj[:0], 100.0)["passed"])

    def test_published_evidence_is_complete_and_oracle_stays_separate(self):
        for study in (
            "frontal_ray_ambiguity",
            "frontal_context_real",
            "frontal_context_ideal",
            "ankle_grounded_knees",
            "frontal_joint_error_budget",
            "capital_upper_calibration",
        ):
            folder = EVIDENCE / study
            summary = json.loads((folder / "summary.json").read_bytes())
            key = "rows_sha256" if "rows_sha256" in summary else "repetitions_sha256"
            self.assertEqual(
                hashlib.sha256((folder / "repetitions.jsonl").read_bytes()).hexdigest(),
                summary[key],
            )
        s = json.loads((EVIDENCE / "ankle_grounded_knees/summary.json").read_bytes())[
            "tables"
        ]
        self.assertEqual(
            s["REHAB24_ideal"]["exact_ankles_and_lengths"]["same_side_frames"], 80
        )
        self.assertEqual(
            s["REHAB24_rgb"]["exact_ankles_and_lengths"]["same_side_frames"], 0
        )
        self.assertEqual(
            s["Capital_phone"]["compatible_size_consensus"]["metrics"]["wrong_pass"], 2
        )
        r = json.loads((EVIDENCE / "frontal_ray_ambiguity/summary.json").read_bytes())[
            "panels"
        ]["available_rgb"]["fail"]
        self.assertEqual(r["unconstrained"]["with_opposite_verdict_run"], 7)
        self.assertEqual(r["ankle_position"]["with_feasible_reference_run"], 7)
        self.assertEqual(r["ankle_position"]["with_opposite_verdict_run"], 0)

    def test_endpoint_cosine_rejects_nonphysical_and_unobserved_chords(self):
        angles, impossible = endpoint_angles(
            np.array([5.0, 9.0, np.nan, np.inf, 5.0]),
            np.array([3.0, 3.0, 3.0, 3.0, -3.0]),
            np.full(5, 4.0),
        )
        self.assertAlmostEqual(angles[0], 90)
        self.assertTrue(np.isnan(angles[1:]).all())
        np.testing.assert_equal(impossible, [False, True, False, False, False])

    def test_metric_camera_depth_recovers_each_endpoint_on_its_ray(self):
        p = np.array(
            [[920.0, 0.0, 410.0, 5.0], [0.0, 920.0, 290.0, 12.0], [0.0, 0.0, 1.0, 0.17]]
        )
        xyz = np.array(
            [
                [
                    [-0.15, 0.20, 3.1],
                    [0.18, 0.22, 2.9],
                    [-0.16, 0.45, 2.8],
                    [0.20, 0.44, 2.76],
                    [-0.18, 0.77, 3.0],
                    [0.22, 0.78, 3.05],
                ]
            ]
        )
        image = project(p, xyz)
        np.testing.assert_allclose(
            backproject_depth(4 * p, image, depth_coordinates(4 * p, xyz)),
            xyz,
            atol=1e-12,
        )
        measured, impossible = projected_controls(p, image, xyz, False)
        np.testing.assert_allclose(
            measured, angle(xyz[:, :2], xyz[:, 2:4], xyz[:, 4:]), atol=1e-9
        )
        self.assertFalse(impossible.any())

    def test_width_depth_ratio_needs_standing_observations(self):
        xy = np.zeros((12, 6, 2))
        xy[:, 1, 0] = 50
        xy[:, 4:, 1] = 100
        xy[8:, 1, 0] = 100
        xy[8:, 4:, 1] = 40
        np.testing.assert_allclose(pelvis_depth_ratio(xy), [1] * 8 + [0.5] * 4)
        xy[:10] = np.nan
        self.assertTrue(np.isnan(pelvis_depth_ratio(xy)).all())

    def test_scan_calibration_quantities_reconstruct_both_reference_angles(self):
        source = np.array(
            [
                [-0.16, 0, 3.1],
                [0.17, 0.02, 2.95],
                [-0.17, 0.35, 2.85],
                [0.18, 0.34, 2.80],
                [-0.2, 0.75, 3.0],
                [0.19, 0.76, 3.05],
            ]
        )
        xyz = np.tile(source[None], (30, 1, 1))
        xyz[:, 2:4, 2] -= 0.03 * np.sin(np.linspace(0, np.pi, 30))[:, None]
        p = np.array(
            [[1200.0, 0.0, 500.0, 0.0], [0.0, 1200.0, 500.0, 0.0], [0.0, 0.0, 1.0, 0.0]]
        )
        xyz_px = project(p, xyz)
        observed = xyz_px + np.array(
            [[11, -7], [-13, 6], [1, 1], [5, 4], [-4, 5], [6, 3]]
        )
        targets = training_targets(p, observed, xyz, (1000, 1000))
        corrected, methods = learned_estimates(observed, (1000, 1000), targets)
        ends = [0, 1, 4, 5]
        np.testing.assert_allclose(corrected[:, ends], xyz_px[:, ends], atol=1e-10)
        angles, impossible = methods["full"]
        np.testing.assert_allclose(
            angles, angle(xyz[:, :2], xyz[:, 2:4], xyz[:, 4:]), atol=1e-9
        )
        self.assertFalse(impossible.any())
        missing = observed.copy()
        missing[5, 4] = np.nan
        _, masked = learned_estimates(missing, (1000, 1000), targets)
        self.assertTrue(np.isnan(masked["full"][0][5, 0]))

    def test_rendered_endpoint_errors_are_in_each_original_frame_pixels(self):
        raw = np.zeros((3, 6, 2))
        expected = raw.copy()
        expected[:, :, 1] = 10
        errors = native_endpoint_residuals(
            raw, expected, np.array([True, False, True]), np.array([0.3, 0.5, 0.4])
        )
        np.testing.assert_allclose(errors["hip"], [3, 3, 4, 4])
        np.testing.assert_allclose(errors["ankle"], [3, 3, 4, 4])

    def test_endpoint_panels_preserve_people_and_separate_optical_diagnostics(self):
        def evidence(folder):
            path = EVIDENCE / folder
            summary = json.loads((path / "summary.json").read_bytes())
            self.assertEqual(
                hashlib.sha256((path / "repetitions.jsonl").read_bytes()).hexdigest(),
                summary["repetitions_sha256"],
            )
            return summary

        single = evidence("single_view_endpoint_depth")
        self.assertEqual(
            single["training_repetitions"],
            {"ideal": 98, "mixed_real": 31, "mixed_unique": 98},
        )
        for key, counts in single["fit_leg_frames_by_person"].items():
            self.assertNotIn(key.split("/", 1)[1], counts)
        self.assertEqual(
            single["tables"]["REHAB24"]["optical_individual_depths/replace_both"][
                "same_side_frames"
            ],
            80,
        )
        transferred = evidence("scan_endpoint_transfer")
        self.assertEqual(len(transferred["source_scans"]), 16)
        self.assertNotIn("001", transferred["fit_leg_frames_by_person"]["bell/001"])
        self.assertEqual(
            transferred["tables"]["Capital"]["bell/full"]["metrics"]["known_reference"],
            28,
        )
        self.assertEqual(
            transferred["tables"]["REHAB24"]["bell/full"]["metrics"]["known_reference"],
            19,
        )
