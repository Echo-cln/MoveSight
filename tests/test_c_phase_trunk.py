"""Exercise the opt-in correction and reproduce the blinded panel denominators offline."""

import hashlib
import json
import sys
import unittest
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from study_c_floor_motion import floor, load_panel

from movesight.coaching._core.rules.floor_phase_trunk import correct, midpoint_features
from movesight.coaching._core.rules.side_view import _observe
from movesight.coaching.registry import definitions


class PhaseTrunkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = floor.load_config(
            ROOT / "configs/experimental_phase_floor_trunk.json"
        )
        cls.old_cfg = floor.load_config(
            ROOT / "configs/experimental_grouped_floor_trunk.json"
        )
        labels, _, poses = load_panel("later")
        key = "21c5f083"
        cls.ctx = floor.SetContext(
            key,
            "set",
            1,
            "pushup",
            "manual",
            "pushup_side_v1",
            floor.CHECKS,
            cls.cfg.digest(),
            "offline",
        )
        _, cls.pairs, cls.close = floor.rep_inputs(
            poses[key], labels[key], 175, 188, cls.ctx, cls.cfg, 1
        )

    def test_only_explicit_profile_can_resolve_an_observed_downward_offset(self):
        prev = floor.evaluate_checks(
            self.pairs, self.close, self.ctx, self.old_cfg.rules
        )[1]
        new = floor.evaluate_checks(self.pairs, self.close, self.ctx, self.cfg.rules)[1]
        self.assertEqual(
            (prev.verdict, prev.reason_code),
            ("unknown", "UNRESOLVED_DOWNWARD_HIP_OFFSET"),
        )
        self.assertEqual(
            (new.verdict, new.reason_code),
            ("fail", "EXPERIMENTAL_FLOOR_PHASE_ALIGNMENT"),
        )
        self.assertEqual(
            definitions(self.cfg)["pushup_trunk_control"].check_version, "1.8.0"
        )
        self.assertNotIn(
            "pushup_trunk_phase_correction", self.old_cfg.to_dict()["rules"]
        )
        with self.assertRaises(ValueError):
            replace(self.cfg.rules, pushup_trunk_grouped_supplement=False)
        with self.assertRaises(ValueError):
            replace(self.cfg.rules, pushup_trunk_phase_correction=1)
        metrics = [m for m in new.metrics if m.code.endswith("_error_probability")]
        self.assertEqual(len(metrics), 3)
        self.assertGreaterEqual(sum(m.value >= 0.5 for m in metrics), 2)
        self.assertGreaterEqual(new.start_ms, self.close.start_ms)
        self.assertLessEqual(new.end_ms, self.close.end_ms)
        for changed in (
            replace(prev, reason_code="TRACKING_GAP"),
            replace(prev, verdict="pass"),
        ):
            self.assertIs(
                correct(changed, self.pairs, self.close, self.cfg.rules, _observe),
                changed,
            )

    def test_observation_and_cycle_gates_prevent_fallback(self):
        rules = self.cfg.rules
        for event in (
            replace(self.close, status="aborted"),
            replace(self.close, end_ms=None),
        ):
            self.assertIsNone(midpoint_features(self.pairs, event, rules, _observe))
        bad_phase = [(p, replace(m, phase="lowering")) for p, m in self.pairs]
        bad_view = [(replace(p, view="front"), m) for p, m in self.pairs]
        incomplete = self.pairs[:3] + self.pairs[8:]
        obscured = [
            (replace(p, landmarks=(None,) * 33), m) if m.phase == "turning" else (p, m)
            for p, m in self.pairs
        ]
        for bad in (bad_phase, bad_view, incomplete, obscured):
            self.assertIsNone(midpoint_features(bad, self.close, rules, _observe))
        provisional = floor.evaluate_checks(
            self.pairs, self.close, self.ctx, rules, final=False
        )[1]
        self.assertNotEqual(
            provisional.reason_code, "EXPERIMENTAL_FLOOR_PHASE_ALIGNMENT"
        )

    def test_review_and_public_replay_are_paired_and_held_people_are_excluded(self):
        ev = ROOT / "docs/C/evidence/effectiveness"
        index = ev / "floor_unused_index.json"
        review = json.loads((ev / "floor_unused_review.json").read_bytes())
        self.assertEqual(
            review["index_sha256"], hashlib.sha256(index.read_bytes()).hexdigest()
        )
        indexed = {r["alias"]: r for r in json.loads(index.read_bytes())["rows"]}
        expected = {}
        for r in review["rows"]:
            i = indexed.pop(r["alias"])
            if r["first"] is None:
                continue
            self.assertTrue(
                {r["first"], r["bottom"], r["last"], *r["trunk_frames"]}
                <= set(i["shown"])
            )
            expected[i["clip"], r["first"], r["last"]] = (i["group"], r["trunk"])
        self.assertFalse(indexed)
        study = json.loads((ev / "floor_sustained_trunk.json").read_bytes())
        for person, fits in study["folds"].items():
            for heads in fits.values():
                for model in heads.values():
                    self.assertNotIn(person, model["people"])
        result = json.loads((ev / "floor_phase_public.json").read_bytes())["panels"]
        self.assertEqual(
            [len(result[k]["rows"]) for k in ("original", "unused", "mmfit")],
            [132, 28, 6],
        )
        for r in result["unused"]["rows"]:
            self.assertEqual(
                expected.pop((r["clip"], *r["frames"])), (r["person"], r["label"])
            )
        self.assertFalse(expected)
        for batch in result.values():
            for r in batch["rows"]:
                for prefix in ("held", "public"):
                    if r[prefix + "_17"] != r[prefix + "_18"]:
                        self.assertEqual(
                            (r[prefix + "_17"], r[prefix + "_18"]), ("unknown", "fail")
                        )
                        self.assertEqual(
                            r["geometric_reason"], "UNRESOLVED_DOWNWARD_HIP_OFFSET"
                        )
        self.assertEqual(
            result["unused"]["metrics"]["held_18"]["confusion"]["fail"],
            {"fail": 8, "pass": 2},
        )
