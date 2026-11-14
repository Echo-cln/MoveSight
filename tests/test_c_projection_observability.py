"""Resolved image geometry and missing turning evidence, not fitness accuracy."""
from dataclasses import replace
from pathlib import Path
import sys
import unittest

sys.path.append(str(Path(__file__).parent/'core_regression'))
from test_rules import make_samples, context, rep
from movesight.coaching.geometry import angle_degrees, projected_angle_observable
from movesight.coaching.config import RuleSettings, CoachingConfig
from movesight.coaching._core.rules import evaluate_checks
from movesight.coaching.projection_audit import _decision
from movesight.coaching.registry import definitions


class ProjectionObservabilityTests(unittest.TestCase):
    def test_computable_angle_can_still_have_an_unresolved_segment(self):
        points=((10.,0.),(0.,0.),(0.,100.))
        self.assertEqual(angle_degrees(*points),90)
        self.assertFalse(projected_angle_observable(*points))

    def test_scale_translation_and_reflection_preserve_ratio_above_pixel_floor(self):
        for short,expected in ((10,False),(60,True)):
            for scale in (1.,2.,5.):
                points=[(500-scale*x,30+scale*y) for x,y in ((short,0),(0,0),(0,100))]
                self.assertEqual(projected_angle_observable(*points),expected)

    def test_absolute_pixel_floor_and_nonfinite_segments_abstain(self):
        for points in (((1,0),(0,0),(0,1)),((float('nan'),0),(0,0),(0,100)),((0,0),(0,0),(0,100))):
            self.assertFalse(projected_angle_observable(*points))

    def test_straight_resolved_chain_is_not_rejected_for_its_angle(self):
        self.assertTrue(projected_angle_observable((-100,0),(0,0),(100,0)))

    def test_canonical_range_uses_observation_gate_and_reason(self):
        rows=make_samples([90]*6,'pushup_range');changed=[]
        for p,m in rows:
            pts=list(p.landmarks);a,b=pts[11],pts[13]
            pts[11]=replace(a,x=b.x+.1*(a.x-b.x),y=b.y+.1*(a.y-b.y))
            changed.append((replace(p,landmarks=tuple(pts)),m))
        cfg=RuleSettings(experimental_rules_enabled=True)
        self.assertEqual(evaluate_checks(changed,rep(changed),context(('pushup_range',)),cfg)[0].verdict,'pass')
        result=evaluate_checks(changed,rep(changed),context(('pushup_range',)),replace(cfg,projection_observability_enabled=True))[0]
        self.assertEqual((result.verdict,result.reason_code),('unknown','UNRESOLVED_PROJECTED_SEGMENT'))

    def test_canonical_safety_gate_stays_closed(self):
        rows=make_samples([90]*6,'pushup_range')
        result=evaluate_checks(rows,rep(rows),context(('pushup_range',)),RuleSettings(projection_observability_enabled=True))[0]
        self.assertEqual(result.reason_code,'RULE_NOT_VALIDATED')

    def test_missing_bottom_does_not_relocate_to_an_observable_window(self):
        cfg=RuleSettings(experimental_rules_enabled=True,projection_observability_enabled=True)
        raw=[90.]*6+[60.]*9+[90.]*6
        censored=[90.]*6+[None]*9+[90.]*6
        # Re-localizing on censored measurements would pick the first 90-degree
        # window and incorrectly pass. Preserve the original bottom instead.
        result=_decision(censored,100,range_rule=True,settings=cfg,phase_values=raw)
        self.assertEqual(result['verdict'],'unknown')

    def test_long_unobserved_trunk_interval_cannot_hide_behind_coverage(self):
        cfg=RuleSettings(experimental_rules_enabled=True,projection_observability_enabled=True)
        values=[180.]*20+[None]*6+[180.]*20
        result=_decision(values,0,range_rule=False,settings=cfg)
        self.assertEqual((result['verdict'],result['reason']),('unknown','OBSERVATION_WINDOW_UNOBSERVED'))

    def test_gate_configuration_is_validated_and_definitions_versioned(self):
        for changes in ({'projection_observability_enabled':1},{'min_angle_segment_ratio':0},
                        {'min_angle_segment_ratio':float('nan')},{'min_angle_segment_ratio':1.1}):
            with self.assertRaises(ValueError):RuleSettings(**changes)
        cfg=CoachingConfig(rules=RuleSettings(projection_observability_enabled=True))
        self.assertEqual(definitions(cfg)['pushup_range'].check_version,'1.3.0')
        self.assertEqual(definitions(CoachingConfig())['pushup_range'].check_version,'1.1.0')

    def test_personal_excursion_is_not_misregistered_as_angle_mode(self):
        cfg=CoachingConfig(rules=RuleSettings(projection_observability_enabled=True,squat_depth_mode='personal_excursion'))
        item=definitions(cfg)['squat_depth']
        self.assertEqual((item.check_version,item.unit),('1.2.0','ratio'))


if __name__=='__main__':unittest.main()
