"""Cross-person donor isolation, source accounting and native-cycle evidence for C research."""

import hashlib
import json
import sys
import unittest
from importlib.util import find_spec
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
E = ROOT / "docs/C/evidence/effectiveness"


def read(name):
    return json.loads((E / name).read_bytes())


class CycleEvidenceTests(unittest.TestCase):
    def test_phase_interaction_predictions_use_other_people_and_preserve_missing_frames(
        self,
    ):
        phase = read("floor_phase_interactions.json")
        previous = read("floor_sustained_hip_offset.json")
        baseline = {
            (r["person"], r["clip"], *r["frames"]): r["predictions"]["depth"][
                "decision"
            ]
            for r in previous["rows"]["mendeley"]
        }
        for r in phase["rows"]["mendeley"]:
            self.assertEqual(
                r["base"], baseline.pop((r["person"], r["clip"], *r["frames"]))
            )
            for people in phase["folds"][r["person"]].values():
                self.assertNotIn(r["person"], people)
            if r["probabilities"] is None:
                self.assertEqual((r["primary"], r["direct"]), (r["base"], "unknown"))
        self.assertFalse(baseline)
        self.assertEqual(len(phase["rows"]["kaggle"]), 5)

    def test_directional_models_exclude_the_target_and_each_person_votes_once(self):
        sustained = read("floor_sustained_hip_offset.json")
        conditioned = read("floor_view_offset.json")
        neighbors = read("floor_trajectory_neighbors.json")
        trained = read("floor_error_peak_limits.json")
        for data in (conditioned, neighbors):
            self.assertEqual(
                data["baseline_sha256"],
                hashlib.sha256(
                    (E / "floor_sustained_hip_offset.json").read_bytes()
                ).hexdigest(),
            )
        for r in neighbors["rows"]["mendeley"]:
            held = r["person"]
            votes = [n["person"] for n in r["neighbors"]]
            self.assertEqual(len(votes), len(set(votes)))
            self.assertNotIn(held, votes)
            self.assertNotIn(held, neighbors["folds"][held]["people"])
            for sign in ("sag", "pike"):
                self.assertNotIn(
                    held, sustained["folds"][held]["depth"][sign]["normal_people"]
                )
                self.assertNotIn(
                    held, conditioned["folds"][held][sign]["normal_people"]
                )
                for ids in trained["folds"][held]["specificity_95"][sign][
                    "people"
                ].values():
                    self.assertNotIn(held, ids)
        self.assertEqual(len(neighbors["rows"]["mendeley"]), 276)

    def test_nested_squat_calibration_preserves_reference_timing(self):
        from report_c_effectiveness import summarize

        new = read("knee_cycle_limits.json")
        old = read("knee_previous_repetitions.json")
        prior = {(r["person"], *r["frames"]): r for r in old["rows"]}
        for held, fold in new["folds"].items():
            self.assertNotIn(held, fold["frame_donors"])
            self.assertTrue(
                all(
                    c["person"] != held
                    and prior[c["person"], *c["frames"]]["reference"] == "pass"
                    for c in fold["controls"]
                )
            )
        for r in new["rows"]:
            original = prior.pop((r["person"], *r["frames"]))
            self.assertEqual(
                r["methods"]["fixed"], original["methods"]["baseline/linear"]
            )
        self.assertFalse(prior)
        tab = new["tables"]["all"]["pooled"]
        scores = summarize(
            [
                (
                    r["reference"],
                    r["methods"]["pooled"]["decision"],
                    (r["frames"][1] - r["frames"][0]) / 30,
                    r["person"],
                )
                for r in new["rows"]
            ]
        )
        self.assertEqual(tab["confusion"], scores["confusion"])
        self.assertEqual(
            (
                tab["native_reference_active_camera_frames"],
                tab["confirmed_sustained_errors"],
            ),
            (386, 0),
        )

    def test_budget_and_prospective_kaggle_membership(self):
        src = read("kaggle_new_sources.json")
        review = read("kaggle_new_review.json")
        result = read("kaggle_new_scores.json")
        pilot = json.loads(
            (E.parent / "external_pilot/pushup_screen.json").read_bytes()
        )
        source_names = {r["member"] for r in src["clips"].values()}
        self.assertFalse(source_names & {r["member"] for r in pilot["clips"]})
        self.assertEqual(set(review["clips"]), set(src["clips"]))
        self.assertEqual(len(source_names), 24)
        self.assertEqual(
            src["source_bytes"],
            src["index_bytes"] + sum(r["bytes"] for r in src["clips"].values()),
        )
        self.assertLessEqual(195092929 + src["source_bytes"], 200000000)
        self.assertEqual(
            result["review_sha256"],
            hashlib.sha256((E / "kaggle_new_review.json").read_bytes()).hexdigest(),
        )
        evaluated = {(r["clip"], *r["frames"]) for r in result["rows"]}
        registered = {
            (k, v["first"], v["last"])
            for k, c in review["clips"].items()
            for v in c["reps"]
        }
        self.assertEqual(evaluated, registered)
        self.assertEqual(
            result["tables"]["all"]["trunk_sustained"]["confusion"]["fail"], {"fail": 3}
        )
        self.assertIsNone(result["tables"]["all"]["trunk_sustained"]["macro_f1"])

    @unittest.skipUnless(find_spec("numpy"), "Numerical studies require NumPy")
    def test_missing_frames_cannot_complete_a_sustained_cue_or_trajectory(self):
        import numpy as np
        from diagnose_c_external_hip_offset import sustained_peak
        from study_c_floor_trajectory_neighbors import align
        from study_c_floor_view_offset import estimate

        self.assertIsNone(sustained_peak([0, 50, 100], [0.9, None, 0.9]))
        self.assertIsNone(sustained_peak([0, 101], [0.9, 0.9]))
        self.assertEqual(sustained_peak([0, 50, 100], [0.9, 0.7, 0.8]), (0.7, 0, 2))
        t = np.arange(0, 401, 50)
        y = [np.array([v]) for v in t]
        self.assertEqual(align(t, y, 200).ravel().tolist(), t.tolist())
        y[2] = None
        self.assertIsNone(align(t, y, 200))
        model = {
            "low": [0, 0],
            "high": [1, 2],
            "center": [0, 0],
            "scale": [1, 1],
            "coeff": [2, 3],
            "bias": 1,
        }
        self.assertEqual(estimate(model, [-20, 30]), 7)

    def test_retrospective_ceiling_is_separate_from_held_out_scores(self):
        data = read("floor_error_peak_limits.json")
        baseline = read("floor_sustained_hip_offset.json")["tables"]["mendeley"][
            "depth"
        ]
        oracle = data["retrospective_oracle"]
        self.assertGreaterEqual(
            oracle["all"]["table"]["macro_f1"], baseline["macro_f1"]
        )
        self.assertLess(oracle["all"]["table"]["macro_f1"], 0.85)
        self.assertLessEqual(
            oracle["sag_cue_on_all_previous_external_errors"]["table"]["macro_f1"],
            oracle["all"]["table"]["macro_f1"],
        )
