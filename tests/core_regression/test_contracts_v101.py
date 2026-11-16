import unittest
from dataclasses import fields, replace
from movesight.coaching._core.contracts.reference import (
    AnalysisContext, Boundary, ControlAck, ControlCommand, FrameMeta, FrameReadResult, RecordingConfig,
    RecordingIndexRow, SessionConfig, SessionSummary, SourceConfig,
)
from movesight.coaching._core.contracts.validation import ContractError, EventLedger, snapshot_hash, validate
from movesight.coaching._core.contracts.media import resolve_interval
from movesight.coaching._core.demo import build_stream, execute_stream, experimental_config
from movesight.coaching._core.io import decode
from movesight.coaching._core.contracts.reference import SetContext


class ContractTests(unittest.TestCase):
    def setUp(self):
        rows=build_stream(experimental_config(),"squat_shallow",simulate_live=True)
        self.context=decode(SetContext,rows[1]["context"])
        self.result=execute_stream(rows,fake_delivery=True)
        self.start,self.close=self.result["reps"]
        self.quality=self.result["qualities"][-1]
        self.request=self.result["feedbacks"][-1]

    def test_raw_frame_identity_is_independent_of_analysis_revision(self):
        self.assertNotIn("context_rev",{f.name for f in fields(FrameMeta)})
        raw=FrameMeta("1.0.1","session",2,100,640,360,1000)
        before=AnalysisContext(self.context)
        after=AnalysisContext(replace(self.context,context_rev=2))
        self.assertNotEqual(before,after)
        self.assertEqual(raw,replace(raw))

    def test_every_generated_public_event_passes_shared_validation(self):
        for key in ("reps","qualities","feedbacks","deliveries"):
            for event in self.result[key]: validate(event)

    def test_field_error_has_distinct_level(self):
        with self.assertRaises(ContractError) as error:
            validate(FrameMeta("1.0.1","s",True,100,640,360,1000))
        self.assertEqual(error.exception.level,"field")

    def test_start_has_one_configuration_payload(self):
        digest=snapshot_hash('{"coaching":{"mode":"test"}}')
        ctx=replace(self.context,config_hash=digest)
        config=SessionConfig(ctx.session_id,SourceConfig("video",path="clip.mp4"),ctx,
                             RecordingConfig(False),'{"coaching":{"mode":"test"}}',digest)
        validate(ControlCommand("start",ctx.session_id,"start",config))
        with self.assertRaises(ContractError):
            validate(ControlCommand("start",ctx.session_id,"start",config,ctx))
        with self.assertRaises(ContractError):
            validate(replace(config,settings_snapshot_json='{"coaching":{"mode":"different"}}'))

    def test_pause_cannot_resubmit_session_configuration(self):
        with self.assertRaises(ContractError):
            validate(ControlCommand("pause",self.context.session_id,"pause",next_context=self.context))

    def test_control_applied_state_and_start_snapshot_are_checked(self):
        digest=snapshot_hash('{}'); ctx=replace(self.context,config_hash=digest)
        config=SessionConfig(ctx.session_id,SourceConfig("video",path="clip.mp4"),ctx,RecordingConfig(False),'{}',digest)
        ledger=EventLedger(); ledger.accept(ControlCommand("start",ctx.session_id,"start",config))
        with self.assertRaises(ContractError):
            ledger.accept(ControlAck("start",ctx.session_id,"applied","paused",active_context=ctx))
        ledger.accept(ControlAck("start",ctx.session_id,"applied","running",active_context=ctx))
        ledger.accept(ControlCommand("stop",ctx.session_id,"stop"))
        boundary=Boundary(1,ctx.set_id,1000,None,"stop")
        ledger.accept(ControlAck("stop",ctx.session_id,"applied","stopped",boundary))
        with self.assertRaises(ContractError): ledger.accept(self.start)

    def test_same_set_revision_cannot_silently_change_configuration(self):
        ledger=EventLedger(); ledger.bind_context(self.context)
        with self.assertRaises(ContractError):
            ledger.bind_context(replace(self.context,context_rev=2,config_hash="changed"))

    def test_read_failure_cannot_masquerade_as_frame_or_eof(self):
        validate(FrameReadResult("pending")); validate(FrameReadResult("eof"))
        with self.assertRaises(ContractError): validate(FrameReadResult("frame"))
        with self.assertRaises(ContractError): validate(FrameReadResult("error"))

    def test_summary_has_two_separate_count_invariants(self):
        summary=SessionSummary("s","stopped",3,2,0,1,0,1,0,1,0,5000,("source",))
        validate(summary)
        with self.assertRaises(ContractError): validate(replace(summary,passed=2))
        with self.assertRaises(ContractError): validate(replace(summary,attempted=4))

    def test_check_definition_version_is_not_silently_accepted(self):
        with self.assertRaises(ContractError):
            validate(replace(self.quality.checks[0],check_version="2.0.0"))

    def test_failed_batch_rolls_back_lifecycle_state(self):
        ledger=EventLedger()
        with self.assertRaises(ContractError) as error:
            ledger.accept_batch((self.start,replace(self.close,attempt_index=9)))
        self.assertEqual(error.exception.level,"lifecycle")
        self.assertEqual(ledger.seen,{})
        self.assertEqual(ledger.starts,{})

    def test_duplicate_and_payload_conflict_are_distinguished(self):
        ledger=EventLedger(); self.assertTrue(ledger.accept(self.start))
        self.assertFalse(ledger.accept(self.start))
        with self.assertRaises(ContractError): ledger.accept(replace(self.start,attempt_index=2))

    def test_final_requires_close_and_cannot_be_reissued(self):
        ledger=EventLedger(); ledger.accept(self.start)
        with self.assertRaises(ContractError): ledger.accept(self.quality)
        ledger.accept_batch((self.close,self.quality))
        with self.assertRaises(ContractError):
            ledger.accept(replace(self.quality,meta=replace(self.quality.meta,event_id="another"),revision=2))

    def test_feedback_completion_requires_start(self):
        ledger=EventLedger(); ledger.bind_context(self.context)
        ledger.accept_batch((self.start,self.close,self.quality,self.request))
        completed=next(a for a in self.result["deliveries"] if a.status=="completed")
        with self.assertRaises(ContractError): ledger.accept(completed)

    def test_late_ack_keeps_its_original_context(self):
        ledger=EventLedger(); ledger.bind_context(self.context)
        ledger.accept_batch((self.start,self.close,self.quality,self.request))
        ledger.bind_context(replace(self.context,context_rev=2))
        for ack in self.result["deliveries"]: ledger.accept(ack)
        self.assertEqual(ledger.contexts[self.context.session_id].context_rev,2)


class MediaMappingTests(unittest.TestCase):
    def resolve(self,rows,start,end,**kwargs):
        return resolve_interval(rows,start,end,recording_id="r",source_frame_duration_ms=40,
                                video_frame_duration_ms=40,**kwargs)

    def test_source_and_encoded_axes_can_have_different_origins(self):
        rows=[RecordingIndexRow("r",i,i*40,i,1000+i*40,False) for i in range(3)]
        result=self.resolve(rows,1005,1110)
        self.assertEqual(result.status,"complete")
        self.assertEqual((result.segments[0].video_start_ms,result.segments[0].video_end_ms),(0,120))
        self.assertEqual(result.max_mapping_error_ms,10)

    def test_missing_source_time_remains_a_gap(self):
        rows=[RecordingIndexRow("r",0,0,0,1000,False),RecordingIndexRow("r",1,40,4,1160,False)]
        result=self.resolve(rows,980,1220)
        self.assertEqual(result.status,"partial")
        self.assertIn((1040,1160),[(g.start_ms,g.end_ms) for g in result.gaps])

    def test_duplicate_encoded_frames_do_not_fill_source_holes(self):
        rows=[RecordingIndexRow("r",0,0,0,1000,False),RecordingIndexRow("r",1,40,0,1000,True),
              RecordingIndexRow("r",2,80,4,1160,False)]
        result=self.resolve(rows,1000,1200)
        self.assertEqual(result.segments[0].source_end_ms,1040)
        self.assertEqual(result.segments[0].video_end_ms,80)
        self.assertEqual(result.gaps[0].start_ms,1040)

    def test_approximation_over_budget_is_explicitly_unmappable(self):
        row=RecordingIndexRow("r",0,0,0,1000,False)
        result=self.resolve([row],1010,1020,max_mapping_error_ms=5)
        self.assertEqual(result.status,"unavailable")
        self.assertEqual(result.gaps[0].reason,"unmappable")

    def test_non_monotonic_index_is_rejected(self):
        rows=[RecordingIndexRow("r",0,40,0,1000,False),RecordingIndexRow("r",1,0,1,1040,False)]
        with self.assertRaises(ContractError): self.resolve(rows,1000,1080)

    def test_empty_index_has_no_invented_mapping_error(self):
        result=self.resolve([],0,100)
        self.assertEqual(result.status,"unavailable")
        self.assertIsNone(result.max_mapping_error_ms)
