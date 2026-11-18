"""Regression checks for the offline comparison on known-good personal references."""
from importlib.util import find_spec
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from study_c_personal_knee import bottom_spacing, classify, reference_queries


class KneeReferenceStudyTests(unittest.TestCase):
    def test_reference_reps_are_never_scored(self):
        members = [
            {"rep_id": rep, "bottom_knee_to_ankle_spacing": value}
            for rep, value in (("first", .9), ("second", 1.1), ("shallow_spacing", .6))
        ]
        reference, query = reference_queries(members, members[:2])
        self.assertAlmostEqual(reference, 1.)
        self.assertEqual([r["rep_id"] for r in query], ["shallow_spacing"])
        self.assertAlmostEqual(query[0]["shortfall"], .4)
        self.assertNotIn("shortfall", members[2])

    def test_shortfall_cannot_override_missing_evidence_or_issue_a_pass(self):
        row = {"baseline": "unknown", "reason": "UNRESOLVED_ALIGNMENT_DEVIATION", "shortfall": .4}
        self.assertEqual(classify(row, .2), "fail")
        self.assertEqual(classify(dict(row, reason="LOW_VISIBILITY"), .2), "unknown")
        self.assertEqual(classify(dict(row, shortfall=None), .2), "unknown")
        self.assertEqual(classify(dict(row, shortfall=.1), .2), "unknown")

    @unittest.skipUnless(find_spec("numpy"), "NumPy is required for pose arrays")
    def test_occluded_bottom_is_not_relocated_to_an_easier_window(self):
        import numpy as np

        points = np.full((15, 33, 4), .5)
        points[:, :, 3] = 1
        points[:, (27, 28), 0] = (.4, .6)
        points[:, (25, 26), 0] = (.42, .58)
        points[5:10, (23, 24), 1] = .7
        self.assertAlmostEqual(bottom_spacing(points, 640, 50)[0], .8)
        points[7, 25, 3] = .1
        self.assertEqual(bottom_spacing(points, 640, 50), (None, 55))
