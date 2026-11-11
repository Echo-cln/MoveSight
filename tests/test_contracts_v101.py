"""Contract smoke tests (synthetic data, NOT action-performance experiments)."""
from __future__ import annotations
import hashlib
import json
import unittest
from dataclasses import replace
from movesight.contracts.models import (
    SCHEMA_VERSION, AnalysisContext, AnalysisTask, AssessmentProfile, CheckDefinition,
    CheckResult, ControlAck, ControlCommand, EventMeta, FrameMeta, FramePacket,
    Landmark, MotionFrame, MotionResult, PlaybackGap, PlaybackRange, PoseFrame,
    QualityEvent, RepEvent, SessionConfig, SetContext, SetSummary, SourceSpec,
)
from movesight.contracts.validation import (
    ContractError, EventLedger, validate, validate_pair, validate_quality_against_profile,
)


def frame(t=500, n=10):
    return FrameMeta(SCHEMA_VERSION, "s1", n, t, 640, 480, 1_000_000_000+t*1_000_000)


def context(rev=1):
    return SetContext("s1", "set1", rev, "squat", "manual", "squat_side_v1", ("squat_depth",), "cfghash", "live")


def event_meta(eid: str, time=500):
    return EventMeta(SCHEMA_VERSION, eid, "s1", "set1", 1, time, 1_000_000_000+time*1_000_000, "motion")


def rep_started(rep="r1", idx=1, t=500):
    return RepEvent(event_meta(f"e-{rep}-start",t),"rep.started",rep,"squat",idx,"started",t,None,10,None,None,None)


def rep_closed(rep="r1", idx=1, t=500, end=900, completed=1, status="completed"):
    return RepEvent(event_meta(f"e-{rep}-close",end),"rep.closed",rep,"squat",idx,status,t,end,10,17,completed if status=="completed" else None,None if status=="completed" else "PAUSED")


class ContractTests(unittest.TestCase):
    def test_schema_is_breaking_and_raw_frame_has_no_context(self):
        f=frame(); validate(f)
        self.assertFalse(hasattr(f,"context_rev"))
        ctx=AnalysisContext(1,context()); validate(ctx)
        task=AnalysisTask(FramePacket(f,object()),ctx)
        validate(task)
        with self.assertRaises(ContractError):
            validate(replace(f,schema_version="1.0.0"))

    def test_pose_and_motion_identity_separate_context(self):
        p=PoseFrame(frame(),tuple([None]*33),"no_person","unknown","unknown",None,("NO_PERSON",))
        validate(p)
        m=MotionFrame(frame(),1,"set1","squat","unknown",None,None,0,False,("NO_PERSON",),None,None)
        validate_pair(p, MotionResult(m,()), AnalysisContext(1,context()))
        with self.assertRaises(ContractError) as ex:
            validate_pair(p, MotionResult(replace(m,context_rev=2),()), AnalysisContext(1,context()))
        self.assertEqual(ex.exception.code,"CONTEXT_MISMATCH")
        with self.assertRaises(ContractError):
            validate(replace(p,tracking_status="tracked",landmarks=tuple([None]*32)))

    def test_start_single_authoritative_config(self):
        snapshot={"vision":{"model":"mediapipe"}}
        h=hashlib.sha256(json.dumps(snapshot,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode()).hexdigest()
        cfg=SessionConfig(SCHEMA_VERSION,"s1","live",SourceSpec("camera",device_index=0),context(),True,30,1,"s1",{"vision":"dev"},snapshot,h)
        cmd=ControlCommand(SCHEMA_VERSION,"cmd1","s1",None,"start",start_config=cfg)
        validate(cmd)
        with self.assertRaises(ContractError) as ex:
            validate(replace(cmd,next_set=context()))
        self.assertEqual(ex.exception.code,"CONFIG_CONFLICT")
        validate(ControlCommand(SCHEMA_VERSION,"cmd2","s1",1,"pause"))
        with self.assertRaises(ContractError):
            validate(ControlCommand(SCHEMA_VERSION,"cmd3","s1",1,"pause",start_config=cfg))
        with self.assertRaises(ContractError):
            validate(replace(cfg,config_hash="fake"))

    def test_check_profile_version_and_final_scope(self):
        check=CheckDefinition("squat_depth","1.0.0","squat",("left_side",), (23,25,27),"knee_angle_deg","degree","angle reaches criterion","angle too shallow",("LOW_VISIBILITY",),{})
        profile=AssessmentProfile("squat_side_v1","1.0.0","squat",{"squat_depth":"1.0.0"},"hash")
        check_result=CheckResult("squat_depth","unknown","LOW_VISIBILITY",500,900,None,None,())
        evt=QualityEvent(event_meta("quality1",900),"r1","squat_side_v1","final",1,"unknown",(check_result,))
        validate_quality_against_profile(evt,profile,{"squat_depth":check},"completed")
        with self.assertRaises(ContractError):
            validate_quality_against_profile(evt,replace(profile,check_versions={"squat_depth":"2.0.0"}),{"squat_depth":check},"completed")
        with self.assertRaises(ContractError):
            validate(replace(check_result,verdict="pass",reason_code=None,severity="high"))

    def test_event_ledger_idempotency_and_lifecycle(self):
        l=EventLedger()
        started=rep_started()
        closed=rep_closed()
        self.assertTrue(l.accept(started))
        self.assertFalse(l.accept(started))
        self.assertTrue(l.accept(closed))
        q=QualityEvent(event_meta("eq",900),"r1","squat_side_v1","final",1,"pass",(CheckResult("squat_depth","pass",None,500,900,.92,None,()),))
        self.assertTrue(l.accept(q))
        self.assertFalse(l.accept(q))
        with self.assertRaises(ContractError):
            l.accept(replace(q,meta=event_meta("eq2",900),revision=2))
        with self.assertRaises(ContractError) as ex:
            l.accept(replace(started,attempt_index=2))
        self.assertEqual(ex.exception.code,"EVENT_ID_CONFLICT")
        with self.assertRaises(ContractError):
            EventLedger().accept(closed)
        l.accept(rep_started("r2",2,950))
        l.accept(rep_closed("r2",2,950,1200,2))

    def test_playback_mapping_and_gaps(self):
        full=PlaybackRange("rec1","sessions/s1/video.mp4",400,800,500,900,"full",16,(),None)
        validate(full)
        partial=replace(full,coverage_status="partial",gaps=(PlaybackGap(700,720),),reason_code="TRACKING_GAP")
        validate(partial)
        with self.assertRaises(ContractError):
            validate(replace(full,gaps=(PlaybackGap(700,720),)))
        with self.assertRaises(ContractError):
            validate(replace(partial,gaps=(PlaybackGap(700,750),PlaybackGap(740,780))))
        unavail=PlaybackRange(None,None,None,None,500,900,"unavailable",None,(PlaybackGap(500,900),),"RECORDING_DISABLED")
        validate(unavail)

    def test_summary_accounting_and_zero_denominators(self):
        s=SetSummary("set1","squat","squat_side_v1",4,2,1,1,0,1,0,1,0,1.0,0.5)
        validate(s)
        with self.assertRaises(ContractError):
            validate(replace(s,attempt_count=5))
        empty=SetSummary("set2","pushup","pushup_side_v1",0,0,0,0,0,0,0,0,0,None,None)
        validate(empty)


if __name__=="__main__":
    unittest.main()
