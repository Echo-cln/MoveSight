"""Explicit Windows-only, audible delivery test; never used by offline replay.

The helper is a D-side reference adapter, not the application's production
player. Windows Forms refresh and SAPI speaking-state timestamps are measured.
Physical sound pressure, human hearing and capture-to-feedback latency are not.
"""
import os
import subprocess
from dataclasses import replace
from pathlib import Path
from .config import CoachingConfig, FeedbackSettings
from .feedback import FeedbackPolicy
from .io import decode, loads, write_json
from .runtime import RealClock, UUIDIds
from movesight.contracts.models import CheckResult, EventMeta, FeedbackAck, QualityEvent, SetContext
from movesight.contracts.validation import validate


def _percentile(values,percent):
    if not values: return None
    items=sorted(values); location=(len(items)-1)*percent/100
    i=int(location); remainder=location-i
    return items[i] if i+1==len(items) else items[i]+remainder*(items[i+1]-items[i])


def run_delivery_probe(output_dir,*,suite=False,hold_ms=400,repeats=1):
    if os.name!="nt": raise OSError("Actual delivery probe requires Windows Forms and SAPI")
    if not 0<=hold_ms<=30000: raise ValueError("hold_ms must be in [0,30000]")
    if type(repeats) is not int or not 1<=repeats<=30: raise ValueError("repeats must be in [1,30]")
    out=Path(output_dir).resolve()
    if out.exists() and any(out.iterdir()): raise ValueError("Choose a fresh probe output directory")
    out.mkdir(parents=True,exist_ok=True)
    script=Path(__file__).resolve().parents[3]/"scripts"/"windows_feedback.ps1"
    if not script.is_file(): raise OSError("Windows reference helper is missing: "+str(script))
    cases=("success",)*repeats+(("interrupted","expired","injected_failure") if suite else ())
    records=[]; latencies={"text":[],"voice":[]}
    clock,ids=RealClock(),UUIDIds()
    for number,case in enumerate(cases,1):
        directory=out/(case if repeats==1 else f"{number:02d}-{case}"); directory.mkdir()
        cfg=CoachingConfig()
        ctx=SetContext(ids.new("session"),ids.new("set"),1,"squat","manual","squat_side_demo_v1",
                       ("squat_depth",),cfg.digest(),"live")
        settings=FeedbackSettings(voice_enabled=True,ttl_ms=1 if case=="expired" else 2500)
        policy=FeedbackPolicy(settings,clock,ids); policy.reset(ctx)
        now=clock.now_ns()
        quality=QualityEvent(EventMeta("2.0.0",ids.new("quality"),ctx.session_id,ctx.set_id,1,1000,now,"coaching"),
                              ids.new("rep"),ctx.assessment_profile_id,"final",1,"fail",
                              (CheckResult("squat_depth","fail","SYNTHETIC_DELIVERY_PROBE",0,1000,None,"medium",()),))
        validate(quality)
        request,=policy.propose(quality,ctx)
        second=replace(quality,meta=replace(quality.meta,event_id=ids.new("quality"),emitted_mono_ns=clock.now_ns()))
        # Expired 1 ms requests intentionally have no pre-delivery dedupe probe:
        # wall time may already have legitimately released their reservation.
        reserved_duplicate_suppressed=not policy.propose(second,ctx) if case!="expired" else None
        write_json(directory/"request.json",request)
        args=["powershell.exe","-NoProfile","-STA","-File",str(script),
              "-RequestPath",str(directory/"request.json"),"-AckPath",str(directory/"acks.jsonl"),
              "-HoldMs",str(hold_ms)]
        if case=="interrupted": args += ["-CancelAfterMs","200"]
        if case=="injected_failure": args += ["-ForceVoiceFailure"]
        completed=subprocess.run(args,capture_output=True,timeout=50,creationflags=subprocess.CREATE_NO_WINDOW)
        (directory/"helper_stdout.txt").write_bytes(completed.stdout)
        (directory/"helper_stderr.txt").write_bytes(completed.stderr)
        if completed.returncode:
            raise OSError("Windows probe helper failed; see "+str(directory/"helper_stderr.txt"))
        acks=[decode(FeedbackAck,loads(line)) for line in (directory/"acks.jsonl").read_text(encoding="utf-8-sig").splitlines()]
        for ack in acks:
            validate(ack); policy.on_ack(ack)
            if case=="success" and ack.status in ("displayed","started"):
                latencies[ack.channel].append((ack.delivered_mono_ns-request.meta.emitted_mono_ns)/1e6)
        third=replace(second,meta=replace(second.meta,event_id=ids.new("quality"),emitted_mono_ns=clock.now_ns()))
        after=policy.propose(third,ctx)
        statuses={channel:[a.status for a in acks if a.channel==channel] for channel in request.channels}
        expected_voice={"success":["started","completed"],"expired":["cancelled"],
                        "injected_failure":["failed"]}
        passed=(statuses["voice"]==expected_voice[case] if case in expected_voice
                else statuses["voice"]==["started","cancelled"])
        if case=="success": passed=passed and statuses["text"]==["displayed"] and reserved_duplicate_suppressed
        records.append({"case":case,"directory":directory.name,"statuses":statuses,"passed":bool(passed),
                        "reservation_duplicate_suppressed":reserved_duplicate_suppressed,
                        "voice_cooldown_suppressed":not any("voice" in e.channels for e in after) if case=="success" else None,
                        "fault_injection":case in ("interrupted","injected_failure")})
    report={"platform":"Windows Forms + SAPI","source":"synthetic requests with actual device execution",
            "cases":records,"all_cases_passed":all(r["passed"] for r in records),
            "latency_ms":{key:{"n":len(values),"p50":_percentile(values,50),"p95":_percentile(values,95),"raw":values} for key,values in latencies.items()},
            "measurement_boundary":"request emitted to Forms refreshed / SAPI speaking state observed; includes helper process startup",
            "voice_polling_interval_ms":10,
            "not_measured":["physical audio onset at speaker/microphone","camera-to-feedback delay","human corrective benefit"],
            "production_owner":"D owns persistent executor, queue cancellation and acknowledgements"}
    write_json(out/"report.json",report)
    return report
