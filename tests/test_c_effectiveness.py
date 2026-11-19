"""Check new research gates, completed-cycle fallbacks and reference scoping without a data download."""

import json
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace as NS

from movesight.coaching._core.rules.personal_knee import (
    bottom_ratio,
    evaluate,
    reference_band,
)
from movesight.coaching.config import (
    KneeSpacingReference,
    config_from_dict,
    load_config,
)
from movesight.coaching.registry import definitions
from movesight.coaching.vertical_depth import classify_depth, vertical_depth

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/C/evidence/effectiveness"


class MeasurementTests(unittest.TestCase):
    def test_vertical_evidence_uses_original_frames_and_ignores_missing_ankles_in_thigh_mode(
        self,
    ):
        heights = (
            [0.30] * 8
            + [0.30 + 0.025 * i for i in range(1, 9)]
            + [0.50] * 7
            + [0.50 - 0.025 * i for i in range(1, 9)]
            + [0.30] * 8
        )
        leg = [[(0.4, h, 0.95), (0.45, 0.48, 0.95)] for h in heights]
        ids = list(range(217, 217 + len(leg)))
        f = vertical_depth(ids, leg, thigh_only=True)
        self.assertEqual(classify_depth(f, 0, 0.075), "pass")
        self.assertTrue(all(i in ids for i in f["bottom_frames"]))
        self.assertEqual(
            vertical_depth(ids, [r + [None] for r in leg])["reason"],
            "insufficient_leg_visibility",
        )
        self.assertEqual(
            vertical_depth(
                ids, [[r[0], (0.50, r[1][1], r[1][2])] for r in leg], thigh_only=True
            ),
            f,
        )
        self.assertEqual(
            vertical_depth(ids, [leg[0]] * len(leg), thigh_only=True)["reason"],
            "incomplete_excursion",
        )
        ids[15] += 1
        self.assertEqual(
            vertical_depth(ids, leg, thigh_only=True)["reason"], "invalid_timeline"
        )

    def test_reference_decision_requires_both_measured_repetitions(self):
        self.assertEqual(reference_band(0.8, [1.0, 1.02])[0], "fail")
        self.assertEqual(reference_band(0.85, [1.0, 1.02])[0], "unknown")
        self.assertEqual(reference_band(1.0, [1.0, 1.02])[0], "pass")
        self.assertEqual(reference_band(1.0, [0.6, 1.0])[0], "unknown")
        self.assertEqual(reference_band(None, [1.0, 1.0])[0], "unknown")

    def test_rejection_counts_against_class_recall_and_absent_class_has_no_macro_score(
        self,
    ):
        import sys

        sys.path.insert(0, str(ROOT / "scripts"))
        try:
            from study_c_grouped_floor import score
        except ImportError:
            self.skipTest("NumPy research dependencies")
        s = score(
            ["pass", "fail", "fail", "unknown"],
            ["pass", "fail", "unknown", "fail"],
            ("pass", "fail"),
        )
        self.assertEqual(s["classes"]["fail"]["recall"], 0.5)
        self.assertEqual(s["classes"]["fail"]["fp"], 0)
        self.assertAlmostEqual(s["coverage"], 2 / 3)
        self.assertIsNone(score(["pass"], ["pass"], ("pass", "fail"))["macro_f1"])


class ReferenceProfileTests(unittest.TestCase):
    def setUp(self):
        self.cfg = load_config(ROOT / "configs/experimental_shoulder_travel.json")
        self.ref = KneeSpacingReference("session", "set", 1, 640, 480, 12, 22, 1.0, 1.0)
        self.rules = replace(self.cfg.rules, squat_knee_reference=self.ref)
        self.ctx = NS(
            session_id="session", set_id="set", context_rev=1, exercise_id="squat"
        )
        self.rep = NS(start_ms=1000, end_ms=1800, status="completed", rep_id="q")
        self.pairs = []
        for i in range(24):
            h = 0.35 + 0.24 * max(0, 1 - abs(i - 12) / 7)
            ratio = 1.0 - 0.32 * max(0, 1 - abs(i - 12) / 7)
            pts = [None] * 33
            for j, (x, y) in zip(
                (23, 24, 25, 26, 27, 28),
                (
                    (0.4, h),
                    (0.6, h),
                    (0.5 - 0.12 * ratio, 0.65),
                    (0.5 + 0.12 * ratio, 0.65),
                    (0.38, 0.92),
                    (0.62, 0.92),
                ),
                strict=True,
            ):
                pts[j] = NS(x=x, y=y, visibility=1.0, presence=None)
            pose = NS(
                meta=NS(
                    width=640,
                    height=480,
                    t_ms=1000 + round(i * 1000 / 30),
                    frame_id=30 + i,
                ),
                landmarks=pts,
                view="front",
                view_source="manual",
                tracking_status="tracked",
            )
            self.pairs.append((pose, NS(active_rep_id="q", can_count=True)))

    def test_context_binding_timeline_and_observed_excursion(self):
        self.assertEqual(
            evaluate(self.pairs, self.rep, self.ctx, self.rules, True).verdict, "fail"
        )
        self.assertEqual(
            evaluate(self.pairs, self.rep, self.ctx, self.rules, False).verdict,
            "unknown",
        )
        self.ctx.context_rev = 2
        self.assertEqual(
            evaluate(self.pairs, self.rep, self.ctx, self.rules, True).reason_code,
            "KNEE_REFERENCE_CONTEXT_MISMATCH",
        )
        self.ctx.context_rev = 1
        self.assertEqual(
            evaluate(
                self.pairs,
                self.rep,
                self.ctx,
                replace(self.rules, experimental_rules_enabled=False),
                True,
            ).reason_code,
            "RULE_NOT_VALIDATED",
        )
        self.assertEqual(
            evaluate(
                self.pairs,
                self.rep,
                self.ctx,
                replace(
                    self.rules,
                    squat_knee_reference=replace(self.ref, second_end_frame=30),
                ),
                True,
            ).verdict,
            "unknown",
        )
        poses = [p for p, _ in self.pairs]
        self.assertEqual(
            bottom_ratio(poses[:4] + poses[5:], self.rules)[2],
            "UNSUPPORTED_KNEE_REFERENCE_TIMELINE",
        )
        for p in poses:
            p.landmarks = poses[0].landmarks
        self.assertEqual(
            bottom_ratio(poses, self.rules)[2], "INCOMPLETE_KNEE_EXCURSION"
        )

    def test_config_round_trip_and_unchanged_earlier_digest(self):
        data = self.cfg.to_dict()
        self.assertNotIn("squat_knee_reference", data["rules"])
        self.assertNotIn("pushup_range_grouped_supplement", data["rules"])
        self.assertEqual(
            self.cfg.digest(),
            json.loads((EVIDENCE / "side_final.json").read_bytes())["configuration"],
        )
        opt = replace(self.cfg, rules=self.rules)
        self.assertEqual(config_from_dict(opt.to_dict()), opt)
        self.assertEqual(
            definitions(opt)["squat_knee_alignment"].check_version, "1.4.0"
        )
        with self.assertRaises(ValueError):
            replace(self.ref, first_end_frame=22)
        with self.assertRaises(ValueError):
            replace(self.ref, second_spacing=float("nan"))

    def test_cross_source_limit_has_an_independent_version_and_preserves_the_recorded_fits(
        self,
    ):
        fixed = load_config(EVIDENCE / "example_knee.json")
        fitted = load_config(EVIDENCE / "example_knee_transfer.json")
        self.assertNotIn(
            "fail_fraction", fixed.to_dict()["rules"]["squat_knee_reference"]
        )
        self.assertEqual(fitted.rules.squat_knee_reference.fail_fraction, 0.75)
        self.assertEqual(config_from_dict(fitted.to_dict()), fitted)
        self.assertNotEqual(fixed.digest(), fitted.digest())
        self.assertEqual(
            definitions(fitted)["squat_knee_alignment"].check_version, "1.5.0"
        )
        self.assertEqual(reference_band(0.79, [1.0, 1.0], 0.75)[0], "unknown")
        self.assertEqual(reference_band(0.79, [1.0, 1.0])[0], "fail")
        for invalid in (True, 0, 0.90, float("nan")):
            with self.assertRaises(ValueError):
                replace(self.ref, fail_fraction=invalid)


class FloorSupplementTests(unittest.TestCase):
    def floor_case(self, profile):
        import sys

        sys.path.insert(0, str(ROOT / "scripts"))
        from study_c_late_floor import EVIDENCE as LATE
        from study_c_late_floor import LABELS, SOURCES
        from study_c_side_pushups import (
            CHECKS,
            SetContext,
            evaluate_checks,
            load_poses,
            locked_inputs,
            rep_inputs,
        )

        cfg = load_config(ROOT / "configs" / profile)
        labels, sources = locked_inputs(LABELS, SOURCES)
        key = "b0cb41b2"
        clip = labels[key]
        frame = load_poses(LATE / "floor_poses.jsonl.gz", labels, sources)[key]
        r = clip["reps"][0]
        ctx = SetContext(
            key,
            "set",
            1,
            "pushup",
            "manual",
            "pushup_side_v1",
            CHECKS,
            cfg.digest(),
            "offline",
        )
        _, pairs, closed = rep_inputs(frame, clip, r["first"], r["last"], ctx, cfg, 1)
        return cfg, ctx, pairs, closed, evaluate_checks

    def test_trunk_supplement_requires_a_complete_observed_motion_from_the_same_rep(
        self,
    ):
        cfg, ctx, pairs, closed, assess = self.floor_case(
            "experimental_grouped_floor_trunk.json"
        )

        def trunk(frames, event=closed, rules=cfg.rules, final=True):
            return assess(frames, event, ctx, rules, final=final)[1]

        check = trunk(pairs)
        self.assertEqual(check.reason_code, "EXPERIMENTAL_GROUPED_FLOOR_TRUNK")
        self.assertEqual(
            definitions(cfg)["pushup_trunk_control"].check_version, "1.7.0"
        )
        self.assertEqual(
            (check.start_ms, check.end_ms), (closed.start_ms, closed.end_ms)
        )
        self.assertEqual(
            trunk(
                pairs, rules=replace(cfg.rules, pushup_trunk_grouped_supplement=False)
            ).verdict,
            "unknown",
        )
        self.assertEqual(trunk(pairs, final=False).verdict, "unknown")
        self.assertEqual(
            trunk(pairs, event=replace(closed, status="aborted")).verdict, "unknown"
        )
        self.assertEqual(trunk(pairs[:4] + pairs[12:]).verdict, "unknown")
        self.assertEqual(
            trunk(
                [(p, replace(m, active_rep_id="different")) for p, m in pairs]
            ).verdict,
            "unknown",
        )

    def test_wrist_limited_shallow_still_requires_three_phases_and_supported_movement(
        self,
    ):
        cfg, ctx, pairs, closed, evaluate_checks = self.floor_case(
            "experimental_grouped_floor_range.json"
        )

        def arm(samples, event=closed, final=True):
            return evaluate_checks(samples, event, ctx, cfg.rules, final=final)[0]

        self.assertEqual(arm(pairs).reason_code, "EXPERIMENTAL_GROUPED_FLOOR_RANGE")
        self.assertEqual(arm(pairs, final=False).verdict, "unknown")
        self.assertEqual(
            arm(pairs, replace(closed, status="aborted")).verdict, "unknown"
        )
        fixed = [(replace(p, landmarks=pairs[0][0].landmarks), m) for p, m in pairs]
        self.assertNotEqual(arm(fixed).reason_code, "EXPERIMENTAL_GROUPED_FLOOR_RANGE")
        changed = [
            (replace(p, view_source="estimated", view_confidence=0.05), m)
            for p, m in pairs
        ]
        self.assertEqual(arm(changed).verdict, "unknown")
        self.assertEqual(
            arm([(p, replace(m, phase="lowering")) for p, m in pairs]).verdict,
            "unknown",
        )
