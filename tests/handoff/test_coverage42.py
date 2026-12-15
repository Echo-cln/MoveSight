"""Cross-action behavior tests using analytic, non-square pose fixtures."""
from __future__ import annotations

import unittest

from movesight.handoff.catalog import list_actions, load_action
from movesight.handoff.fixtures42 import make_trace, occlude_target
from movesight.handoff.pipeline import compare


class CoverageTests(unittest.TestCase):
    def test_all_actions_localize_excursion_and_withhold_incomplete_evidence(self):
        actions = list_actions()
        self.assertEqual(len(actions), 42)
        for action in actions:
            aid = action["action_id"]
            with self.subTest(action_id=aid):
                ref = make_trace(aid)
                exact = compare(action, ref, ref)
                self.assertIsNone(exact["score"])
                self.assertEqual(exact["provisional_score"], 100)
                self.assertEqual(exact["differences"], [])
                changed = compare(action, make_trace(aid, deviation=True), ref)
                self.assertLess(changed["provisional_score"], 100)
                self.assertTrue(changed["differences"])
                self.assertAlmostEqual(
                    sum(metric["weighted_deduction_from_100"] for metric in changed["metrics"]),
                    100 - changed["provisional_score"], places=4,
                )
                masked = occlude_target(action, ref)
                result = compare(action, masked, ref, allow_provisional=True)
                self.assertIsNone(result["score"])
                self.assertIsNone(result["provisional_score"])
                self.assertIn("INCOMPLETE_CORE_EVIDENCE", result["reason_codes"])
                self.assertTrue(any(m["status"] == "partial" for m in result["metrics"]))

    def test_bent_arm_exact_angle_delta_survives_source_frame_reindexing(self):
        action = load_action("dumbbell_curl")
        ref = make_trace("dumbbell_curl")
        user = make_trace("dumbbell_curl", deviation=True)
        for f in user["frames"]:
            f["frame_id"] = 1000 + f["frame_id"] * 3
            f["t_ms"] = f["t_ms"] * 2 + 17
        for phase in user["phases"]:
            for key in ("start_frame", "end_frame"):
                phase[key] = 1000 + phase[key] * 3
        report = compare(action, user, ref)
        peak = next(row for row in report["differences"]
                    if row["phase_id"] == "top" and row["metric_id"] == "elbow")
        # A 125° rotation produces a 55° inner elbow angle. User bends 55% as far.
        self.assertAlmostEqual(peak["evidence"]["reference_value"], 55)
        self.assertAlmostEqual(peak["evidence"]["user_value"], 111.25)
        self.assertAlmostEqual(peak["evidence"]["signed_delta"], 56.25)
        frame = peak["evidence"]["user_frame_id"]
        self.assertIn(frame, range(1078, 1102, 3))
        self.assertEqual(peak["evidence"]["user_t_ms"], 17 + (frame - 1000) // 3 * 80)

    def test_opposing_hip_targets_have_opposite_delta_signs(self):
        for aid, direction in (("seated_hip_abduction", -1), ("seated_hip_adduction", 1)):
            action = load_action(aid)
            report = compare(action, make_trace(aid, deviation=True), make_trace(aid))
            target = next(row for row in report["differences"]
                          if row["phase_id"] == "target" and row["metric_id"] in {"knee_gap", "knee_spread"})
            # A 45% reduction of two opposed 0.17-unit excursions / 0.25 torso length.
            self.assertAlmostEqual(target["evidence"]["signed_delta"], direction * .612)

    def test_holds_and_alternating_pairs_keep_different_phase_semantics(self):
        ref = make_trace("forearm_plank")
        report = compare(load_action("forearm_plank"), make_trace("forearm_plank", deviation=True), ref)
        self.assertEqual({d["phase_id"] for d in report["differences"]}, {"hold"})
        for aid in ("reverse_lunge", "dead_bug", "mountain_climber"):
            ref = make_trace(aid)
            first_only = dict(ref, phases=ref["phases"][:4])
            result = compare(load_action(aid), first_only, ref, allow_provisional=True)
            self.assertIn("PHASES_INCOMPLETE_OR_OUT_OF_ORDER", result["reason_codes"])
            self.assertIsNone(result["provisional_score"])
