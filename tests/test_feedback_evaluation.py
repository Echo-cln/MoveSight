import unittest
import tempfile
from pathlib import Path
from dataclasses import replace
from movesight.contracts.models import EventMeta, FeedbackAck, FeedbackEvent, FrameMeta, QualityEvent, CheckResult
from movesight.coaching.feedback_evaluation import FeedbackTarget, evaluate_feedback, evaluate_feedback_files


def request(n,t=10):
    return FeedbackEvent(EventMeta("2.0.0",f"req-{n}","session","set",1,t,1_000_000_000,"coaching"),
        f"feedback-{n}",None,(),1,"template","test",("text","voice"),50,"key",2500)


def ack(req,status,ns,channel="voice",n="1"):
    return FeedbackAck(EventMeta("2.0.0","ack-"+n,"session","set",1,req.meta.source_t_ms,ns,"application"),
        req.feedback_id,channel,status,"CANCELLED" if status=="cancelled" else None,ns)


class FeedbackEvaluationTests(unittest.TestCase):
    def test_request_without_ack_does_not_count_as_spoken(self):
        result=evaluate_feedback([request(1)],[])
        voice=result["channels"]["voice"]
        self.assertEqual(voice["actually_started_or_displayed"],0)
        self.assertIsNone(voice["matching"])
        self.assertIsNone(voice["request_to_execution_ms"]["p95"])

    def test_started_not_completed_is_onset_and_frames_have_separate_boundary(self):
        req=request(1)
        events=[ack(req,"started",1_100_000_000),ack(req,"completed",2_000_000_000,n="2")]
        frame=FrameMeta("2.0.0","session",1,10,640,480,900_000_000)
        result=evaluate_feedback([req],events,frames=[frame])["channels"]["voice"]
        self.assertEqual(result["request_to_execution_ms"]["p95"],100)
        self.assertEqual(result["source_capture_to_request_ms"]["p95"],100)
        self.assertEqual(result["source_capture_to_execution_ms"]["p95"],200)

    def test_matching_is_one_to_one_and_scope_sensitive(self):
        targets=[FeedbackTarget("label","session","set",1,"template","voice",0,20)]
        result=evaluate_feedback([request(1),request(2)],[],targets,tolerance_ms=0,exposure_ms=60000)
        self.assertEqual(result["channels"]["voice"]["matching"],
            {"tp":1,"fp":1,"fn":0,"precision":.5,"recall":1,"f1":2/3,"false_requests_per_labeled_minute":1})
        wrong=replace(targets[0],context_rev=2)
        result=evaluate_feedback([request(1)],[],[wrong],tolerance_ms=0)
        self.assertEqual(result["channels"]["voice"]["matching"]["tp"],0)

    def test_augmenting_matching_does_not_drop_an_available_target(self):
        targets=[FeedbackTarget(str(i),"session","set",1,"template","voice",a,b)
            for i,(a,b) in enumerate(((0,15),(10,25),(20,35)))]
        result=evaluate_feedback([request(1,10),request(2,20),request(3,0)],[],targets,tolerance_ms=0)
        self.assertEqual(result["channels"]["voice"]["matching"]["tp"],3)

    def test_long_overlap_chain_does_not_overflow_the_python_stack(self):
        n=1100
        targets=[FeedbackTarget(f"{i:04d}","session","set",1,"template","voice",max(0,10*i-11),10*i+1)
            for i in range(n)]
        result=evaluate_feedback([request(i,10*i) for i in range(n)],[],targets,tolerance_ms=0)
        self.assertEqual(result["channels"]["voice"]["matching"]["tp"],n)

    def test_invalid_target_csv_header_is_not_an_empty_negative_label_set(self):
        for header in ("", "wrong\n", "label_id,label_id\n"):
            with self.subTest(header=header), tempfile.TemporaryDirectory() as directory:
                root=Path(directory)
                (root/"events.jsonl").write_text("",encoding="utf-8")
                (root/"labels.csv").write_text(header,encoding="utf-8")
                with self.assertRaisesRegex(ValueError,"header"):
                    evaluate_feedback_files(root/"events.jsonl",root/"events.jsonl",root/"result",labels_path=root/"labels.csv")

    def test_source_frame_identity_also_requires_matching_media_time(self):
        frame=FrameMeta("2.0.0","session",1,11,640,480,900_000_000)
        with self.assertRaisesRegex(ValueError,"media time"):
            evaluate_feedback([request(1,10)],[],frames=[frame])

    def test_evidence_wait_uses_media_time_and_keeps_processing_latency_separate(self):
        req=replace(request(1,300),rep_id="rep",source_event_ids=("quality",))
        check=CheckResult("squat_depth","fail","DEVIATION",0,101,None,"medium",())
        quality=QualityEvent(replace(req.meta,event_id="quality",emitted_mono_ns=990_000_000),"rep","profile","final",1,"fail",(check,))
        result=evaluate_feedback([req],[],quality_events=[quality])
        source=result["source_evidence"][0]
        self.assertEqual(source["quality_to_request_monotonic_ms"],10)
        self.assertEqual(source["source_quality_check_windows"][0]["evidence_span_ms"],100)
        self.assertEqual(source["source_quality_check_windows"][0]["last_evidence_to_quality_source_ms"],200)
        self.assertIsNone(result["channels"]["voice"]["request_to_execution_ms"]["p95"])

    def test_missing_or_wrong_scope_quality_is_not_correlated(self):
        req=replace(request(1,300),rep_id="rep",source_event_ids=("quality",))
        with self.assertRaisesRegex(ValueError,"Missing source"):
            evaluate_feedback([req],[],quality_events=[])
        check=CheckResult("squat_depth","fail","DEVIATION",0,101,None,"medium",())
        quality=QualityEvent(replace(req.meta,event_id="quality",set_id="other"),"rep","profile","final",1,"fail",(check,))
        with self.assertRaisesRegex(ValueError,"scope/rep"):
            evaluate_feedback([req],[],quality_events=[quality])

    def test_tolerance_and_exclusive_end_are_explicit(self):
        target=FeedbackTarget("label","session","set",1,"template","voice",0,10)
        exact=evaluate_feedback([request(1,10)],[],[target],tolerance_ms=0)
        expanded=evaluate_feedback([request(1,10)],[],[target],tolerance_ms=1)
        self.assertEqual(exact["channels"]["voice"]["matching"]["tp"],0)
        self.assertEqual(expanded["channels"]["voice"]["matching"]["tp"],1)

    def test_duplicate_requests_and_acks_are_idempotent(self):
        req=request(1); started=ack(req,"started",1_100_000_000)
        result=evaluate_feedback([req,req],[started,started])
        self.assertEqual(result["channels"]["voice"]["actually_started_or_displayed"],1)
        with self.assertRaises(ValueError): evaluate_feedback([req,replace(req,text="changed")],[])

    def test_completion_without_start_and_negative_latency_are_rejected(self):
        req=request(1)
        for event in (ack(req,"completed",2_000_000_000),ack(req,"started",900_000_000)):
            with self.assertRaises(ValueError): evaluate_feedback([req],[event])

    def test_impossible_channel_status_and_wrong_producer_are_rejected(self):
        req=request(1)
        with self.assertRaises(ValueError):
            evaluate_feedback([req],[ack(req,"displayed",1_100_000_000)])
        with self.assertRaises(ValueError):
            evaluate_feedback([replace(req,meta=replace(req.meta,producer="motion"))],[])

    def test_expired_execution_and_interruption_are_reported(self):
        req=replace(request(1),ttl_ms=20)
        result=evaluate_feedback([req],[ack(req,"started",1_100_000_000),ack(req,"cancelled",1_200_000_000,n="2")])
        self.assertEqual(result["executed_after_ttl"],1)
        self.assertEqual(result["channels"]["voice"]["cancelled_after_start"],1)

    def test_no_targets_is_undefined_but_explicit_empty_targets_counts_false_requests(self):
        self.assertIsNone(evaluate_feedback([],[])["channels"]["voice"]["matching"])
        result=evaluate_feedback([request(1)],[],[])
        self.assertEqual(result["channels"]["voice"]["matching"]["fp"],1)
        self.assertIsNone(result["channels"]["voice"]["matching"]["recall"])


if __name__=="__main__": unittest.main()
