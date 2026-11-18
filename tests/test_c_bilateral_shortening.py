from dataclasses import replace
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT / "tests/core_regression"))
from test_rules import context, make_samples, rep
from movesight.coaching._core.contracts.reference import AnalysisContext, Landmark
from movesight.coaching._core.rules import evaluate_checks
from movesight.coaching.config import CoachingConfig, RuleSettings, load_config
from movesight.coaching.registry import definitions

CTX = context(("squat_symmetry",))
SETTINGS = RuleSettings(experimental_rules_enabled=True, squat_symmetry_mode="bilateral_shortening")


def series(left=.7, right=.7, *, mirror=False, missing=(), bent_knee=False):
    samples = []
    for i, (p,m) in enumerate(make_samples([150]*25)):
        points = [None]*33
        for side, load in enumerate((left, right)):
            x = .4 + .2*side
            length = .52*(load if 8 <= i <= 16 else 1.)
            for joint, height in ((23+side, .9-length), (25+side, .9-length/2), (27+side, .9)):
                if (i,joint) not in missing:
                    lateral = x - .06 if bent_knee and joint == 25 and 8 <= i <= 16 else x
                    points[joint] = Landmark(1-lateral if mirror else lateral, height, 0., .95, .95)
        a = AnalysisContext(CTX)
        samples.append((replace(p, view="front", landmarks=tuple(points), analysis=a), replace(m, analysis=a)))
    return samples


def grade(samples, final=True, status="completed", settings=SETTINGS):
    return evaluate_checks(samples, rep(samples,status=status), CTX, settings, final=final)[0]


class BilateralShorteningTests(unittest.TestCase):
    def test_reference_normalized_results_and_evidence(self):
        for mirror in (True, False):
            self.assertEqual(grade(series(mirror=mirror)).verdict, "pass")
            result = grade(series(.58,.77,mirror=mirror,bent_knee=True))
            self.assertEqual((result.verdict,result.start_ms,result.end_ms),("fail",400,501))
            diff = next(m for m in result.metrics if m.code == "maximum_bilateral_shortening_difference")
            self.assertAlmostEqual(diff.value,.19)
            self.assertEqual(diff.unit,"ratio")
            self.assertEqual(grade(series(.665,.73)).verdict,"unknown")

    def test_conflicting_decisive_features_abstain_in_either_direction(self):
        for samples in (series(.58,.77), series(bent_knee=True)):
            check = grade(samples)
            self.assertEqual((check.verdict,check.reason_code),("unknown","FRONTAL_FEATURES_DISAGREE"))
            self.assertIsNone(check.severity)

    def test_resolution_changes_preserving_aspect_do_not_create_asymmetry(self):
        samples = series()
        for i in range(9,16):
            p,m = samples[i]
            meta = replace(p.meta, width=p.meta.width*2, height=p.meta.height*2)
            samples[i] = replace(p,meta=meta),replace(m,meta=meta)
        self.assertEqual(grade(samples).verdict,"pass")
        p,m = samples[12]
        meta = replace(p.meta,width=p.meta.width+70)
        samples[12] = replace(p,meta=meta),replace(m,meta=meta)
        self.assertEqual(grade(samples).reason_code,"VIEW_GEOMETRY_CHANGED")

    def test_load_reference_and_temporal_gates(self):
        self.assertEqual(grade(series(1.,1.)).reason_code,"INSUFFICIENT_LOADED_EVIDENCE")
        self.assertEqual(grade(series(missing=[(i,23) for i in (0,1,2)])).reason_code,
                         "INSUFFICIENT_EXTENSION_REFERENCE")
        self.assertEqual(grade(series(missing=[(i,24) for i in range(9,13)])).verdict,"unknown")
        self.assertEqual(grade(series(),final=False).reason_code,"WAITING_FOR_REP_END")
        self.assertEqual(grade(series(),status="aborted").reason_code,"EVALUATION_INCOMPLETE")
        self.assertEqual(grade(series(),settings=CoachingConfig().rules).reason_code,"RULE_NOT_VALIDATED")

    def test_changes_of_orientation_are_not_compared(self):
        samples = series()
        samples[10:14] = series(mirror=True)[10:14]
        self.assertEqual(grade(samples).reason_code,"FRONTAL_ORIENTATION_CHANGED")

    def test_only_the_opt_in_definition_and_snapshot_change(self):
        old = load_config(ROOT / "configs/experimental_trunk_view.json")
        new = load_config(ROOT / "configs/experimental_bilateral_shortening.json")
        self.assertNotIn("squat_symmetry_mode",old.to_dict()["rules"])
        self.assertEqual(old.rules.pushup_trunk_fail_max_deg,new.rules.pushup_trunk_fail_max_deg)
        self.assertEqual(definitions(new)["squat_symmetry"].check_version,"1.5.0")
        self.assertEqual(definitions(new)["pushup_range"],definitions(old)["pushup_range"])
        with self.assertRaises(ValueError):
            RuleSettings(squat_symmetry_mode="misspelled")
