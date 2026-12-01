"""Advisory candidate states and negative cases; not classifier accuracy."""
from dataclasses import replace
import unittest

from movesight.motion.candidate import ActionCandidateDetector
from movesight.motion import BaselineMotionEngine,MotionConfig
from movesight.motion.synthetic import demo_context
from test_motion_candidates import observation


class CandidateStatusTests(unittest.TestCase):
    def test_default_candidate_is_enabled_but_never_changes_selected_strategy(self):
        ctx=demo_context('pushup')
        b=BaselineMotionEngine();b.reset(ctx)
        for n in range(50):
            pose=observation('squat',n)
            result=b.process(pose,ctx)
            self.assertEqual(result.state.exercise_id,'pushup')
            self.assertIsNone(result.state.candidate_confidence)
        self.assertEqual(result.state.candidate_exercise_id,'squat')
        self.assertEqual(b.completed_reps,0)
        self.assertEqual(b.diagnostics()['candidate']['status'],'stable')

    def test_squat_candidate_does_not_require_wrists_or_elbows(self):
        detector=ActionCandidateDetector()
        for n in range(45):
            p=observation('squat',n);points=list(p.landmarks)
            for i in (13,14,15,16):points[i]=None
            value=detector.observe(replace(p,landmarks=tuple(points)))
        self.assertEqual(value,'squat')

    def test_pushup_candidate_does_not_require_knee_triplet(self):
        detector=ActionCandidateDetector()
        for n in range(45):
            p=observation('pushup',n);points=list(p.landmarks)
            points[25]=points[26]=None
            value=detector.observe(replace(p,landmarks=tuple(points)))
        self.assertEqual(value,'pushup')

    def test_walking_like_knee_bending_without_hip_descent_is_not_squat(self):
        detector=ActionCandidateDetector()
        suggestions=[]
        for n in range(60):
            p=observation('squat',n);points=list(p.landmarks)
            # Remove the squat fixture's global hip descent, retaining knee ROM.
            import math
            shift=.06*(1-math.cos(n*.3))
            points=[None if point is None else replace(point,y=point.y-shift) for point in points]
            suggestions.append(detector.observe(replace(p,landmarks=tuple(points))))
        self.assertTrue(all(x is None for x in suggestions))
        self.assertIn('CANDIDATE_HIP_DESCENT_REQUIRED',detector.snapshot()['reason_codes'])

    def test_candidates_expire_after_static_hold_without_new_motion(self):
        detector=ActionCandidateDetector()
        for n in range(45):detector.observe(observation('squat',n))
        self.assertEqual(detector.candidate,'squat')
        base=observation('squat',44)
        for n in range(45,75):
            detector.observe(replace(base,meta=replace(base.meta,frame_id=n,t_ms=n*100)))
        self.assertIsNone(detector.candidate)
        self.assertEqual(detector.status,'static')

    def test_required_joint_loss_clears_stable_candidate_immediately(self):
        detector=ActionCandidateDetector()
        for n in range(45):detector.observe(observation('squat',n))
        p=observation('squat',45);points=list(p.landmarks);points[23]=None
        self.assertIsNone(detector.observe(replace(p,landmarks=tuple(points))))
        self.assertEqual(detector.status,'unobservable')

    def test_view_or_session_change_requires_new_stable_evidence(self):
        for field in ('view','session'):
            detector=ActionCandidateDetector()
            for n in range(45):detector.observe(observation('squat',n))
            p=observation('squat',45)
            p=replace(p,view='right_side') if field=='view' else replace(p,meta=replace(p.meta,session_id='new'))
            self.assertIsNone(detector.observe(p))
            self.assertNotEqual(detector.status,'stable')

    def test_front_and_unknown_view_are_explained(self):
        for view in ('front','unknown'):
            detector=ActionCandidateDetector()
            self.assertIsNone(detector.observe(replace(observation('squat',0),view=view)))
            self.assertEqual(detector.snapshot()['reason_codes'],['CANDIDATE_SIDE_VIEW_REQUIRED'])

    def test_slow_four_second_motion_accumulates_range(self):
        detector=ActionCandidateDetector()
        suggestions=[]
        for n in range(80):
            p=observation('squat',n//3)
            p=replace(p,meta=replace(p.meta,frame_id=n,t_ms=n*100))
            suggestions.append(detector.observe(p))
        self.assertIn('squat',suggestions)

    def test_advisory_does_not_erase_valid_action_specific_evidence(self):
        detector=ActionCandidateDetector()
        for n in range(45):
            value=detector.observe(replace(observation('squat',n),tracking_status='low_quality',reason_codes=('OUT_OF_FRAME',)))
        self.assertEqual(value,'squat')
        self.assertIsNone(detector.snapshot()['confidence'])


if __name__=='__main__':
    unittest.main()
