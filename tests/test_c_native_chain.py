"""Regressions for the opt-in final posture rule and its person-held-out public replay."""

import json
import sys
import unittest
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from replay_c_native_floor import floor, public_closed, public_final, sample_inputs

from movesight.coaching._core.rules import floor_chain
from movesight.coaching.registry import definitions


class NativeChainTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = floor.load_config(
            ROOT / "configs/experimental_chain_floor_trunk.json"
        )
        cls.old = floor.load_config(
            ROOT / "configs/experimental_phase_floor_trunk.json"
        )
        cls.ctx, cls.pairs, cls.close, cls.next_input = sample_inputs(cls.cfg)
        cls.before = floor.evaluate_checks(
            cls.pairs, cls.close, cls.ctx, cls.old.rules
        )[1]

    def test_final_public_event_uses_same_side_and_continuous_support(self):
        result = public_final(
            self.ctx, self.pairs, self.close, self.cfg, "pushup_trunk_control"
        )
        self.assertEqual(self.before.verdict, "pass")
        self.assertEqual(
            (result.verdict, result.reason_code),
            ("fail", "EXPERIMENTAL_FLOOR_CHAIN_ALIGNMENT"),
        )
        self.assertEqual((result.start_ms, result.end_ms), (16067, 16201))
        (metric,) = result.metrics
        self.assertEqual(metric.landmark_ids, (7, 11, 23, 25, 27, 29))
        self.assertEqual(metric.code, "floor_trunk_agreement_pike_probability")
        self.assertAlmostEqual(metric.value, 0.87271226635)
        for rules, expected in ((self.old.rules, "1.8.0"), (self.cfg.rules, "1.9.0")):
            item = definitions(replace(self.cfg, rules=rules))["pushup_trunk_control"]
            self.assertEqual(item.check_version, expected)
        self.assertEqual(
            self.old.digest(),
            "e775bb4638e394ad6bda87bd88d3c7c923ac005eebcaf89d327ba1da988f311c",
        )
        self.assertNotIn("pushup_trunk_chain_agreement", self.old.to_dict()["rules"])
        with self.assertRaises(ValueError):
            replace(self.cfg.rules, pushup_trunk_phase_correction=False)
        with self.assertRaises(ValueError):
            replace(self.cfg.rules, pushup_trunk_chain_agreement=1)

    def test_both_real_closing_frames_request_general_alignment_including_the_false_alarm(
        self,
    ):
        for reference in ("straight", "pike"):
            ctx, pairs, close, next_input = sample_inputs(self.cfg, reference)
            final, requests = public_closed(ctx, pairs, close, self.cfg, next_input)
            check = next(
                c for c in final.checks if c.check_id == "pushup_trunk_control"
            )
            self.assertEqual(
                check, public_final(ctx, pairs, close, self.cfg, "pushup_trunk_control")
            )
            self.assertEqual([f.template_id for f in requests], ["pushup_alignment_v1"])

    def test_incompatible_views_clocks_and_placeholders_preserve_the_previous_verdict(
        self,
    ):
        def change_joints(f):
            return [
                (
                    replace(
                        p,
                        landmarks=tuple(
                            f(i, j) if j else None for i, j in enumerate(p.landmarks)
                        ),
                    ),
                    m,
                )
                for p, m in self.pairs
            ]

        conditions = (
            [(replace(p, view="front"), m) for p, m in self.pairs],
            [
                (replace(p, view_source="estimated", view_confidence=0.2), m)
                for p, m in self.pairs
            ],
            [(p, replace(m, active_rep_id="other-rep")) for p, m in self.pairs],
            self.pairs[:4] + self.pairs[5:],
            change_joints(lambda _, j: replace(j, z=0.0)),
            change_joints(lambda _, j: replace(j, z=1e308)),
            change_joints(lambda i, j: None if i in (7, 8) else j),
            change_joints(lambda i, j: replace(j, presence=None) if i in (7, 8) else j),
        )
        for pairs in conditions:
            self.assertIs(
                floor_chain.supplement(self.before, pairs, self.close, self.cfg.rules),
                self.before,
            )
        for close in (
            replace(self.close, status="aborted"),
            replace(self.close, end_ms=None),
        ):
            self.assertIs(
                floor_chain.supplement(self.before, self.pairs, close, self.cfg.rules),
                self.before,
            )
        ready = replace(self.before, verdict="fail")
        self.assertIs(
            floor_chain.supplement(ready, self.pairs, self.close, self.cfg.rules), ready
        )
        a, b = [
            floor.evaluate_checks(self.pairs, self.close, self.ctx, s, final=False)
            for s in (self.cfg.rules, self.old.rules)
        ]
        self.assertEqual(a, b)

    def test_signs_or_missing_frames_must_not_be_combined_across_time(self):
        self.assertIsNone(
            floor_chain.sustained([0, 50, 100, 150], [0.9, None, 0.9, 0.9])
        )
        self.assertIsNone(floor_chain.sustained([0, 50, 180, 230], [0.9] * 4))
        self.assertEqual(
            floor_chain.sustained([0, 50, 100], [0.94, 0.81, 0.89]), (0.81, 0, 101)
        )
        self.assertLess(
            floor_chain.sustained(
                [0, 50, 100],
                [min(a, b) for a, b in zip([0.99, 0.99, 0.4], [0.4, 0.99, 0.99])],
            )[0],
            0.8,
        )

    def test_metric_denominators_and_cross_person_scores_come_from_public_events(self):
        e = ROOT / "docs/C/evidence/effectiveness"
        study = json.loads((e / "floor_chain_public.json").read_bytes())
        self.assertEqual(study["public_differences"], [])
        rep = study["rows"]["mendeley"]
        self.assertEqual(len(rep), len({(r["clip"], *r["frames"]) for r in rep}))
        self.assertEqual(len(study["fold_parameter_sha256"]), 20)
        t = study["tables"]["mendeley"]["held"]
        self.assertEqual(
            (len(rep), t["false_positive"], t["wrong_pass"], t["rejected_known"]),
            (276, 6, 17, 4),
        )
        self.assertEqual(
            t["confusion"]["fail"], dict(fail=71, unknown=3, **{"pass": 17})
        )
        self.assertAlmostEqual(t["macro_f1"], 0.86492673992674)
        self.assertEqual(
            sum(len(v) for k, v in study["rows"].items() if k != "mendeley"), 28
        )
        self.assertTrue(
            all(
                r["reference_prediction"] == r.get("held", r["release"])["verdict"]
                for rows in study["rows"].values()
                for r in rows
            )
        )


class CachedKneeEvidenceTests(unittest.TestCase):
    def test_cutoff_ceiling_uses_all_known_repetitions_and_keeps_rejections(self):
        e = ROOT / "docs/C/evidence/effectiveness"
        study = json.loads((e / "knee_prior_score_limits.json").read_bytes())
        known = [
            (r["reference"], r["peaks"]["mixed"])
            for r in study["rows"]
            if r["reference"] != "unknown"
        ]
        self.assertEqual(
            [sum(ref == k for ref, _ in known) for k in ("fail", "pass")], [27, 90]
        )
        # The class F1 terms depend separately on the high and low cutoff.
        # A missing measurement enters its reference-class denominator.
        limits = sorted(
            {-1.0, 0.5, 1.0, *(v["value"] for _, v in known if v["value"] is not None)}
        )
        best = best_pass = 0.0
        for cutoff in limits:
            passed = [
                ref
                for ref, v in known
                if v["complete"] and v["value"] is not None and v["value"] <= cutoff
            ]
            best_pass = max(best_pass, 2 * passed.count("pass") / (90 + len(passed)))
            if cutoff >= 0.5:
                failed = [
                    ref
                    for ref, v in known
                    if v["value"] is not None and v["value"] > cutoff
                ]
                best = max(
                    best,
                    (best_pass + 2 * failed.count("fail") / (27 + len(failed))) / 2,
                )
        observed = study["retrospective_cutoff_limits"]["mixed"]["development"]
        self.assertAlmostEqual(best, observed["macro_f1"])
        self.assertEqual(
            (observed["false_positive"], observed["localized_error_decisions"]), (6, 4)
        )
        self.assertAlmostEqual(best, 0.6921052631578948)
        for r in [*study["rows"], *study["cached_rows"]]:
            self.assertTrue(all(end < r["frames"][0] for _, end in r["earlier"]))

    def test_ambiguous_clock_control_only_counts_normality_true_at_every_offset(self):
        e = ROOT / "docs/C/evidence/effectiveness"
        check = json.loads((e / "knee_clock_invariant_control.json").read_bytes())
        self.assertFalse(check["clock"]["accepted"])
        self.assertNotIn("Capital/01", check["fit_subjects"])
        table = json.loads((e / "scoreboard.json").read_bytes())
        sides = table["supplementary"]["squat_symmetry_same_depth_controls"][
            "paired_optical_reference_by_more_flexed_knee"
        ]
        self.assertEqual(
            sides["left"], {"repetitions": 7, "by_person": {"REHAB24/8": 7}}
        )
        self.assertEqual(
            (sides["right"]["repetitions"], len(sides["right"]["by_person"])), (20, 4)
        )
        inventory = json.loads(
            (e / "capital_squat_reference_inventory.json").read_bytes()
        )
        self.assertEqual(len(inventory["people"]), 19)
        self.assertEqual(
            inventory["optical_counts"], {"fail": 23, "pass": 424, "unknown": 152}
        )
        self.assertEqual(inventory["positive_people_without_prior_paired_positive"], [])
        self.assertEqual(
            sum(len(person["rows"]) for person in inventory["people"].values()), 599
        )
        for r in check["rows"]:
            self.assertEqual(sum(r["offset_counts"].values()), 301)
            self.assertEqual(
                r["reference"] == "pass", r["offset_counts"] == {"pass": 301}
            )
        result = check["tables"]["mixed_calibrated"]
        self.assertIsNone(result["macro_f1"])
        self.assertEqual(
            (
                result["known_reference"],
                result["unknown_reference"],
                result["false_positive"],
                result["rejected_known"],
            ),
            (5, 4, 0, 0),
        )

    def test_paired_optical_windows_exclude_test_people_and_keep_old_and_new_cycles_distinct(
        self,
    ):
        e = ROOT / "docs/C/evidence/effectiveness"
        clock = json.loads((e / "squat_clock_confirmation.json").read_bytes())
        self.assertEqual(
            sorted(r["held_lag"]["lag_frames"] for r in clock["rows"]), [-1] + [0] * 30
        )
        self.assertEqual(clock["summary"]["non_knee_clock"]["sustained_signed_hits"], 0)
        tail = json.loads((e / "knee_cached_tail.json").read_bytes())
        self.assertEqual(tail["optical_counts"], {"fail": 3, "pass": 29, "unknown": 2})
        primary = {(r["person"], *r["optical_frames"]) for r in tail["rows"]}
        diagnostic = json.loads((e / "knee_cached_optical_windows.json").read_bytes())
        front = {
            (r["person"], *r["optical_frames"]): r
            for r in diagnostic["rows"]
            if r["view"] == "front"
        }
        side = {
            (r["person"], *r["optical_frames"]): r
            for r in diagnostic["rows"]
            if r["view"] == "side"
        }
        self.assertEqual(set(front), set(side))
        self.assertEqual(len(primary | set(front)), 5)
        for k, r in front.items():
            self.assertNotIn(r["person"], diagnostic["training_people"][r["person"]])
            self.assertEqual(r["overlaps_primary"], k in primary)
            self.assertEqual(
                (r["reference"], r["methods"]["pooled"]["decision"]), ("fail", "pass")
            )
        visible = [r["methods"]["separated"] for r in side.values()]
        self.assertEqual([v["decision"] for v in visible], ["unknown"] * 3)
        self.assertEqual(sum(v["same_side_frames"] for v in visible), 6)
