"""Synthetic M05 ablation: sustained-error candidates with/without Speak Gate."""
import json
import sys
from dataclasses import asdict
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from movesight.coaching.config import CoachingConfig,FeedbackSettings
from movesight.coaching.feedback import FeedbackPolicy
from movesight.coaching.feedback_evaluation import FeedbackTarget,evaluate_feedback
from movesight.coaching.io import write_json,write_jsonl
from movesight.coaching.public_sample import write_csv
from movesight.coaching.runtime import FakeClock,SequentialIds
from movesight.contracts.models import CheckResult,EventMeta,FeedbackAck,FeedbackEvent,QualityEvent,SetContext


def compare(output_dir):
    out=Path(output_dir); out.mkdir(parents=True,exist_ok=False)
    reports={}
    targets=[FeedbackTarget(f"target-{t}","synthetic-policy","set",1,"pushup_alignment_v1","voice",t,t+1)
             for t in range(0,60000,6000)]
    for condition in ("always_request","speak_gate"):
        folder=out/condition; folder.mkdir()
        clock=FakeClock(1_000_000_000); ids=SequentialIds(condition)
        ctx=SetContext("synthetic-policy","set",1,"pushup","manual","pushup_side_v1",
            ("pushup_range","pushup_trunk_control"),CoachingConfig().digest(),"live")
        policy=FeedbackPolicy(FeedbackSettings(text_enabled=False,voice_enabled=True),clock,ids); policy.reset(ctx)
        requests=[]; receipts=[]; pending=[]
        for t in range(0,60000,100):
            now=1_000_000_000+t*1_000_000; clock.set_ns(now)
            due=[a for a in pending if a.delivered_mono_ns<=now]
            pending=[a for a in pending if a.delivered_mono_ns>now]
            for a in due:
                if condition=="speak_gate": policy.on_ack(a)
                receipts.append(a)
            quality=QualityEvent(EventMeta("2.0.0",ids.new("quality"),ctx.session_id,ctx.set_id,1,t,now,"coaching"),
                "synthetic-continuous-evidence",ctx.assessment_profile_id,"provisional",t//100+1,"unknown",
                (CheckResult("pushup_trunk_control","fail","SYNTHETIC_TEST",t,t+1,.9,"medium",()),))
            if condition=="speak_gate": candidates=policy.propose(quality,ctx)
            else:
                candidates=(FeedbackEvent(EventMeta("2.0.0",ids.new("event"),ctx.session_id,ctx.set_id,1,t,now,"coaching"),
                    ids.new("feedback"),quality.rep_id,(quality.meta.event_id,),None,"pushup_alignment_v1",
                    "留意肩、髋和踝的对齐。",("voice",),80,"set:pushup_trunk_control",2500),)
            requests.extend(candidates)
            for r in candidates:
                for status,delay in (("started",100),("completed",500)):
                    at=now+delay*1_000_000
                    pending.append(FeedbackAck(EventMeta("2.0.0",ids.new("ack"),ctx.session_id,ctx.set_id,1,t,at,"application"),
                        r.feedback_id,"voice",status,None,at))
            pending.sort(key=lambda a:a.delivered_mono_ns)
        for a in pending:
            clock.set_ns(max(clock.now_ns(),a.delivered_mono_ns))
            if condition=="speak_gate": policy.on_ack(a)
            receipts.append(a)
        metrics=evaluate_feedback(requests,receipts,targets,tolerance_ms=1000,exposure_ms=60000)
        write_jsonl(folder/"requests.jsonl",requests); write_jsonl(folder/"acks.jsonl",receipts)
        write_csv(folder/"targets.csv",[asdict(t) for t in targets],tuple(asdict(targets[0])))
        write_json(folder/"metrics.json",metrics)
        reports[condition]=metrics["channels"]["voice"]
    report={"synthetic":True,"duration_ms":60000,"quality_candidates":600,"conditions":reports,
        "target_policy":"at most one reminder around each 6-second planned point while evidence persists, tolerance +/-1 second",
        "delivery":"simulated started at +100 ms, completed at +500 ms; no actual audio",
        "interpretation":"policy regression/ablation only, not human preference or correction-benefit evidence"}
    write_json(out/"report.json",report)
    return report


if __name__=="__main__":
    if len(sys.argv)!=2: raise SystemExit("Usage: py -3.13 scripts/compare_feedback_policy.py OUTPUT_DIR")
    print(json.dumps(compare(sys.argv[1]),indent=2))
