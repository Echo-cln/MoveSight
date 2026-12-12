"""Meaningful invariants for the reference-comparison core (stdlib unittest)."""
from __future__ import annotations

from copy import deepcopy
import math
import unittest

from movesight.handoff.alignment import dtw_path
from movesight.handoff.features import metric_value, sequence_value
from movesight.handoff.geometry import polygon_area, polygon_intersection, region_iou
from movesight.handoff.pipeline import compare
from movesight.handoff.scoring import membership_score, provisional_band
from movesight.handoff.trace import validate_trace


def fixture_action():
    return {
        "schema_version": "1.0", "action_id": "unit_test", "name_zh": "测试动作", "variant_id": "unit_test_v1",
        "category": "测试", "motion_type": "hold", "implementation_status": "prototype",
        "camera": {"primary": "side", "allowed": ["side", "front"], "required_visible_side": "left"},
        "required_landmarks": [11, 13, 15, 23], "regions": ["left_upper_arm"],
        "phases": [{"id": "hold", "name_zh": "保持", "description": "人工标注"}],
        "metrics": [{"id": "elbow", "label_zh": "肘角", "kind": "angle", "points": [11, 13, 15],
                     "region": "left_forearm", "phases": ["*"], "weight": 1.0, "tolerance": 0, "bad_delta": 90,
                     "unit": "deg", "feedback": {"lower": "屈肘偏大", "higher": "伸肘偏大"}, "status": "implemented_generic"}],
        "scoring": {"calibration_status": "pending_teacher_confirmation"}, "extensions": [],
    }


def fixture_trace(angle_deg=90, *, frame_count=6):
    # Shoulder->elbow is down, elbow->wrist makes the requested inner angle.
    def p(x, y):
        return {"x": x, "y": y, "visibility": 1.0}
    angle_rad = math.radians(angle_deg)
    landmarks = [None] * 33
    landmarks[11] = p(0.45, 0.25)
    landmarks[12] = p(0.55, 0.25)
    landmarks[23] = p(0.45, 0.65)
    landmarks[24] = p(0.55, 0.65)
    landmarks[13] = p(0.45, 0.45)
    landmarks[15] = p(0.45 + 0.2 * math.sin(angle_rad), 0.45 - 0.2 * math.cos(angle_rad))
    return {
        "schema_version": "1.0", "action_id": "unit_test", "variant_id": "unit_test_v1",
        "view": "side", "facing": "left", "visible_side": "left",
        "source": {"kind": "synthetic"}, "width": 640, "height": 640,
        "frames": [{"frame_id": i * 2, "t_ms": i * 100, "landmarks": deepcopy(landmarks)} for i in range(frame_count)],
        "phases": [{"id": "hold", "start_frame": 0, "end_frame": (frame_count - 1) * 2}],
    }


class ScoreTests(unittest.TestCase):
    def test_piecewise_mapping_and_monotonicity(self):
        self.assertEqual(membership_score(0, 3, 23), 100)
        self.assertEqual(membership_score(3, 3, 23), 100)
        self.assertEqual(membership_score(13, 3, 23), 50)
        self.assertEqual(membership_score(-13, 3, 23), 50)
        self.assertEqual(membership_score(23, 3, 23), 0)
        self.assertEqual(membership_score(100, 3, 23), 0)
        values = [membership_score(i, 0, 20) for i in range(25)]
        self.assertEqual(values, sorted(values, reverse=True))

    def test_grade_boundary_no_fifth_band_fabricated(self):
        self.assertFalse(provisional_band(59.9)["display"])
        self.assertEqual(provisional_band(60)["id"], "60_70")
        self.assertEqual(provisional_band(70)["id"], "70_80")
        self.assertEqual(provisional_band(90)["id"], "90_100")
        self.assertEqual(provisional_band(100)["id"], "90_100")

    def test_teacher_97_98_99_worked_arithmetic(self):
        for delta, expected in ((3.2, 97), (2.8, 98), (2.4, 99)):
            first_metric = membership_score(delta, 2, 22)
            total = (2 * first_metric + 100 + 100) / 4
            self.assertAlmostEqual(total, expected)


class GeometryTests(unittest.TestCase):
    def test_iou_known_rectangles(self):
        a, b = [(0, 0), (2, 0), (2, 2), (0, 2)], [(1, 0), (3, 0), (3, 2), (1, 2)]
        self.assertAlmostEqual(polygon_area(polygon_intersection(a, b)), 2)
        t = fixture_trace()
        self.assertAlmostEqual(region_iou(t["frames"][0], t["frames"][0], (640, 640), (640, 640), "left_upper_arm"), 1)

    def test_aspect_corrected_angle(self):
        frame = fixture_trace()["frames"][0]
        frame["landmarks"][11] = {"x": .2, "y": .2, "visibility": 1}
        frame["landmarks"][13] = {"x": .4, "y": .2, "visibility": 1}
        frame["landmarks"][15] = {"x": .4, "y": .6, "visibility": 1}
        self.assertAlmostEqual(metric_value(fixture_action()["metrics"][0], frame, 1280, 720), 90)

    def test_visible_side_normalization_survives_far_side_occlusion(self):
        frame = fixture_trace()["frames"][0]
        frame["landmarks"][12] = frame["landmarks"][24] = None
        metric = {"kind": "distance", "points": [11, 13]}
        self.assertAlmostEqual(metric_value(metric, frame, 640, 640), .5)


class PipelineTests(unittest.TestCase):
    def test_identical_has_raw_100_but_no_unconfirmed_display_score(self):
        a, t = fixture_action(), fixture_trace()
        report = compare(a, t, t)
        self.assertEqual(report["status"], "compared")
        self.assertEqual(report["provisional_score"], 100)
        self.assertIsNone(report["score"])
        self.assertEqual(compare(a, t, t, allow_provisional=True)["score"], 100)

    def test_worse_geometry_decreases_score_and_has_original_evidence(self):
        a, reference = fixture_action(), fixture_trace(90)
        scores = [compare(a, fixture_trace(angle), reference)["provisional_score"] for angle in (90, 100, 120)]
        self.assertGreater(scores[0], scores[1])
        self.assertGreater(scores[1], scores[2])
        bad = compare(a, fixture_trace(120), reference)
        ev = bad["differences"][0]["evidence"]
        self.assertIn(ev["user_frame_id"], [f["frame_id"] for f in reference["frames"]])
        self.assertEqual(ev["user_frame_id"] / 2 * 100, ev["user_t_ms"])

    def test_low_score_preserved_raw_but_hidden_tentative_display(self):
        report = compare(fixture_action(), fixture_trace(10), fixture_trace(90), allow_provisional=True)
        self.assertLess(report["provisional_score"], 60)
        self.assertIsNone(report["score"])
        self.assertEqual(report["score_status"], "below_provisional_display_threshold")

    def test_missing_landmark_never_produces_complete_100(self):
        a, user, ref = fixture_action(), fixture_trace(), fixture_trace()
        user["frames"][2]["landmarks"][15] = None
        report = compare(a, user, ref, allow_provisional=True)
        self.assertEqual(report["status"], "insufficient_evidence")
        self.assertIsNone(report["score"])
        self.assertIsNone(report["provisional_score"])
        self.assertFalse(report["coverage"]["all_core_evidence_complete"])
        self.assertLess(report["phases"][0]["metrics"][0]["coverage"], 1)

    def test_unsampled_missing_frame_still_blocks_full_score(self):
        a, user, ref = fixture_action(), fixture_trace(frame_count=200), fixture_trace(frame_count=200)
        user["frames"][101]["landmarks"][15] = None
        report = compare(a, user, ref, allow_provisional=True)
        self.assertEqual(report["status"], "insufficient_evidence")
        self.assertIsNone(report["provisional_score"])

    def test_no_person(self):
        user, reference = fixture_trace(), fixture_trace()
        for f in user["frames"]:
            f["landmarks"] = [None] * 33
        report = compare(fixture_action(), user, reference)
        self.assertIn("NO_VISIBLE_PERSON", report["reason_codes"])
        self.assertIsNone(report["provisional_score"])

    def test_static_cannot_fake_dynamic_action(self):
        a = fixture_action()
        a.pop("motion_type")
        report = compare(a, fixture_trace(), fixture_trace())
        self.assertIn("NO_OBSERVED_MOTION", report["reason_codes"])

    def test_phase_and_camera_guards(self):
        a, reference = fixture_action(), fixture_trace()
        for key, value, code in (("variant_id", "other", "VARIANT_MISMATCH"), ("view", "front", "CAMERA_MISMATCH"),
                                 ("facing", "right", "CAMERA_MISMATCH"), ("visible_side", "right", "VISIBLE_SIDE_NOT_SUPPORTED")):
            user = deepcopy(reference)
            user[key] = value
            report = compare(a, user, reference)
            self.assertIn(code, report["reason_codes"])
            self.assertIsNone(report["score"])
        user = deepcopy(reference)
        user["phases"] = []
        self.assertIn("PHASES_INCOMPLETE_OR_OUT_OF_ORDER", compare(a, user, reference)["reason_codes"])

    def test_visible_side_is_not_image_facing(self):
        user, reference = fixture_trace(), fixture_trace()
        user.pop("visible_side")
        self.assertIn("VISIBLE_SIDE_REQUIRED", compare(fixture_action(), user, reference)["reason_codes"])

    def test_intentionally_unscored_phase_is_not_missing_evidence(self):
        a, user, ref = fixture_action(), fixture_trace(), fixture_trace()
        a["phases"] = [{"id": "enter", "name_zh": "进入"}, {"id": "hold", "name_zh": "保持"}, {"id": "exit", "name_zh": "退出"}]
        a["metrics"][0]["phases"] = ["hold"]
        for t in (user, ref):
            t["phases"] = [{"id": "enter", "start_frame": 0, "end_frame": 2},
                           {"id": "hold", "start_frame": 4, "end_frame": 6},
                           {"id": "exit", "start_frame": 8, "end_frame": 10}]
        report = compare(a, user, ref)
        self.assertEqual(report["provisional_score"], 100)
        self.assertEqual([p["status"] for p in report["phases"]], ["not_scored", "complete", "not_scored"])

    def test_unilateral_oblique_action_checks_anatomical_side(self):
        a, t = fixture_action(), fixture_trace()
        a["camera"]["allowed"] = ["rear_oblique"]
        t["view"], t["visible_side"] = "rear_oblique", "both"
        self.assertIn("VISIBLE_SIDE_NOT_SUPPORTED", compare(a, t, t)["reason_codes"])

    def test_normalization_translation_scale_invariance(self):
        a, user, reference = fixture_action(), fixture_trace(), fixture_trace()
        for f in user["frames"]:
            for p in f["landmarks"]:
                if p:
                    p["x"] = .7 * p["x"] + .1
                    p["y"] = .7 * p["y"] + .1
        report = compare(a, user, reference)
        self.assertEqual(report["provisional_score"], 100)


class TraceValidationTests(unittest.TestCase):
    def test_nan_duplicate_timestamp_bad_landmark_count(self):
        for modify in (
            lambda t: t["frames"][0]["landmarks"][11].update(x=float("nan")),
            lambda t: t["frames"][1].update(t_ms=0),
            lambda t: t["frames"][1].update(frame_id=0),
            lambda t: t["frames"][0].update(landmarks=[None] * 32),
            lambda t: t["frames"][0]["landmarks"][11].update(visibility=1.1),
            lambda t: t["phases"][0].update(end_frame=12345),
        ):
            t = fixture_trace()
            modify(t)
            with self.assertRaises(ValueError):
                validate_trace(t)


class CoordinationTests(unittest.TestCase):
    def sync_frames(self, lag=0):
        frames = []
        for i in range(9):
            frame = fixture_trace()["frames"][0]
            frame["frame_id"], frame["t_ms"] = i, i * 100
            arm = max(0, 1 - abs(i - (4 + lag)) / 4)
            leg = max(0, 1 - abs(i - 4) / 4)
            for j, x, y in ((15, .3, .7 - .6 * arm), (16, .7, .7 - .6 * arm),
                            (27, .5 - .2 * leg, .9), (28, .5 + .2 * leg, .9)):
                frame["landmarks"][j] = {"x": x, "y": y, "visibility": 1}
            frames.append(frame)
        return frames

    def test_sync_is_pre_dtw_and_detects_peak_lag(self):
        metric = {"kind": "sync_peak", "points": [15, 16, 27, 28]}
        aligned, _ = sequence_value(metric, self.sync_frames(0), 640, 640)
        lagged, evidence = sequence_value(metric, self.sync_frames(2), 640, 640)
        self.assertEqual(aligned, 0)
        self.assertEqual(lagged, .25)
        self.assertEqual(evidence["signed_arm_minus_leg_ms"], 200)

    def test_dtw_never_changes_sequence_order(self):
        p = dtw_path([[0], [1], [2]], [[0], [.5], [1], [2]], [1])
        self.assertEqual(p[0], (0, 0))
        self.assertEqual(p[-1], (2, 3))
        self.assertTrue(all(a[0] <= b[0] and a[1] <= b[1] for a, b in zip(p, p[1:])))


if __name__ == "__main__":
    unittest.main()
