"""Personal-reference behavior, reference scope and conservative pass regressions."""
from dataclasses import replace
import math
from pathlib import Path
import sys
import unittest

sys.path.append(str(Path(__file__).parent/'core_regression'))
from test_rules import make_samples, context, rep
from test_squat_extensions import samples as front_samples
from movesight.coaching._core.config import RuleSettings
from movesight.coaching._core.rules import evaluate_checks
from movesight.coaching.config import CoachingConfig
from movesight.coaching.registry import definitions


def cycle(bottom=90):
    rows=make_samples([175]*6+[150]*3+[bottom]*11+[150]*3+[175]*6)
    return [(p,replace(m,phase='lowering' if i<9 else 'turning' if i<20 else 'rising',
                       phase_started_ms=0 if i<9 else 450 if i<20 else 1000))
            for i,(p,m) in enumerate(rows)]


def settings(**changes):
    base=RuleSettings(experimental_rules_enabled=True,squat_depth_mode='personal_excursion',
        squat_depth_reference_ratio=.29,squat_depth_reference_id='confirmed-reference-fixture',
        squat_depth_reference_view='left_side',squat_depth_reference_aspect_ratio=640/360)
    return replace(base,**changes)


def assess(rows,cfg=None):
    return evaluate_checks(rows,rep(rows),context(),cfg or settings())[0]


class PersonalDepthTests(unittest.TestCase):
    def test_correct_shallow_and_intermediate_cycles_have_three_states(self):
        self.assertEqual(assess(cycle(90)).verdict,'pass')
        self.assertEqual(assess(cycle(130)).verdict,'fail')
        self.assertEqual(assess(cycle(110)).verdict,'unknown')

    def test_absent_reference_or_provenance_abstains(self):
        for name in ('squat_depth_reference_ratio','squat_depth_reference_id',
                     'squat_depth_reference_view','squat_depth_reference_aspect_ratio'):
            with self.subTest(name=name):
                self.assertEqual(assess(cycle(),settings(**{name:None})).reason_code,
                                 'PERSONAL_DEPTH_REFERENCE_REQUIRED')

    def test_wrong_side_or_aspect_ratio_abstains(self):
        for changes in ({'squat_depth_reference_view':'right_side'},
                        {'squat_depth_reference_aspect_ratio':1.0}):
            with self.subTest(changes=changes):
                self.assertEqual(assess(cycle(),settings(**changes)).reason_code,
                                 'PERSONAL_DEPTH_REFERENCE_MISMATCH')

    def test_same_aspect_resolution_change_is_not_a_new_excursion(self):
        rows=cycle(130)
        changed=[]
        for i,(p,m) in enumerate(rows):
            meta=replace(p.meta,width=1280,height=720) if i<9 or i>=20 else p.meta
            changed.append((replace(p,meta=meta),replace(m,meta=meta)))
        before,after=assess(rows),assess(changed)
        self.assertEqual(after.verdict,'fail')
        self.assertEqual(before.metrics,after.metrics)

    def test_uniform_image_translation_scale_and_mirroring_preserve_verdict(self):
        for bottom in (90,110,130):
            original=cycle(bottom)
            changed=[]
            for p,m in original:
                points=tuple(replace(pt,x=.8-pt.x*.6,y=.2+pt.y*.6) if pt else None
                             for pt in p.landmarks)
                changed.append((replace(p,landmarks=points),m))
            self.assertEqual(assess(changed).verdict,assess(original).verdict)

    def test_turning_only_clip_has_no_extension_reference(self):
        rows=[(p,replace(m,phase='turning',phase_started_ms=0)) for p,m in cycle()]
        self.assertEqual(assess(rows).reason_code,'INSUFFICIENT_EXTENSION_REFERENCE')

    def test_short_ends_cannot_supply_a_reference(self):
        rows=make_samples([90]*3)
        self.assertEqual(assess(rows).verdict,'unknown')

    def test_blind_turning_window_cannot_prove_shallow_motion(self):
        rows=cycle(130)
        for i in (13,14):
            p,m=rows[i]; points=list(p.landmarks); points[25]=None
            rows[i]=(replace(p,landmarks=tuple(points)),m)
        self.assertEqual(assess(rows).reason_code,'TURNING_WINDOW_UNOBSERVED')

    def test_no_provisional_or_aborted_depth_score(self):
        rows=cycle(130)
        self.assertEqual(evaluate_checks(rows,rep(rows),context(),settings(),final=False)[0].reason_code,
                         'WAITING_FOR_REP_END')
        self.assertEqual(evaluate_checks(rows,rep(rows,status='aborted'),context(),settings())[0].reason_code,
                         'EVALUATION_INCOMPLETE')

    def test_ratio_metrics_and_definition_are_versioned(self):
        result=assess(cycle(130))
        ratios=[m for m in result.metrics if 'relative_excursion_deficit' in m.code]
        self.assertEqual(len(ratios),2)
        self.assertTrue(all(m.unit=='ratio' for m in ratios))
        item=definitions(CoachingConfig(rules=settings()))['squat_depth']
        self.assertEqual((item.check_version,item.unit),('1.2.0','ratio'))
        self.assertEqual(definitions(CoachingConfig())['squat_depth'].check_version,'1.1.0')

    def test_default_safety_gate_still_precedes_personal_mode(self):
        self.assertEqual(assess(cycle(130),settings(experimental_rules_enabled=False)).reason_code,
                         'RULE_NOT_VALIDATED')

    def test_invalid_personal_settings_are_rejected(self):
        for change in ({'squat_depth_reference_ratio':0}, {'squat_depth_reference_ratio':float('nan')},
                       {'squat_depth_reference_id':''}, {'squat_depth_reference_view':'front'},
                       {'squat_depth_mode':'automatic'}, {'squat_depth_deficit_pass_max':.5},
                       {'squat_knee_conservative_pass':1}):
            with self.subTest(change=change),self.assertRaises(ValueError):
                settings(**change)


class ConservativeKneeTests(unittest.TestCase):
    def test_sustained_intermediate_deviation_is_not_hidden_by_good_majority(self):
        rows=front_samples('squat_knee_alignment',[0]*14+[15]*3+[0]*14)
        base=RuleSettings(experimental_rules_enabled=True,squat_knee_pass_max_ratio=.12)
        ctx=context(('squat_knee_alignment',))
        self.assertEqual(evaluate_checks(rows,rep(rows),ctx,base)[0].verdict,'pass')
        result=evaluate_checks(rows,rep(rows),ctx,replace(base,squat_knee_conservative_pass=True))[0]
        self.assertEqual((result.verdict,result.reason_code),('unknown','UNRESOLVED_ALIGNMENT_DEVIATION'))

    def test_clear_pass_and_fail_are_preserved(self):
        for value,expected in ((0,'pass'),(50,'fail')):
            rows=front_samples('squat_knee_alignment',[value]*6)
            result=evaluate_checks(rows,rep(rows),context(('squat_knee_alignment',)),
                RuleSettings(experimental_rules_enabled=True,squat_knee_conservative_pass=True))[0]
            self.assertEqual(result.verdict,expected)


if __name__=='__main__':
    unittest.main()
