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
from study_c_frontal_context import exchange, mean_difference, pose_features
from study_c_projection_knee_ambiguity import angle, fit_camera, intersections, project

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
