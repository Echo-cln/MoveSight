"""Behavioral regression for B's observed-range counter; no accuracy claims."""
from dataclasses import replace
import math
import unittest

from movesight.contracts import AnalysisContext, Boundary, EventLedger, Landmark
from movesight.contracts.validation import validate_pair
from movesight.motion import BaselineMotionEngine, MotionConfig
from movesight.motion.synthetic import demo_context, synthetic_pose
from movesight.motion.candidate import ActionCandidateDetector


def sequence(angles,exercise='squat',step=100,quality=None):
    ctx=demo_context(exercise)
    poses=[]
    for n,angle in enumerate(angles):
        p=synthetic_pose(angle,n*step,n,ctx)
        if quality:
            p=replace(p,tracking_status='low_quality',reason_codes=quality)
        poses.append(p)
    return ctx,poses


class AdaptiveCounterTests(unittest.TestCase):
    def run_motion(self,angles,**kwargs):
        config=kwargs.pop('config',None)
        ctx,poses=sequence(angles,**kwargs)
        b=BaselineMotionEngine(config)
        b.reset(ctx)
        ledger=EventLedger()
        events=[]
        for pose in poses:
            output=b.process(pose,ctx)
            validate_pair(pose,output,AnalysisContext(ctx.context_rev,ctx))
            for event in output.rep_events:
                self.assertTrue(ledger.accept(event))
            events.extend(output.rep_events)
        last=poses[-1].meta
        tail=b.flush(Boundary(ctx.context_rev,ctx.set_id,last.t_ms,last.frame_id,'stop'),ctx)
        for event in tail:
            self.assertTrue(ledger.accept(event))
        events.extend(tail)
        return b,events

    def test_standing_150_to_164_degrees_can_initialize_and_complete(self):
        for top in (150,155,160,164,170,178):
            with self.subTest(top=top):
                b,events=self.run_motion([top]*5+[top-25,top-35,90,90,110,top-25,top-10,top,top])
                self.assertEqual(b.completed_reps,1)
                self.assertEqual(events[-1].status,'completed')

    def test_pushup_top_below_155_is_not_a_quality_failure(self):
        b,events=self.run_motion([148]*5+[125,120,85,85,105,125,140,148,148],exercise='pushup')
        self.assertEqual(b.completed_reps,1)
        self.assertEqual(events[-1].status,'completed')
        legacy,_=self.run_motion([148]*5+[125,120,85,85,105,125,140,148,148],exercise='pushup',config=MotionConfig(adaptive_range=False))
        self.assertEqual(legacy.completed_reps,0)

    def test_head_border_or_light_warning_does_not_discard_usable_knees(self):
        for warning in ('OUT_OF_FRAME','LOW_LIGHT','SMALL_SUBJECT','LOW_VISIBILITY'):
            with self.subTest(warning=warning):
                b,_=self.run_motion([170]*5+[145,135,90,90,110,140,160,170,170],quality=(warning,))
                self.assertEqual(b.completed_reps,1)

    def test_missing_required_joint_is_always_unobservable_despite_advisory(self):
        ctx,poses=sequence([170]*5+[145,135,90,90,110,140,170])
        b=BaselineMotionEngine();b.reset(ctx)
        for p in poses:
            points=list(p.landmarks)
            points[25]=replace(points[25],visibility=.1)
            result=b.process(replace(p,landmarks=tuple(points),tracking_status='low_quality',reason_codes=('OUT_OF_FRAME',)),ctx)
            self.assertFalse(result.state.can_count)
            self.assertIsNone(result.state.active_rep_id)
        self.assertEqual(b.completed_reps,0)

    def test_unknown_quality_reason_does_not_get_silently_bypassed(self):
        for warning in ((),('FUTURE_UNKNOWN_FAILURE',)):
            ctx,poses=sequence([170]*5)
            b=BaselineMotionEngine();b.reset(ctx)
            for p in poses:
                result=b.process(replace(p,tracking_status='low_quality',reason_codes=warning),ctx)
                self.assertFalse(result.state.can_count)

    def test_very_shallow_cycle_with_observable_20deg_range_counts(self):
        b,events=self.run_motion([170]*5+[145,140,140,145,150,155,160,170,170])
        self.assertEqual(b.completed_reps,1)
        self.assertNotIn('turning',[getattr(e,'phase',None) for e in events])

    def test_static_jitter_cannot_become_a_completed_cycle(self):
        for angles in ([170]*5+[149,151]*12,[156]*5+[154,155,153,154]*10,[170]*50):
            b,_=self.run_motion(angles)
            self.assertEqual(b.completed_reps,0)

    def test_rebound_too_small_does_not_count(self):
        b,_=self.run_motion([170]*5+[145,135,90,90,95,98,100,102,105]*2)
        self.assertEqual(b.completed_reps,0)

    def test_stable_near_top_separates_consecutive_squats(self):
        cycle = [145, 135, 90, 70, 85, 125, 152]
        b, events = self.run_motion([175]*5 + cycle + [159, 161, 160] + cycle + [160, 161, 162])
        self.assertEqual(b.completed_reps, 2)
        self.assertEqual([event.status for event in events], ['started', 'completed']*2)

    def test_brief_or_low_rebound_is_not_a_return(self):
        for rebound in ([160, 149], [151, 153, 152, 149]):
            with self.subTest(rebound=rebound):
                b, _ = self.run_motion([175]*5 + [145, 135, 90, 70, 85, 125] + rebound + [100, 90])
                self.assertEqual(b.completed_reps, 0)

    def run_multi_view_squat(self, yaw, view, *, lower_hips=True, one_leg=False, hip_leads=False):
        context = demo_context("squat")
        engine = BaselineMotionEngine(multi_view_squat=True)
        engine.reset(context)
        angles = [174]*5 + [159, 143, 125, 103, 97, 109, 129, 150, 168, 174] + [174]*5
        for index, angle in enumerate(angles):
            pose = synthetic_pose(174, index*100, index, context)
            image = [None]*33
            world = [None]*33
            hip_y = .48 + ((174-angle)/450 if lower_hips else 0)
            if hip_leads and 5 <= index < 9:
                hip_y = .60
            for offset, hip_x in enumerate((-.14, .14)):
                image_x = .45 + offset*.1
                image[11+offset] = Landmark(image_x, hip_y-.25, 0., .99, .99)
                image[23+offset] = Landmark(image_x, hip_y, 0., .99, .99)
                image[25+offset] = Landmark(image_x, hip_y+.2, 0., .99, .99)
                straight = (one_leg and offset) or (hip_leads and 5 <= index < 8)
                tilt = math.radians(180-(174 if straight else angle))
                depth = .4*math.sin(tilt)
                world[23+offset] = Landmark(hip_x*math.cos(yaw), 0., -hip_x*math.sin(yaw), .99, .99)
                world[25+offset] = Landmark(hip_x*math.cos(yaw)+depth*math.sin(yaw), .4*math.cos(tilt),
                                             -hip_x*math.sin(yaw)+depth*math.cos(yaw), .99, .99)
            pose = replace(pose, landmarks=tuple(image), view=view)
            result = engine.process(pose, context, world_landmarks=tuple(world))
            validate_pair(pose, result, AnalysisContext(context.context_rev, context))
        return engine.completed_reps

    def test_multi_view_squat_counts_each_camera_direction_without_ankles(self):
        for view, yaw in (("front", 0.), ("left_side", math.pi/2),
                          ("unknown", math.pi), ("right_side", -math.pi/2)):
            with self.subTest(view=view, yaw=yaw):
                self.assertEqual(self.run_multi_view_squat(yaw, view), 1)

    def test_multi_view_squat_rejects_knee_raise_or_missing_hip_descent(self):
        self.assertEqual(self.run_multi_view_squat(0., "front", one_leg=True), 0)
        self.assertEqual(self.run_multi_view_squat(0., "front", lower_hips=False), 0)

    def test_front_squat_preserves_standing_reference_when_hip_drop_leads_angle(self):
        self.assertEqual(self.run_multi_view_squat(0., "front", hip_leads=True), 1)

    def test_tiny_excursion_is_explicitly_incomplete_not_a_quality_verdict(self):
        b,events=self.run_motion([151]*5+[132,132,132,140,148,151,151])
        self.assertEqual(b.completed_reps,0)
        self.assertEqual(events[-1].reason_code,'MOTION_RANGE_TOO_SMALL')
        self.assertEqual(events[-1].status,'incomplete')

    def test_fast_600ms_cycle_counts_but_single_frame_dip_does_not(self):
        b,_=self.run_motion([170]*5+[145,135,90,115,145,170,170])
        self.assertEqual(b.completed_reps,1)
        b,_=self.run_motion([170]*5+[90,170,170,170])
        self.assertEqual(b.completed_reps,0)

    def test_slow_controlled_cycle_remains_countable(self):
        b,_=self.run_motion([160]*4+[135,125,110,100,90,90,90,105,120,140,160,160],step=400)
        self.assertEqual(b.completed_reps,1)

    def test_four_fps_initialization_uses_time_not_a_fixed_frame_count(self):
        b,_=self.run_motion([160]*4+[135,125,90,90,110,135,150,160,160],step=250)
        self.assertEqual(b.completed_reps,1)

    def test_long_gap_still_aborts_instead_of_bridging_unseen_motion(self):
        ctx,poses=sequence([160]*4+[135,125,90,90,110,135,160])
        b=BaselineMotionEngine();b.reset(ctx)
        for p in poses[:8]:
            b.process(p,ctx)
        p=replace(poses[-1],meta=replace(poses[-1].meta,t_ms=2200))
        result=b.process(p,ctx)
        self.assertEqual(result.rep_events[0].reason_code,'TRACKING_GAP')
        self.assertEqual(result.rep_events[0].end_ms,700)
        self.assertEqual(b.completed_reps,0)

    def test_mid_rep_input_cannot_invent_the_missing_first_half(self):
        b,events=self.run_motion([80,80,110,140,160,160,160])
        self.assertEqual((b.completed_reps,b.attempt_count),(0,0))
        self.assertEqual(events,[])

    def test_front_and_wrong_side_are_not_auto_corrected(self):
        ctx,poses=sequence([170]*5+[145,135,90,90,110,140,170])
        for view in ('front','unknown','right_side'):
            b=BaselineMotionEngine();b.reset(ctx)
            for p in poses:
                if view=='right_side':
                    points=list(p.landmarks)
                    for i in (24,26,28):points[i]=replace(points[i],visibility=.1)
                    p=replace(p,landmarks=tuple(points))
                result=b.process(replace(p,view=view),ctx)
                self.assertFalse(result.state.can_count)
            self.assertEqual(b.completed_reps,0)
            if view=='right_side':self.assertTrue(b.diagnostics()['other_side_observable'])

    def test_diagnostics_explain_thresholds_without_mutating_public_contract(self):
        ctx,poses=sequence([155]*5+[130,120,90])
        b=BaselineMotionEngine();b.reset(ctx)
        for p in poses:b.process(p,ctx)
        d=b.diagnostics()
        self.assertEqual(d['source_t_ms'],700)
        self.assertAlmostEqual(d['top_reference_deg'],155)
        self.assertAlmostEqual(d['start_threshold_deg'],137)
        self.assertAlmostEqual(d['return_threshold_deg'],148)
        d['candidate']['status']='corrupted by caller'
        self.assertNotEqual(b.diagnostics()['candidate']['status'],d['candidate']['status'])
        self.assertNotIn('quality',b.diagnostics())

    def test_a_single_top_outlier_cannot_raise_the_calibration(self):
        ctx,poses=sequence([153]*5+[179,153,153,153,153])
        b=BaselineMotionEngine();b.reset(ctx)
        for p in poses:b.process(p,ctx)
        self.assertAlmostEqual(b.diagnostics()['top_reference_deg'],153)

    def test_bad_adaptive_configuration_is_rejected(self):
        for args in ({'adaptive_range':1},{'squat_ready_floor_deg':math.nan},{'start_excursion_deg':7},
                     {'return_tolerance_deg':21},{'adaptive_min_cycle_ms':40000},{'ready_spread_deg':0}):
            with self.subTest(args=args),self.assertRaises(ValueError):MotionConfig(**args)

    def test_input_interval_and_usable_observation_gap_are_distinct(self):
        ctx,poses=sequence([170]*6)
        b=BaselineMotionEngine();b.reset(ctx)
        b.process(poses[0],ctx)
        for p in poses[1:4]:
            b.process(replace(p,landmarks=(None,)*33,tracking_status='no_person'),ctx)
        b.process(poses[4],ctx)
        diag=b.diagnostics()
        self.assertEqual(diag['frame_gap_ms'],100)
        self.assertEqual(diag['usable_signal_gap_ms'],400)

    def test_pause_diagnostics_never_publish_a_stale_countable_candidate(self):
        ctx,poses=sequence([170]*5+[145,135,90])
        b=BaselineMotionEngine();b.reset(ctx)
        for p in poses:b.process(p,ctx)
        b.flush(Boundary(1,ctx.set_id,700,7,'pause'),ctx)
        self.assertEqual(b.diagnostics()['recognition_status'],'suspended')
        self.assertFalse(b.diagnostics()['can_count'])
        self.assertIsNone(b.diagnostics()['candidate']['candidate_exercise_id'])

    def test_frame_rate_and_speed_matrix_preserves_cycles_with_observed_top(self):
        # Time-based fixtures across 4–100 FPS and 1–8s cycles; no frame-count
        # constant should change the number of complete, observable cycles.
        for step in (10,33,67,125,250):
            for cycle_ms in (1000,2400,8000):
                ctx=demo_context()
                b=BaselineMotionEngine();b.reset(ctx)
                last=0
                for i,t in enumerate(range(0,cycle_ms+1500,step)):
                    if t<600 or t>600+cycle_ms:angle=158
                    else:angle=158-60*math.sin(math.pi*(t-600)/cycle_ms)**2
                    p=synthetic_pose(angle,t,i,ctx)
                    b.process(p,ctx);last=t
                with self.subTest(step=step,cycle_ms=cycle_ms):self.assertEqual(b.completed_reps,1)


if __name__=='__main__':
    unittest.main()
