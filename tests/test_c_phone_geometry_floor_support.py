"""Check metric camera arithmetic, temporal abstentions and held-person pose evidence."""

import sys
import unittest
from importlib.util import find_spec
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from capture_c_floor_support_chain import read_tracks
from study_c_external_floor_panels import EVIDENCE, floor, other_control_threshold
from study_c_floor_posture_agreement import agreed, ceiling, decision
from study_c_floor_support_chain import posture, trajectory
from study_c_phone_pair_geometry import (
    ALIGNMENT,
    ESSENTIAL,
    PLAN,
    REFIT,
    RULES,
    fit_epipolar,
    fit_metric,
    intrinsic,
    measure_angles,
    reconstructed,
    strict_consensus,
    synchronize,
    training_pairs,
)
from study_c_projection_knee_ambiguity import angle, project


class PhoneGeometryAndFloorSupport(unittest.TestCase):
    def test_agreement_keeps_unobserved_and_conflicting_inputs_separate_from_oracle(
        self,
    ):
        self.assertEqual(agreed("fail", True, ["sag", "pike"]), "unknown")
        self.assertEqual(agreed("fail", False, ["sag"]), "unknown")
        self.assertEqual(agreed("fail", True, ["unknown"]), "unknown")
        self.assertEqual(agreed("fail", True, ["pike", "pike"]), "pike")
        self.assertEqual(agreed("pass", True, ["straight"]), "straight")
        self.assertEqual(decision("fail", "straight", True), "fail")
        self.assertEqual(decision("fail", "straight", False), "pass")
        self.assertEqual(ceiling("pass", ["pike"], "pass", False), "pass")
        self.assertEqual(ceiling("pass", ["pike"], "unknown", False), "pass")
        self.assertEqual(ceiling("unknown", ["pike", "unknown"], "fail", True), "fail")
        pooled = floor.read(EVIDENCE / "floor_posture_agreement.json")["panels"]["all"]
        for name, result in pooled.items():
            if "frozen" in result:
                actual = result["frozen"]["macro_f1"]
                upper = result["oracle_ceiling"]["macro_f1"]
                overall = pooled["union_ceiling/" + name.rsplit("/", 1)[1]]["macro_f1"]
                self.assertLessEqual(actual, upper)
                self.assertLessEqual(upper, overall)

    def test_each_phone_comparison_preserves_native_optical_references_and_qualifications(
        self,
    ):
        sources = {
            "geometry": {},
            "bypass": {"alignment_plan_sha256": ALIGNMENT},
            "alignment": {"alignment_plan_sha256": ALIGNMENT},
            "metric_fixed": {"metric_plan_sha256": ESSENTIAL},
            "metric_focal": {"metric_plan_sha256": ESSENTIAL},
            "metric_fixed_refit": {
                "metric_plan_sha256": ESSENTIAL,
                "refit_plan_sha256": REFIT,
            },
            "metric_focal_refit": {
                "metric_plan_sha256": ESSENTIAL,
                "refit_plan_sha256": REFIT,
            },
        }
        refs = None
        for label, plans in sources.items():
            report = floor.read(EVIDENCE / f"capital_phone_pair_{label}.json")
            for key, path in {"plan_sha256": PLAN, **plans}.items():
                self.assertEqual(report[key], floor.sha256(path))
            current = sorted(
                (r["person"], *r["frames"], r["reference"]) for r in report["rows"]
            )
            if refs is None:
                refs = current
            self.assertEqual(current, refs)
            self.assertEqual(
                (len(set(current)), set(report["cameras"])),
                (38, {"02", "04", "08", "10"}),
            )
            records = [
                m
                for p in report["cameras"].values()
                for half in p["halves"]
                for m in half["canvas_pairs"].values()
            ]
            self.assertEqual(len(records), 88)
            for m in records:
                self.assertLessEqual(
                    m["accepted_bilateral_angles"], min(m["accepted_leg_angles"])
                )
                if m["qualified"]:
                    self.assertTrue(
                        all(
                            x >= 10 and y * 4 >= 3 * x
                            for x, y in zip(
                                m["visible_test_knees"],
                                m["accepted_test_knees"],
                                strict=True,
                            )
                        )
                    )
            strict = report["tables"]["all_canvases"]
            self.assertEqual(
                (
                    strict["known_reference"],
                    strict["unknown_reference"],
                    strict["native_reference_active_camera_frames"],
                ),
                (31, 7, 75),
            )

    @unittest.skipUnless(
        find_spec("cv2") and find_spec("scipy"),
        "Optional OpenCV and SciPy research tools",
    )
    def test_two_pinhole_cameras_recover_unseen_bilateral_angles_without_fitting_knees(
        self,
    ):
        rng = np.random.default_rng(19)
        size = (1080, 1920)
        k = intrinsic(size)
        c, s = np.cos(np.radians(15)), np.sin(np.radians(15))
        rot = np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
        front_camera = k @ np.column_stack((np.eye(3), np.zeros(3)))
        side_camera = k @ np.column_stack((rot, [-1.1, 0.16, 0.28]))
        world = rng.uniform(-0.35, 0.35, (80, 12, 3))
        world[:, :, 2] += 6.0
        world[:, 6:8, 1] -= 0.5
        world[:, 10:12, 1] += 0.55
        world[:, 8:10, 2] -= 0.2
        front, side = (project(p, world) for p in (front_camera, side_camera))
        train, test = slice(None, 40), slice(40, None)
        truth = angle(world[test, 6:8], world[test, 8:10], world[test, 10:12])
        pairs = training_pairs(front[train], side[train])
        disturbed = front[train].copy()
        disturbed[:, 8:10] = np.nan
        substituted = training_pairs(disturbed, side[train])
        self.assertEqual(pairs[2], substituted[2])
        for observed, altered in zip(pairs[:2], substituted[:2], strict=True):
            np.testing.assert_array_equal(observed, altered)

        matrix, info = fit_epipolar(front[train], side[train])
        scales = info["leg_scale_px"]
        pixel_result = reconstructed(
            front[test], side[test], matrix, scales, (size, size)
        )
        cameras, count, _ = fit_metric(pairs, (size, size), (1.2, 1.2), refine=True)
        metric_result = measure_angles(front[test], side[test], cameras, count, scales)
        for measured, checks in (pixel_result, metric_result):
            self.assertTrue(checks["qualified"])
            self.assertEqual(checks["accepted_bilateral_angles"], 40)
            np.testing.assert_allclose(measured, truth, rtol=0, atol=0.05)

    def test_phone_offsets_have_no_wrap_and_conflicting_signed_windows_abstain(self):
        stream = np.arange(6.0)[:, None, None]
        np.testing.assert_equal(
            synchronize(stream, stream, 1, 0).ravel(), [1, 2, 3, 4, 5, np.nan]
        )
        np.testing.assert_equal(
            synchronize(stream, stream, 0, 1).ravel(), [np.nan, 0, 1, 2, 3, 4]
        )
        t = np.arange(7) * 50
        rules = floor.load_config(RULES).rules
        a = {
            "decision": "fail",
            "windows_ms": [{"ms": [0, 50, 150], "more_flexed": "right"}],
        }
        b = {
            "decision": "fail",
            "windows_ms": [{"ms": [0, 50, 150], "more_flexed": "left"}],
        }
        for votes in (
            (a, b),
            (a, {"decision": "unknown", "windows_ms": a["windows_ms"]}),
        ):
            result = strict_consensus(votes, t, np.ones(len(t)), rules)
            self.assertEqual(
                (result["decision"], result["windows_ms"], result["same_side_frames"]),
                ("unknown", [], 0),
            )

    def test_support_coordinates_are_reflection_scale_and_translation_invariant(self):
        points = {
            j: [x, y, 1.0, 1.0]
            for j, (x, y) in {
                15: (0.20, 0.80),
                31: (0.80, 0.80),
                11: (0.25, 0.50),
                23: (0.48, 0.56),
                25: (0.63, 0.66),
                27: (0.75, 0.76),
            }.items()
        }
        for extended, count in ((True, 9), (False, 5)):
            expected = posture(points, 0, (1000, 600), extended)
            self.assertEqual(len(expected), count)
            mirrored = {j: [1 - p[0], p[1], *p[2:]] for j, p in points.items()}
            shifted = {j: [p[0] + 0.04, p[1] - 0.06, *p[2:]] for j, p in points.items()}
            for variant, size in ((mirrored, (1000, 600)), (shifted, (1500, 900))):
                np.testing.assert_allclose(
                    posture(variant, 0, size, extended), expected, atol=1e-10
                )
        points[31][2] = 0.4
        self.assertIsNone(posture(points, 0, (1000, 600), True))
        self.assertIsNotNone(posture(points, 0, (1000, 600), False))

    def test_support_trajectory_requires_all_phases_and_rejects_a_long_camera_gap(self):
        with self.assertRaises(ValueError):
            trajectory([], [], None, 2)
        t = np.arange(21) * 50
        values = [np.array([i / 20.0, 0.3]) for i in range(21)]
        got, info = trajectory(t, values, 500, 2)
        self.assertEqual((len(got), info["valid"]), (14, 21))
        gapped = values.copy()
        gapped[5:9] = [None] * 4
        got, info = trajectory(t, gapped, 500, 2)
        self.assertIsNone(got)
        self.assertEqual((info["valid"], info["max_gap_ms"]), (17, 250))
        self.assertIsNone(trajectory(t, values, 100, 2)[0])

    def test_external_probability_budget_includes_all_other_person_controls(self):
        alarm = {"guard_passed": True, "external": "fail", "p_error": 0.91}
        missing = dict(alarm, guard_passed=False)
        self.assertEqual(other_control_threshold([alarm, *[missing] * 19]), (0.5, 1))
        self.assertEqual(other_control_threshold([alarm, *[missing] * 18]), (0.95, 0))

    def test_published_floor_evidence_keeps_all_known_and_undetermined_queries(self):
        p = EVIDENCE / "floor_support_chain_poses.jsonl.gz"
        header, tracks = read_tracks(p)
        study = floor.read(EVIDENCE / "floor_support_chain.json")
        external = floor.read(EVIDENCE / "floor_external_four_panels.json")
        self.assertEqual(
            (len(header["movies"]), len(tracks), study["tracks_sha256"]),
            (40, 6502, floor.sha256(p)),
        )
        self.assertEqual(sum(r[1] for r in tracks.values()), 6502)
        self.assertEqual(sum(bool(r[2]) for r in tracks.values()), 6497)
        self.assertEqual(external["full_capture_parity_repetitions"], 132)

        def members(rows, interval):
            return {
                (r["person"], r["clip"], *r[interval], r["label"], r["panel"])
                for r in rows
            }

        self.assertEqual(len(members(study["rows"], "frames")), 260)
        self.assertEqual(
            members(study["rows"], "frames"), members(external["rows"], "interval")
        )
        for key, fold in study["folds"].items():
            self.assertNotIn(key.rsplit("/", 1)[0], fold["people"])
        for key, fold in external["threshold_folds"].items():
            self.assertNotIn(key, fold["control_people"])
        for method in external["panels"]["all"].values():
            self.assertEqual(
                (method["all_repetitions"], method["known_reference"]), (260, 178)
            )
