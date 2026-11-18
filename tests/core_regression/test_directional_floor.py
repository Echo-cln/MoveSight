from dataclasses import replace
import unittest

from movesight.coaching._core.config import RuleSettings
from movesight.coaching._core.contracts.reference import Landmark
from movesight.coaching._core.rules import evaluate_checks
from .test_rules import context, make_samples, rep


class DirectionalFloorTests(unittest.TestCase):
    def setUp(self):
        self.settings = RuleSettings(experimental_rules_enabled=True,pushup_trunk_sag_min_ratio=.045,
                                     pushup_floor_caution_enabled=True)

    def trunk(self, offset, times, *, settings=None, missing=None):
        check = "pushup_trunk_control"
        samples = make_samples([180]*len(times),check,times=times)
        for i,(pose,motion) in enumerate(samples):
            joints = list(pose.landmarks)
            for j,x,y in ((11,.2,.5),(23,.48,.5+.6*offset*640/360),(27,.8,.5)):
                joints[j] = Landmark(x,y,0.,.95,.95)
            if i == missing:
                joints[23] = None
            samples[i] = replace(pose,landmarks=tuple(joints)),motion
        result, = evaluate_checks(samples,rep(samples),context((check,)),settings or self.settings)
        return result

    def test_directed_failure_needs_time_and_correct_sign(self):
        times = [0,50,100,150,200,250]
        hit = self.trunk(.05,times)
        self.assertEqual((hit.verdict,hit.reason_code),("fail","EXPERIMENTAL_PROJECTED_PELVIS_DROP"))
        self.assertEqual((hit.start_ms,hit.end_ms),(0,201))
        self.assertAlmostEqual(next(m.value for m in hit.metrics if "downward_hip" in m.code),.05)
        self.assertEqual(self.trunk(-.05,times).verdict,"pass")
        self.assertEqual(self.trunk(.03,times).reason_code,"UNRESOLVED_DOWNWARD_HIP_OFFSET")
        self.assertEqual(self.trunk(.01,times).verdict,"pass")

    def test_missing_frame_and_media_gap_break_the_sag_window(self):
        for times,missing in (([0,50,100,150,200,250],2),([0,50,200,250],None),([0,50,100,150],None)):
            self.assertNotEqual(self.trunk(.05,times,missing=missing).verdict,"fail")
        legacy = replace(self.settings,pushup_floor_caution_enabled=False,pushup_trunk_sag_min_ratio=None)
        self.assertEqual(self.trunk(.05,[0,50,100,150,200],settings=legacy).verdict,"pass")

    def range_result(self, phases, *, times=None, final=True, angles=None):
        check = "pushup_range"
        samples = make_samples(angles or [139,133,118,115,116,119,130,140],check,times=times)
        onset = 0
        for i,((pose,motion),phase) in enumerate(zip(samples,phases)):
            if i and phases[i-1] != phase:
                onset = pose.meta.t_ms
            samples[i] = pose,replace(motion,phase=phase,phase_started_ms=onset)
        result, = evaluate_checks(samples,rep(samples),context((check,)),self.settings,final=final)
        return result

    def test_whole_cycle_extent_resolves_only_observable_closed_shallow_reps(self):
        phases = ["lowering"]*2 + ["turning"]*4 + ["rising"]*2
        hit = self.range_result(phases)
        self.assertEqual((hit.verdict,hit.reason_code),("fail","EXPERIMENTAL_SHORT_ELBOW_EXCURSION"))
        self.assertEqual(hit.end_ms,400)
        self.assertAlmostEqual(next(m.value for m in hit.metrics if m.code=="whole_cycle_elbow_excursion"),25.)
        self.assertEqual(self.range_result(phases,final=False).verdict,"unknown")
        self.assertEqual(self.range_result(["turning"]*8).verdict,"unknown")
        self.assertEqual(self.range_result(list(reversed(phases))).verdict,"unknown")
        self.assertEqual(self.range_result(phases,times=[0,50,190,240,290,340,390,440]).verdict,"unknown")
        self.assertEqual(self.range_result(phases,angles=[170,140,118,115,116,119,130,170]).verdict,"unknown")

    def test_opt_in_profile_settings_are_validated(self):
        for invalid in (0,.3,float("nan"),True):
            with self.assertRaises(ValueError):
                replace(self.settings,pushup_trunk_sag_min_ratio=invalid)
        with self.assertRaises(ValueError):
            RuleSettings(pushup_floor_caution_enabled=True)
