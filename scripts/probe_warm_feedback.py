"""Measure warm executor delivery separately from the cold-process baseline."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from movesight.coaching.config import CoachingConfig,FeedbackSettings
from movesight.coaching.feedback import FeedbackPolicy
from movesight.coaching.feedback_evaluation import evaluate_feedback
from movesight.coaching.io import decode,loads,write_json,write_jsonl
from movesight.coaching.runtime import RealClock,UUIDIds
from movesight.contracts.models import CheckResult,EventMeta,FeedbackAck,QualityEvent,SetContext


def wait_file(path,process,timeout=25):
    limit=time.monotonic()+timeout
    while not path.exists():
        if process.poll() is not None: raise RuntimeError("Warm helper exited; inspect helper_stderr.txt")
        if time.monotonic()>limit: raise TimeoutError(str(path))
        time.sleep(.01)


def run(output_dir,repeats=10):
    if os.name!="nt": raise OSError("Windows required")
    out=Path(output_dir).resolve(); out.mkdir(parents=True,exist_ok=False)
    script=Path(__file__).with_name("windows_feedback_warm.ps1")
    clock,ids=RealClock(),UUIDIds(); requests=[]; receipts=[]
    with (out/"helper_stdout.txt").open("wb") as stdout,(out/"helper_stderr.txt").open("wb") as stderr:
        begun=time.perf_counter()
        process=subprocess.Popen(["powershell.exe","-NoProfile","-STA","-File",str(script),"-Folder",str(out)],
            stdout=stdout,stderr=stderr,creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            wait_file(out/"ready",process); warmup_ms=(time.perf_counter()-begun)*1000
            for number in range(1,repeats+1):
                cfg=CoachingConfig(); ctx=SetContext(ids.new("session"),ids.new("set"),1,"squat","manual",
                    "squat_side_demo_v1",("squat_depth",),cfg.digest(),"live")
                policy=FeedbackPolicy(FeedbackSettings(voice_enabled=True),clock,ids); policy.reset(ctx)
                quality=QualityEvent(EventMeta("2.0.0",ids.new("quality"),ctx.session_id,ctx.set_id,1,1000,clock.now_ns(),"coaching"),
                    ids.new("rep"),ctx.assessment_profile_id,"final",1,"fail",
                    (CheckResult("squat_depth","fail","SYNTHETIC_DELIVERY_PROBE",0,1000,None,"medium",()),))
                request,=policy.propose(quality,ctx); requests.append(request)
                temp=out/f"{number:02d}-request.tmp"; write_json(temp,request)
                temp.replace(out/f"{number:02d}-request.json")
                wait_file(out/f"{number:02d}-done",process)
                for line in (out/f"{number:02d}-acks.jsonl").read_text(encoding="utf-8-sig").splitlines():
                    a=decode(FeedbackAck,loads(line)); policy.on_ack(a); receipts.append(a)
        finally:
            (out/"stop").write_text("stop",encoding="utf-8")
            try: process.wait(timeout=5)
            except subprocess.TimeoutExpired: process.kill(); process.wait()
    write_jsonl(out/"requests.jsonl",requests); write_jsonl(out/"acks.jsonl",receipts)
    report=evaluate_feedback(requests,receipts)
    report.update({"source":"synthetic requests with actual Forms/SAPI execution","executor_warmup_ms":warmup_ms,
        "repeats":repeats,"measurement_boundary":"request emitted after helper ready; file IPC + render / speaking-state observation",
        "production_owner":"D must implement and validate the persistent executor and cancellation protocol",
        "all_delivered":all(report["channels"][c]["actually_started_or_displayed"]==repeats for c in ("text","voice"))})
    write_json(out/"report.json",report)
    print(json.dumps(report,indent=2))


if __name__=="__main__":
    if len(sys.argv)!=2: raise SystemExit("Usage: py -3.13 scripts/probe_warm_feedback.py OUTPUT_DIR")
    run(sys.argv[1])
