"""Behavioral tests on synthetic geometry; no fitness validity is claimed."""
from dataclasses import replace
from math import cos, isclose, pi, sin
import unittest

from movesight.coaching._core.contracts.reference import (
    AnalysisContext,
    EventMeta, FrameMeta, Landmark, MotionFrame, PoseFrame, RepEvent, SetContext,
)
from movesight.coaching._core.config import RuleSettings
from movesight.coaching._core.geometry import angle_degrees, landmark_angle_degrees, projected_hip_drop
from movesight.coaching._core.rules import evaluate_checks


JOINTS = {"squat_depth": (23, 25, 27), "pushup_range": (11, 13, 15),
          "pushup_trunk_control": (11, 23, 27)}


def make_samples(angles, check_id="squat_depth", *, times=None, phase="turning",
                 width=640, height=360):
    exercise = "squat" if check_id == "squat_depth" else "pushup"
    times = times if times is not None else [i * 50 for i in range(len(angles))]
    out = []
    for frame_id, (angle, t_ms) in enumerate(zip(angles, times)):
        meta = FrameMeta("1.0.1", "session", frame_id, t_ms, width, height, t_ms * 1_000_000)
        landmarks = [None] * 33
        cx, cy, radius = width / 2, height / 2, min(width, height) / 5
        points = ((cx-radius, cy), (cx, cy),
                  (cx + radius*cos(pi-angle*pi/180), cy + radius*sin(pi-angle*pi/180)))
        for idx, (x, y) in zip(JOINTS[check_id], points):
            landmarks[idx] = Landmark(x/width, y/height, 0.0, 0.95, 0.95)
        pose = PoseFrame(meta, tuple(landmarks), "tracked", "left_side", "manual", None, (), AnalysisContext(context((check_id,))))
        motion = MotionFrame(meta, "set", exercise, phase, 0, "rep", 0, True, (), None, None, AnalysisContext(context((check_id,))))
        out.append((pose, motion))
    return out


def context(checks=("squat_depth",)):
    exercise = "squat" if checks[0].startswith("squat") else "pushup"
    return SetContext("session", "set", 1, exercise, "manual", "synthetic_profile",
                      checks, "synthetic_hash", "offline")


def rep(samples, *, status="completed"):
    end = samples[-1][0].meta.t_ms + 50 if samples else 150
    exercise = samples[0][1].exercise_id if samples else "squat"
    return RepEvent(EventMeta("1.0.1", "closed", "session", "set", 1, end,
                             end*1_000_000, "motion"),
                    "rep.closed", "rep", exercise, 1, status, 0, end, 0,
                    len(samples), 1 if status == "completed" else None,
                    None if status == "completed" else "PAUSED")


def mutate_point(samples, joint_id, change):
    out = []
    for pose, motion in samples:
        points = list(pose.landmarks)
        points[joint_id] = change(points[joint_id])
        out.append((replace(pose, landmarks=tuple(points)), motion))
    return out


class GeometryTests(unittest.TestCase):
    def test_signed_hip_offset_is_mirror_and_scale_invariant(self):
        for shoulder,hip,ankle in [((0,0),(4,1),(10,0)),((30,5),(22,7),(10,5))]:
            self.assertAlmostEqual(projected_hip_drop(shoulder,hip,ankle,1),.1)
        self.assertLess(projected_hip_drop((0,0),(5,-1),(10,0),1),0)
        for points in (((0,0),(0,4),(0,10)),((0,0),(11,0),(10,0)),((0,0),(1,1),(0,0))):
            self.assertIsNone(projected_hip_drop(*points,1))

    def test_rectangular_image_uses_pixel_geometry(self):
        a = Landmark(.25, .5, 0., .9, .9)
        b = Landmark(.5, .5, 0., .9, .9)
        c = Landmark(.75, 1., 0., .9, .9)
        measured = landmark_angle_degrees(a, b, c, 800, 400)
        self.assertTrue(isclose(measured, 135.0, abs_tol=1e-8))
        raw_normalized = angle_degrees((a.x, a.y), (b.x, b.y), (c.x, c.y))
        self.assertGreater(abs(measured-raw_normalized), 10)

    def test_degenerate_vectors_are_missing_measurements(self):
        self.assertIsNone(angle_degrees((0., 0.), (0., 0.), (1., 1.)))

    def test_nan_is_not_an_angle(self):
        self.assertIsNone(angle_degrees((float("nan"), 1.), (0., 0.), (1., 0.)))


class SideViewRuleTests(unittest.TestCase):
    def setUp(self):
        self.settings = RuleSettings(experimental_rules_enabled=True)

    def evaluate(self, samples, check="squat_depth", *, settings=None, final=True, status="completed"):
        return evaluate_checks(samples, rep(samples, status=status), context((check,)),
                               settings or self.settings, final=final)[0]

    def test_development_depth_pass_and_fail(self):
        self.assertEqual(self.evaluate(make_samples([100]*3)).verdict, "pass")
        failed = self.evaluate(make_samples([145]*3))
        self.assertEqual(failed.verdict, "fail")
        self.assertEqual(failed.severity, "medium")
        self.assertEqual((failed.start_ms, failed.end_ms), (0, 101))

    def test_default_configuration_refuses_unvalidated_rules(self):
        result = self.evaluate(make_samples([100]*3), settings=RuleSettings())
        self.assertEqual((result.verdict, result.reason_code), ("unknown", "RULE_NOT_VALIDATED"))

    def test_implemented_required_check_without_its_joints_is_not_silently_passed(self):
        samples = make_samples([100]*3)
        result = evaluate_checks(samples, rep(samples),
                                 context(("squat_depth", "squat_torso_control")), self.settings)
        self.assertEqual([r.check_id for r in result], ["squat_depth", "squat_torso_control"])
        self.assertEqual((result[1].verdict, result[1].reason_code),
                         ("unknown", "LOW_VISIBILITY"))

    def test_low_global_quality_can_still_have_observable_check(self):
        samples = [(replace(p, tracking_status="low_quality"), m)
                   for p, m in make_samples([100]*3)]
        self.assertEqual(self.evaluate(samples).verdict, "pass")

    def test_missing_joint_is_unknown(self):
        samples = mutate_point(make_samples([100]*3), 25, lambda p: None)
        result = self.evaluate(samples)
        self.assertEqual((result.verdict, result.reason_code), ("unknown", "LOW_VISIBILITY"))

    def test_low_presence_is_unknown(self):
        samples = mutate_point(make_samples([100]*3), 25, lambda p: replace(p, presence=.1))
        self.assertEqual(self.evaluate(samples).reason_code, "LOW_PRESENCE")

    def test_missing_presence_is_not_fabricated_confidence(self):
        samples = mutate_point(make_samples([100]*3), 25, lambda p: replace(p, presence=None))
        result = self.evaluate(samples)
        self.assertEqual(result.verdict, "pass")
        self.assertIsNone(result.confidence)

    def test_estimated_low_confidence_view_is_unknown(self):
        samples = [(replace(p, view_source="estimated", view_confidence=.2), m)
                   for p, m in make_samples([100]*3)]
        self.assertEqual(self.evaluate(samples).reason_code, "UNCERTAIN_VIEW")

    def test_front_view_cannot_grade_side_rule(self):
        samples = [(replace(p, view="front"), m) for p, m in make_samples([100]*3)]
        self.assertEqual(self.evaluate(samples).reason_code, "UNSUPPORTED_VIEW")

    def test_nan_landmark_and_out_of_frame_are_unknown(self):
        samples = make_samples([100]*3)
        nan_samples = mutate_point(samples, 25, lambda p: replace(p, x=float("nan")))
        outside = mutate_point(samples, 25, lambda p: replace(p, x=1.1))
        self.assertEqual(self.evaluate(nan_samples).reason_code, "NONFINITE_LANDMARK")
        self.assertEqual(self.evaluate(outside).reason_code, "JOINT_OUT_OF_FRAME")

    def test_long_media_gap_invalidates_window(self):
        result = self.evaluate(make_samples([100]*3, times=[0, 500, 1000]))
        self.assertEqual((result.verdict, result.reason_code), ("unknown", "TRACKING_GAP"))

    def test_frame_count_cannot_replace_elapsed_time(self):
        result = self.evaluate(make_samples([145]*5, times=[0, 10, 20, 30, 40]))
        self.assertEqual(result.verdict, "unknown")

    def test_borderline_measurement_is_unknown(self):
        self.assertEqual(self.evaluate(make_samples([122]*3)).verdict, "unknown")

    def test_no_turning_phase_means_no_depth_claim(self):
        result = self.evaluate(make_samples([100]*3, phase="lowering"))
        self.assertEqual(result.reason_code, "INSUFFICIENT_PHASE_EVIDENCE")

    def test_provisional_range_does_not_predict_final_amplitude(self):
        result = self.evaluate(make_samples([145]*3), final=False)
        self.assertEqual((result.verdict, result.reason_code), ("unknown", "WAITING_FOR_REP_END"))

    def test_aborted_rep_does_not_get_final_range_judgement(self):
        self.assertEqual(self.evaluate(make_samples([145]*3), status="aborted").reason_code,
                         "EVALUATION_INCOMPLETE")

    def test_pushup_range_example(self):
        result = self.evaluate(make_samples([90]*3, "pushup_range"), "pushup_range")
        self.assertEqual(result.verdict, "pass")

    def test_single_trunk_spike_does_not_trigger_failure(self):
        samples = make_samples([175, 175, 130, 175, 175], "pushup_trunk_control")
        self.assertNotEqual(self.evaluate(samples, "pushup_trunk_control").verdict, "fail")

    def test_stable_trunk_deviation_can_be_local_provisional_failure(self):
        samples = make_samples([135]*3, "pushup_trunk_control")
        self.assertEqual(self.evaluate(samples, "pushup_trunk_control", final=False).verdict, "fail")

    def test_good_provisional_trunk_is_not_a_final_pass(self):
        samples = make_samples([175]*3, "pushup_trunk_control")
        self.assertEqual(self.evaluate(samples, "pushup_trunk_control", final=False).verdict, "unknown")

    def test_mismatched_frame_is_hard_error(self):
        samples = make_samples([100]*3)
        pose, motion = samples[0]
        samples[0] = (pose, replace(motion, meta=replace(motion.meta, frame_id=99)))
        with self.assertRaisesRegex(ValueError, "FRAME_MISMATCH"):
            self.evaluate(samples)

    def test_insufficient_observation_coverage_is_unknown(self):
        samples = make_samples([100]*5)
        for index in (1, 3):
            pose, motion = samples[index]
            points = list(pose.landmarks)
            points[25] = None
            samples[index] = replace(pose, landmarks=tuple(points)), motion
        self.assertEqual(self.evaluate(samples).verdict, "unknown")

    def test_changing_side_is_not_combined_into_one_measurement(self):
        samples = make_samples([100]*3)
        pose, motion = samples[1]
        points = list(pose.landmarks)
        for left, right in ((23, 24), (25, 26), (27, 28)):
            points[right] = points[left]
        samples[1] = replace(pose, view="right_side", landmarks=tuple(points)), motion
        self.assertEqual(self.evaluate(samples).reason_code, "VIEW_CHANGED")

    def test_side_to_front_transition_is_not_hidden_by_high_coverage(self):
        samples = make_samples([100]*8)
        pose, motion = samples[4]
        samples[4] = replace(pose, view="front"), motion
        self.assertEqual(self.evaluate(samples).reason_code, "VIEW_CHANGED")

    def test_long_missing_joint_window_is_not_hidden_by_high_coverage(self):
        samples = make_samples([100]*40, times=[i*100 for i in range(40)])
        for index in range(15, 25):
            pose, motion = samples[index]
            points = list(pose.landmarks)
            points[25] = None
            samples[index] = replace(pose, landmarks=tuple(points)), motion
        self.assertEqual(self.evaluate(samples).reason_code, "TRACKING_GAP")

    def test_missing_turning_window_cannot_be_evidence_of_insufficient_range(self):
        for check in ("squat_depth","pushup_range"):
            with self.subTest(check=check):
                samples=make_samples([145]*20,check,times=[round(i*1000/30) for i in range(20)])
                for i in range(8,12):
                    pose,motion=samples[i]
                    points=list(pose.landmarks); points[JOINTS[check][1]]=None
                    samples[i]=replace(pose,landmarks=tuple(points)),motion
                result=self.evaluate(samples,check)
                self.assertEqual((result.verdict,result.reason_code),("unknown","TURNING_WINDOW_UNOBSERVED"))

    def test_observed_good_range_survives_a_short_turning_occlusion(self):
        samples=make_samples([100]*20,times=[round(i*1000/30) for i in range(20)])
        for i in range(8,12):
            pose,motion=samples[i]
            points=list(pose.landmarks); points[25]=None
            samples[i]=replace(pose,landmarks=tuple(points)),motion
        self.assertEqual(self.evaluate(samples).verdict,"pass")

    def test_reported_turning_onset_before_first_visible_frame_is_preserved(self):
        samples=make_samples([145]*10,times=[0]+[300+round(i*1000/30) for i in range(9)])
        samples=[(p,replace(m,phase="lowering" if i==0 else "turning",phase_started_ms=0 if i==0 else 100))
                 for i,(p,m) in enumerate(samples)]
        result=self.evaluate(samples)
        self.assertEqual((result.verdict,result.reason_code),("unknown","TURNING_WINDOW_UNOBSERVED"))

    def test_unobserved_trunk_interval_cannot_establish_a_whole_rep_pass(self):
        samples=make_samples([175]*20,"pushup_trunk_control",times=[round(i*1000/30) for i in range(20)])
        for i in range(8,12):
            pose,motion=samples[i]
            points=list(pose.landmarks); points[23]=None
            samples[i]=replace(pose,landmarks=tuple(points)),motion
        result=self.evaluate(samples,"pushup_trunk_control")
        self.assertEqual((result.verdict,result.reason_code),("unknown","OBSERVATION_WINDOW_UNOBSERVED"))

    def test_observed_trunk_failure_survives_an_unrelated_short_occlusion(self):
        samples=make_samples([135]*20,"pushup_trunk_control",times=[round(i*1000/30) for i in range(20)])
        for i in range(8,12):
            pose,motion=samples[i]
            points=list(pose.landmarks); points[23]=None
            samples[i]=replace(pose,landmarks=tuple(points)),motion
        self.assertEqual(self.evaluate(samples,"pushup_trunk_control").verdict,"fail")


if __name__ == "__main__":
    unittest.main()
