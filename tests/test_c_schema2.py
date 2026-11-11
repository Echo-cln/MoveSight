"""Integration at the untouched team's schema 2 boundary, independent of core tests."""
import tempfile
import unittest
from dataclasses import asdict, fields, replace
from pathlib import Path
from movesight.contracts import models as m
from movesight.contracts.validation import ContractError, EventLedger, validate
from movesight.coaching import RuleBasedCoachingEngine
from movesight.coaching.config import CoachingConfig
from movesight.coaching.demo import (build_stream, execute_stream, experimental_config, run_demo, replay_stream)
from movesight.coaching.io import decode, write_jsonl
from movesight.coaching.registry import definitions, profile
from movesight.coaching.runtime import FakeClock, SequentialIds


class PublicBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.config=experimental_config()
        self.rows=build_stream(self.config,"squat_shallow",simulate_live=True)
        self.context=decode(m.SetContext,self.rows[1]["context"])

    def test_all_events_are_canonical_and_accepted_by_upstream_ledger(self):
        result=execute_stream(build_stream(self.config,"all",simulate_live=True),fake_delivery=True)
        ledger=EventLedger()
        events=[*result["reps"],*result["qualities"]]
        events.sort(key=lambda e:(e.meta.source_t_ms,0 if isinstance(e,m.RepEvent) else 1))
        for event in events:
            validate(event); self.assertTrue(ledger.accept(event)); self.assertFalse(ledger.accept(event))
            self.assertEqual(event.meta.schema_version,"2.0.0")
        for event in [*result["feedbacks"],*result["deliveries"]]: validate(event)
        self.assertEqual(len([q for q in result["qualities"] if q.stage=="final"]),13)

    def test_public_payloads_do_not_leak_historic_fields(self):
        row=next(r for r in self.rows if r["kind"]=="frame")
        self.assertNotIn("analysis",row["pose"])
        self.assertNotIn("analysis",row["motion"]["state"])
        self.assertEqual(row["motion"]["state"]["context_rev"],self.context.context_rev)
        result=execute_stream(self.rows)
        q=result["qualities"][-1]
        self.assertEqual(set(asdict(q)),{f.name for f in fields(m.QualityEvent)})
        self.assertNotIn("check_version",asdict(q.checks[0]))

    def test_old_wire_trace_is_rejected_not_implicitly_upgraded(self):
        self.rows[0]["schema_version"]="1.0.1"
        with self.assertRaises(ContractError): execute_stream(self.rows)

    def test_public_json_errors_are_canonical(self):
        from movesight.coaching.io import loads
        with self.assertRaises(ContractError): loads('{"key": 1, "key": 2}')
        with self.assertRaises(ContractError): decode(m.SetContext,{})

    def test_feedback_policy_rejects_unknown_profile_before_reset(self):
        from movesight.coaching.feedback import FeedbackPolicy
        policy=FeedbackPolicy(self.config.feedback,FakeClock(),SequentialIds())
        with self.assertRaises(ContractError):
            policy.reset(replace(self.context,assessment_profile_id="unregistered"))

    def test_pose_motion_revision_mismatch_rejected_without_consuming_start(self):
        row=next(r for r in self.rows if r["kind"]=="frame")
        pose=decode(m.PoseFrame,row["pose"]); motion=decode(m.MotionResult,row["motion"])
        engine=RuleBasedCoachingEngine(self.config,FakeClock(row["now_ns"]),SequentialIds())
        engine.reset(self.context)
        with self.assertRaises(ContractError):
            engine.process(pose,replace(motion,state=replace(motion.state,context_rev=2)),self.context)
        self.assertEqual(engine.open_rep_ids,())
        engine.process(pose,motion,self.context)
        self.assertEqual(engine.open_rep_ids,(motion.state.active_rep_id,))

    def test_foreign_private_pose_is_rejected(self):
        from movesight.coaching._core import demo as old
        from movesight.coaching._core.contracts.reference import PoseFrame
        row=next(r for r in old.build_stream(self.config,"squat_shallow") if r["kind"]=="frame")
        engine=RuleBasedCoachingEngine(self.config); engine.reset(self.context)
        with self.assertRaises(ContractError): engine.process(decode(PoseFrame,row["pose"]),None,self.context)

    def test_safe_default_keeps_all_rules_unvalidated(self):
        result=execute_stream(build_stream(CoachingConfig(),"all"))
        for q in result["qualities"]:
            if q.overall!="not_scored":
                self.assertEqual(q.overall,"unknown")
                self.assertTrue(all(c.reason_code=="RULE_NOT_VALIDATED" for c in q.checks))

    def test_registry_snapshot_binds_versions_and_thresholds_outside_events(self):
        engine=RuleBasedCoachingEngine(self.config); engine.reset(self.context)
        snapshot=engine.configuration_snapshot()
        self.assertEqual(snapshot["profile"]["config_hash"],self.context.config_hash)
        self.assertEqual(snapshot["checks"]["squat_depth"]["threshold_config"]["squat_depth_fail_min_deg"],130)
        self.assertEqual(len(snapshot["checks"]),6)
        for d in definitions(self.config).values(): validate(d)
        validate(profile(self.context,self.config))

    def test_recorded_acks_and_final_counts_replay_without_actual_audio(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            first=run_demo(self.config,"all",root/"demo",simulate_live=True)
            again=replay_stream(root/"demo/input_stream.jsonl",root/"replay")
            self.assertEqual(first["counts"],again["counts"])
            self.assertFalse(again["actual_audio_played"])


if __name__=="__main__": unittest.main()
