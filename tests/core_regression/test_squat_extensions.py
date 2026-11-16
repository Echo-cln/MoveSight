import math
import unittest
from dataclasses import replace
from movesight.coaching._core.contracts.reference import AnalysisContext, FrameMeta, Landmark, MotionFrame, PoseFrame
from movesight.coaching._core.config import RuleSettings
from movesight.coaching._core.rules import evaluate_checks
if __package__:
    from .test_rules import context, rep
else:  # C's legacy direct-module fixture import also remains supported.
    from test_rules import context, rep


def samples(check,values,*,mirror=False):
    ctx=context((check,)); result=[]
    for i,value in enumerate(values):
        points=[None]*33
        def put(j,x,y):
            points[j]=Landmark((800-x if mirror else x)/800,y/400,0,.95,.95)
        if check=="squat_torso_control":
            put(23,300,220)
            put(11,300+120*math.sin(math.radians(value)),220-120*math.cos(math.radians(value)))
            view="left_side"
        else:
            for j,x,y in [(23,320,160),(24,480,160),(27,300,360),(28,500,360)]: put(j,x,y)
            put(25,320+value,250)
            put(26,480-value if check=="squat_knee_alignment" else 480,250)
            view="front"
        meta=FrameMeta("1.0.1","session",i,i*50,800,400,i*50*1000000)
        analysis=AnalysisContext(ctx)
        pose=PoseFrame(meta,tuple(points),"tracked",view,"manual",None,(),analysis)
        motion=MotionFrame(meta,"set","squat","lowering" if i<3 else "turning",0,"rep",0,True,(),None,None,analysis)
        result.append((pose,motion))
    return result


class ExtensionTests(unittest.TestCase):
    def assess(self,check,values,**kwargs):
        rows=samples(check,values,**kwargs)
        return evaluate_checks(rows,rep(rows),context((check,)),RuleSettings(experimental_rules_enabled=True))[0]

    def test_stable_initial_torso_then_large_rotation_fails(self):
        self.assertEqual(self.assess("squat_torso_control",[0,0,0,55,55,55]).verdict,"fail")

    def test_torso_uses_relative_rotation_not_camera_vertical(self):
        self.assertEqual(self.assess("squat_torso_control",[35]*6).verdict,"pass")

    def test_torso_baseline_works_at_30_fps(self):
        rows=samples("squat_torso_control",[0]*5+[55]*5)
        rows=[(replace(p,meta=replace(p.meta,t_ms=round(i*1000/30))),
               replace(m,meta=replace(m.meta,t_ms=round(i*1000/30))))
              for i,(p,m) in enumerate(rows)]
        result=evaluate_checks(rows,rep(rows),context(("squat_torso_control",)),
                               RuleSettings(experimental_rules_enabled=True))[0]
        self.assertEqual(result.verdict,"fail")

    def test_missing_initial_baseline_cannot_be_replaced_by_later_pose(self):
        rows=samples("squat_torso_control",[0]*3+[55]*5)
        p,m=rows[0]
        rows[0]=(replace(p,landmarks=(None,)*33),m)
        result=evaluate_checks(rows,rep(rows),context(("squat_torso_control",)),
                               RuleSettings(experimental_rules_enabled=True))[0]
        self.assertEqual(result.reason_code,"INSUFFICIENT_BASELINE")

    def test_late_first_observation_cannot_define_the_initial_torso_baseline(self):
        rows=samples("squat_torso_control",[0]*8)
        rows=[(replace(p,meta=replace(p.meta,t_ms=p.meta.t_ms+200)),
               replace(m,meta=replace(m.meta,t_ms=m.meta.t_ms+200))) for p,m in rows]
        result=evaluate_checks(rows,rep(rows),context(("squat_torso_control",)),
                               RuleSettings(experimental_rules_enabled=True))[0]
        self.assertEqual((result.verdict,result.reason_code),("unknown","INSUFFICIENT_BASELINE"))

    def test_unstable_initial_torso_has_no_invented_baseline(self):
        result=self.assess("squat_torso_control",[0,15,30,55,55,55])
        self.assertEqual((result.verdict,result.reason_code),("unknown","UNSTABLE_BASELINE"))

    def test_one_torso_spike_is_not_sustained_failure(self):
        self.assertNotEqual(self.assess("squat_torso_control",[0,0,0,55,0,0]).verdict,"fail")

    def test_frontal_knee_inward_projection(self):
        self.assertEqual(self.assess("squat_knee_alignment",[0]*6).verdict,"pass")
        self.assertEqual(self.assess("squat_knee_alignment",[50]*6).verdict,"fail")

    def test_frontal_measurement_is_mirror_invariant(self):
        normal=self.assess("squat_knee_alignment",[50]*6)
        mirrored=self.assess("squat_knee_alignment",[50]*6,mirror=True)
        self.assertEqual(normal.verdict,mirrored.verdict)
        self.assertAlmostEqual(normal.metrics[0].value,mirrored.metrics[0].value)

    def test_symmetry_observes_both_legs(self):
        self.assertEqual(self.assess("squat_symmetry",[0]*6).verdict,"pass")
        self.assertEqual(self.assess("squat_symmetry",[50]*6).verdict,"fail")

    def test_frontal_check_refuses_side_view_even_with_all_joints(self):
        rows=[(replace(p,view="left_side"),m) for p,m in samples("squat_symmetry",[0]*6)]
        result=evaluate_checks(rows,rep(rows),context(("squat_symmetry",)),RuleSettings(experimental_rules_enabled=True))[0]
        self.assertEqual(result.reason_code,"UNSUPPORTED_VIEW")

    def test_missing_one_leg_is_unknown_not_symmetric(self):
        rows=samples("squat_symmetry",[0]*6)
        for i,(pose,motion) in enumerate(rows):
            points=list(pose.landmarks); points[26]=None
            rows[i]=(replace(pose,landmarks=tuple(points)),motion)
        result=evaluate_checks(rows,rep(rows),context(("squat_symmetry",)),RuleSettings(experimental_rules_enabled=True))[0]
        self.assertEqual(result.reason_code,"LOW_VISIBILITY")
