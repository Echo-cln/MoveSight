"""Protect evaluation truth from broad-label substitution and duplicate rows."""
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location(
    "recover_c_labels", Path(__file__).resolve().parents[1]/"scripts/recover_c_labels.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def row(**changes):
    value = {"exercise_id": "6", "first_frame": "0", "last_frame": "9", "person_orientation": "90",
             "correctness_score": "1", "error_description": "", "additional_errors": ""}
    value.update(changes)
    return value


class LabelRecoveryTests(unittest.TestCase):
    def test_positive_error_does_not_make_other_checks_negative(self):
        labels = module.squat_claims(row(correctness_score="5", error_description="ERR_SHALLOW_SQUAT"))
        self.assertEqual(labels["squat_depth"][0], "fail")
        self.assertEqual(labels["squat_knee_alignment"][0], "")

    def test_author_correct_does_not_fill_unsupported_definitions(self):
        labels = module.squat_claims(row())
        self.assertEqual(labels["squat_depth"][0], "pass")
        self.assertEqual(labels["squat_knee_alignment"][0], "pass")
        self.assertEqual(labels["squat_torso_control"][0], "")
        self.assertEqual(labels["squat_symmetry"][0], "")

    def test_additional_author_error_is_retained(self):
        labels = module.squat_claims(row(correctness_score="5", error_description="ERR_SHALLOW_SQUAT",
                                        additional_errors=" ERR_KNEES_INSIDE "))
        self.assertEqual(labels["squat_depth"][0], "fail")
        self.assertEqual(labels["squat_knee_alignment"][0], "fail")

    def test_lateral_torso_label_does_not_become_side_view_truth(self):
        labels = module.squat_claims(row(correctness_score="5", error_description="ERR_TORSO_TO_SIDE"))
        self.assertEqual(labels["squat_torso_control"],
                         ("", "AUTHOR_LATERAL_TORSO_LABEL_DIFFERS_FROM_SIDE_RULE"))
        self.assertTrue(all(verdict == "" for verdict, _ in labels.values()))

    def test_contradictory_or_unrecognized_source_truth_is_rejected(self):
        for changes in [{"error_description": "ERR_SHALLOW_SQUAT"}, {"correctness_score": "5"},
                        {"correctness_score": "5", "error_description": "MODEL_PREDICTED_FAIL"},
                        {"correctness_score": "0"}]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                module.squat_claims(row(**changes))

    def test_invalid_source_frame_intervals_are_rejected(self):
        for changes in [{"first_frame": "-1"}, {"first_frame": "10", "last_frame": "9"}]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                module.squat_claims(row(**changes))

    def test_view_and_pose_extent_gate_do_not_modify_source_truth(self):
        source = row(correctness_score="5", error_description="ERR_SHALLOW_SQUAT")
        self.assertEqual(module.camera_eligibility(source, 1, "squat_depth", 10), (True, "READY", 90))
        self.assertEqual(module.camera_eligibility(source, 3, "squat_depth", 10)[1], "VIEW_OUTSIDE_CURRENT_CHECK")
        self.assertEqual(module.camera_eligibility(source, 1, "squat_depth", 9)[1], "ANNOTATION_OUTSIDE_POSE_FILE")
        self.assertEqual(module.squat_claims(source)["squat_depth"][0], "fail")

    def test_duplicate_recovered_identity_cannot_silently_replace_truth(self):
        label = {"session_id": "s", "set_id": "set", "rep_id": "r", "check_id": "squat_depth",
                 "verdict": "pass", "start_ms": 0, "end_ms": 300}
        with self.assertRaisesRegex(ValueError, "Duplicate recovered"):
            module._truth_map([label, {**label, "verdict": "fail"}])

    def test_incline_labels_require_matching_observed_recording(self):
        source = {"exercise_id": "3", "mocap_erroneous": "0", "cam17_orientation": "profile",
                  "correctness": "0", "first_frame": "0", "last_frame": "9"}
        self.assertEqual(module.incline_claim(source, 10), "fail")
        self.assertEqual(module.incline_claim({**source, "correctness": "1"}, 10), "pass")
        for changes in [{"exercise_id": "6"}, {"mocap_erroneous": "1"},
                        {"cam17_orientation": "front"}, {"correctness": "2"},
                        {"first_frame": "-1"}, {"last_frame": "10"}, {"first_frame": "11"}]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                module.incline_claim({**source, **changes}, 10)


if __name__ == "__main__":
    unittest.main()
