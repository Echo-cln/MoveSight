from dataclasses import replace
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT / "tests/core_regression"))
sys.path.insert(0, str(ROOT / "scripts"))
from test_rules import context, make_samples, rep
from movesight.coaching._core.rules import evaluate_checks
from movesight.coaching.config import CoachingConfig, RuleSettings, load_config
from movesight.coaching.geometry import shoulder_span_to_torso
from movesight.coaching.registry import definitions


def samples(angle, *, right=False, offset=.1, far_change=None):
    result = []
    for p, m in make_samples([angle] * 8, "pushup_trunk_control"):
        points = list(p.landmarks)
        if right:
            for old, new in ((11, 12), (23, 24), (27, 28)):
                points[new], points[old] = points[old], None
        near, hip, far = (12, 24, 11) if right else (11, 23, 12)
        a, b = points[near], points[hip]
        other = replace(a, x=a.x + (b.x - a.x) * offset, y=a.y + (b.y - a.y) * offset)
        points[far] = far_change(other) if far_change else other
        result.append((replace(p, landmarks=tuple(points), view="right_side" if right else "left_side"), m))
    return result


def score(rows, cfg, final=True):
    return evaluate_checks(rows, rep(rows), context(("pushup_trunk_control",)), cfg, final=final)[0]


class TrunkViewTests(unittest.TestCase):
    def setUp(self):
        self.cfg = RuleSettings(experimental_rules_enabled=True, pushup_trunk_max_shoulder_span_ratio=1.)

    def test_true_side_both_sides_retain_observable_pass_and_fail(self):
        for right in (True, False):
            self.assertEqual(score(samples(175, right=right), self.cfg).verdict, "pass")
            self.assertEqual(score(samples(140, right=right), self.cfg).verdict, "fail")

    def test_threshold_inclusive_for_early_and_final_scoring(self):
        for factor in (1., 1.3):
            rows = samples(140, offset=factor)
            for final in (False, True):
                check = score(rows, self.cfg, final)
                self.assertEqual((check.verdict, check.reason_code), ("unknown", "UNRESOLVED_TRUNK_PROJECTION"))
                metric = next(m for m in check.metrics if m.code == "maximum_projected_shoulder_span_to_near_torso")
                self.assertAlmostEqual(metric.value, factor)
                self.assertEqual(metric.landmark_ids, (11, 12, 23))
        self.assertEqual(score(samples(140, offset=.99), self.cfg, False).verdict, "fail")

    def test_far_shoulder_must_be_observed(self):
        for change, reason in ((lambda p: None, "LOW_VISIBILITY"), (lambda p: replace(p, visibility=.2), "LOW_VISIBILITY"),
                               (lambda p: replace(p, presence=.1), "LOW_PRESENCE"), (lambda p: replace(p, x=-.2), "JOINT_OUT_OF_FRAME")):
            self.assertEqual(score(samples(140, far_change=change), self.cfg).reason_code, reason)
        row = score(samples(140, far_change=lambda p: replace(p, presence=None)), self.cfg)
        self.assertEqual(row.verdict, "fail")
        self.assertIsNone(row.confidence)

    def test_use_pixels_and_reject_unresolved_torso_length(self):
        a, b, c = (100, 200), (100, 250), (200, 200)
        self.assertEqual(shoulder_span_to_torso(a, b, c, 5), .5)
        self.assertEqual(shoulder_span_to_torso((600, 200), (600, 250), (500, 200), 5), .5)
        for far, hip in ((None, c), (b, a), ((float("nan"), 200), c), (b, (103, 200))):
            self.assertIsNone(shoulder_span_to_torso(a, far, hip, 5))
        rows = []
        for pose, motion in samples(140):
            points = list(pose.landmarks)
            points[12] = replace(points[11], y=points[11].y+.15)
            rows.append((replace(pose, landmarks=tuple(points)), motion))
        # On 640x360 the shoulder span is 54 px vs 72 px in the near torso.
        self.assertEqual(score(rows, self.cfg).verdict, "fail")

    def test_unrelated_range_works_without_a_far_shoulder(self):
        rows = make_samples([90] * 8, "pushup_range")
        result = evaluate_checks(rows, rep(rows), context(("pushup_range",)), self.cfg)[0]
        self.assertEqual(result.verdict, "pass")

    def test_guarded_projection_adapter_preserves_whole_rep_gap_gate(self):
        from movesight.coaching.projection_audit import _decision
        values = [140.] * 50 + [None] * 10
        outcome = _decision(values, 0, range_rule=False, settings=self.cfg)
        self.assertEqual((outcome["verdict"], outcome["reason"]), ("unknown", "TRACKING_GAP"))

    def test_explicit_config_preserves_old_wire_hash_and_default_safety(self):
        old = load_config(ROOT / "configs/experimental_projection_research.json")
        new = load_config(ROOT / "configs/experimental_trunk_view.json")
        self.assertEqual(old.digest(), "42f434d27b7c02ff3e6cd9219a5bd0424492c84f85227e7780d395db03f334cd")
        self.assertNotIn("pushup_trunk_max_shoulder_span_ratio", old.to_dict()["rules"])
        self.assertEqual(definitions(new)["pushup_trunk_control"].check_version, "1.4.0")
        self.assertEqual(definitions(old)["pushup_trunk_control"].check_version, "1.3.0")
        self.assertEqual(definitions(old)["pushup_range"], definitions(new)["pushup_range"])
        self.assertEqual(score(samples(140), CoachingConfig().rules).reason_code, "RULE_NOT_VALIDATED")
        for limit in (True, 0., float("inf"), float("nan")):
            with self.assertRaises(ValueError):
                RuleSettings(pushup_trunk_max_shoulder_span_ratio=limit)

    def test_public_check_versions_and_thresholds_follow_selected_profile(self):
        directional = load_config(ROOT / "configs/experimental_directional_trunk.json")
        caution = load_config(ROOT / "configs/experimental_floor_caution.json")
        first, second = definitions(directional), definitions(caution)
        self.assertEqual(first["pushup_trunk_control"].check_version,"1.5.0")
        self.assertEqual(second["pushup_trunk_control"].check_version,"1.6.0")
        self.assertEqual(second["pushup_range"].check_version,"1.4.0")
        self.assertEqual(first["pushup_range"].check_version,"1.3.0")
        self.assertEqual(second["pushup_trunk_control"].threshold_config["pushup_trunk_sag_min_ratio"],.045)
        self.assertEqual(second["pushup_range"].threshold_config["short_excursion_max_deg"],30)
        self.assertNotIn("pushup_floor_caution_enabled",directional.to_dict()["rules"])
        self.assertNotIn("pushup_trunk_sag_min_ratio",CoachingConfig().to_dict()["rules"])

    def test_portable_real_floor_trace_keeps_range_and_suppresses_trunk_requests(self):
        from compare_c_trunk_views import floor_scores, PORTABLE_FLOOR
        configs = {v: load_config(ROOT / "configs" / f) for v, f in (
            ("previous", "experimental_projection_research.json"), ("guarded", "experimental_trunk_view.json"))}
        rows = floor_scores(PORTABLE_FLOOR, configs)
        self.assertEqual(len(rows), 3)
        for r in rows:
            self.assertEqual(r["guarded"]["checks"]["range"], r["previous"]["checks"]["range"])
            self.assertEqual(r["guarded"]["checks"]["trunk"]["reason"], "UNRESOLVED_TRUNK_PROJECTION")
            self.assertEqual(r["previous"]["feedback_requests"], ["pushup_alignment_v1"])
            self.assertEqual(r["guarded"]["feedback_requests"], [])
