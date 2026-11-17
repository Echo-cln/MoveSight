"""Synthetic two-action advisory checks; not action-recognition accuracy."""
from dataclasses import replace
import math
import unittest

from movesight.contracts import Landmark
from movesight.motion import BaselineMotionEngine, MotionConfig
from movesight.motion.candidate import ActionCandidateDetector
from movesight.motion.synthetic import demo_context, synthetic_pose


def observation(exercise, n, t=None):
    angle = 135+40*math.cos(n*.3)
    ctx = demo_context()  # Execution intentionally stays squat for both suggestions.
    pose = synthetic_pose(angle if exercise=='squat' else 170, n*100 if t is None else t, n, ctx)
    points = list(pose.landmarks)
    if exercise=='squat':
        # Actual squat evidence includes hip descent, not knee rotation alone.
        shift=.06*(1-math.cos(n*.3))
        points=[None if p is None else replace(p,y=p.y+shift) for p in points]
    for shoulder, elbow, wrist, hip in ((11,13,15,23), (12,14,16,24)):
        h = points[hip]
        x = h.x if exercise=='squat' else h.x-.25
        y = h.y-.23 if exercise=='squat' else h.y
        points[shoulder] = Landmark(x,y,0,1,1)
        points[elbow] = Landmark(x+.1,y,0,1,1)
        theta = math.pi-math.radians(angle if exercise=='pushup' else 170)
        points[wrist] = Landmark(x+.1+math.cos(theta)*60/640, y+math.sin(theta)*60/480,0,1,1)
    return replace(pose, landmarks=tuple(points))


class CandidateTests(unittest.TestCase):
    def test_two_stable_temporal_candidates(self):
        for action in ('squat','pushup'):
            detector = ActionCandidateDetector()
            self.assertIsNone(detector.observe(observation(action,0)))
            suggestions = [detector.observe(observation(action,n)) for n in range(1,45)]
            self.assertIn(action,suggestions)
            self.assertNotIn('pushup' if action=='squat' else 'squat',suggestions)

    def test_invalid_observation_and_long_gap_clear_suggestions(self):
        detector = ActionCandidateDetector()
        for n in range(30):
            detector.observe(observation('squat',n))
        self.assertEqual(detector.candidate,'squat')
        self.assertIsNone(detector.observe(replace(observation('squat',30),tracking_status='low_quality')))
        for n in range(31,60):
            detector.observe(observation('squat',n))
        self.assertIsNone(detector.observe(observation('squat',61,t=9000)))

    def test_suggestion_cannot_switch_the_executing_action(self):
        ctx = demo_context()
        engine = BaselineMotionEngine(MotionConfig(suggest_actions=True))
        engine.reset(ctx)
        suggestions = []
        for n in range(45):
            result = engine.process(observation('pushup',n),ctx)
            suggestions.append(result.state.candidate_exercise_id)
            self.assertEqual(result.state.exercise_id,'squat')
            self.assertIsNone(result.state.candidate_confidence)
        self.assertIn('pushup',suggestions)
        self.assertEqual(engine.completed_reps,0)

    def test_explicit_opt_out_and_static_pose_are_not_candidates(self):
        ctx = demo_context()
        engine = BaselineMotionEngine(MotionConfig(suggest_actions=False))
        engine.reset(ctx)
        detector = ActionCandidateDetector()
        base = observation('squat',0)
        for n in range(45):
            result = engine.process(observation('squat',n),ctx)
            self.assertIsNone(result.state.candidate_exercise_id)
            pose = replace(base,meta=replace(base.meta,frame_id=n,t_ms=n*100))
            self.assertIsNone(detector.observe(pose))

    def test_candidate_is_accepted_by_c_without_changing_the_group(self):
        from movesight.coaching import RuleBasedCoachingEngine
        from movesight.coaching.runtime import FakeClock
        clock = FakeClock()
        ctx = demo_context()
        b = BaselineMotionEngine(MotionConfig(suggest_actions=True), clock_ns=clock.now_ns)
        c = RuleBasedCoachingEngine(clock=clock)
        b.reset(ctx)
        c.reset(ctx)
        for n in range(45):
            pose = observation('pushup',n)
            clock.set_ns(pose.meta.captured_mono_ns+10000)
            motion = b.process(pose,ctx)
            result = c.process(pose,motion,ctx)
            self.assertEqual(result.quality_events,())
        self.assertEqual(motion.state.candidate_exercise_id,'pushup')
        self.assertEqual(motion.state.exercise_id,'squat')


if __name__=='__main__':
    unittest.main()
