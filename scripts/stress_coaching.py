"""Wall-clock paced C soak test, with synthetic A/B and simulated D receipts."""
import argparse
import ctypes
import hashlib
import json
import math
import platform
import sys
import time
from dataclasses import replace
from collections import Counter
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from movesight.coaching.demo import synthetic_landmarks, experimental_config
from movesight.coaching.engine import RuleBasedCoachingEngine
from movesight.coaching.runtime import RealClock, SequentialIds
from movesight.coaching.version import VERSION
from movesight.contracts.models import (Boundary, EventMeta, FeedbackAck, FrameMeta,
    MotionFrame, MotionResult, PoseFrame, RepEvent, SetContext)


def memory_bytes():
    if sys.platform!="win32":
        return None
    class Counters(ctypes.Structure):
        _fields_=[("cb",ctypes.c_ulong),("faults",ctypes.c_ulong)]+[
            (name,ctypes.c_size_t) for name in ("peak_ws","ws","peak_paged","paged",
              "peak_nonpaged","nonpaged","pagefile","peak_pagefile")]
    obj=Counters(); obj.cb=ctypes.sizeof(obj)
    get_process=ctypes.windll.kernel32.GetCurrentProcess
    get_process.restype=ctypes.c_void_p
    get_info=ctypes.windll.psapi.GetProcessMemoryInfo
    get_info.argtypes=(ctypes.c_void_p,ctypes.c_void_p,ctypes.c_ulong)
    handle=get_process()
    if not get_info(handle,ctypes.byref(obj),obj.cb):
        raise OSError("GetProcessMemoryInfo failed")
    return obj.ws


def percentile(values,p):
    if not values: return None
    data=sorted(values); return data[min(len(data)-1,math.ceil(len(data)*p)-1)]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds",type=int,default=1200)
    parser.add_argument("--fps",type=int,default=30)
    parser.add_argument("--out",type=Path,required=True)
    args=parser.parse_args()
    if not 3<=args.seconds<=7200 or args.seconds%3 or not 5<=args.fps<=60: raise ValueError("Duration must be a multiple of 3 seconds, FPS in [5,60]")
    args.out.mkdir(parents=True,exist_ok=False)
    root=Path(__file__).resolve().parents[1]
    source_hashes={name:hashlib.sha256((root/name).read_bytes()).hexdigest() for name in (
        "scripts/stress_coaching.py","src/movesight/coaching/_core/engine.py","src/movesight/coaching/_core/rules/side_view.py")}
    clock,ids=RealClock(),SequentialIds("soak")
    cfg=experimental_config()
    ctx=SetContext("soak-session","soak-set",1,"pushup","manual","pushup_side_v1",
                   ("pushup_range","pushup_trunk_control"),cfg.digest(),"live")
    engine=RuleBasedCoachingEngine(cfg,clock,ids); engine.reset(ctx)
    frames_per_rep=3*args.fps
    count,finals,feedbacks=0,0,0
    verdicts=Counter()
    elapsed_calls=[]; memories=[]; max_lag=0.0
    started=time.perf_counter(); cpu_start=time.process_time()
    for i in range(args.seconds*args.fps):
        wait=started+i/args.fps-time.perf_counter()
        if wait>0: time.sleep(wait)
        max_lag=max(max_lag,time.perf_counter()-(started+i/args.fps))
        within=i%frames_per_rep; attempt=i//frames_per_rep+1; rid=f"rep-{attempt}"
        t=round(i*1000/args.fps); first=i-within; start_ms=round(first*1000/args.fps)
        finished=within==frames_per_rep-1
        phase="turning" if args.fps<=within<2*args.fps else "lowering" if within<args.fps else "rising"
        if finished: phase="ready"
        phase_start=t if finished else start_ms+1000*(within//args.fps)
        meta=FrameMeta("2.0.0",ctx.session_id,i,t,640,360,clock.now_ns())
        pose=PoseFrame(meta,synthetic_landmarks("pushup",140 if attempt%2 else 90,175),
                       "tracked","left_side","manual",None,())
        events=()
        def em(label):
            return EventMeta("2.0.0",f"{rid}-{label}",ctx.session_id,ctx.set_id,1,t,clock.now_ns(),"motion")
        if within==0:
            events=(RepEvent(em("start"),"rep.started",rid,"pushup",attempt,"started",start_ms,None,first,None,None,None),)
        if finished:
            count+=1
            events=(RepEvent(em("close"),"rep.closed",rid,"pushup",attempt,"completed",start_ms,t,first,i,count,None),)
        motion=MotionResult(MotionFrame(meta,1,ctx.set_id,"pushup",phase,phase_start,None if finished else rid,count,True,(),None,None),events)
        begin=time.perf_counter_ns(); result=engine.process(pose,motion,ctx)
        elapsed_calls.append((time.perf_counter_ns()-begin)/1e6)
        finals+=sum(q.stage=="final" for q in result.quality_events)
        verdicts.update(q.overall for q in result.quality_events if q.stage=="final")
        feedbacks+=len(result.feedback_events)
        for req in result.feedback_events:
            for channel in req.channels:
                for status in (("displayed",) if channel=="text" else ("started","completed")):
                    now=clock.now_ns()
                    engine.on_feedback_ack(FeedbackAck(EventMeta("2.0.0",ids.new("ack"),ctx.session_id,ctx.set_id,1,t,now,"application"),
                        req.feedback_id,channel,status,None,now))
        if i%(30*args.fps)==0:
            memories.append({"elapsed_seconds":time.perf_counter()-started,"working_set_bytes":memory_bytes()})
            (args.out/"progress.json").write_text(json.dumps({"frames":i+1,"completed_reps":count,"memory":memories[-1]}),encoding="utf-8")
    # End only after the full requested wall-clock duration.
    remaining=started+args.seconds-time.perf_counter()
    if remaining>0: time.sleep(remaining)
    final=engine.flush((),Boundary(1,ctx.set_id,round(args.seconds*1000),i,"stop"),ctx)
    memories.append({"elapsed_seconds":time.perf_counter()-started,"working_set_bytes":memory_bytes()})
    report={"source":"synthetic pose/motion, simulated receipts, actual paced wall-clock execution",
        "module_version":VERSION,"source_sha256":source_hashes,"config_hash":cfg.digest(),"final_verdict_counts":dict(verdicts),
        "wire_schema":"2.0.0","requested_seconds":args.seconds,"wall_seconds":time.perf_counter()-started,
        "fps":args.fps,"frames":len(elapsed_calls),"completed_reps":count,"final_quality_events":finals,
        "feedback_requests":feedbacks,"open_reps":list(engine.open_rep_ids),"exceptions":0,
        "process_latency_ms":{"n":len(elapsed_calls),"p50":percentile(elapsed_calls,.5),
             "p95":percentile(elapsed_calls,.95),"p99":percentile(elapsed_calls,.99),"max":max(elapsed_calls)},
        "max_scheduler_lag_ms":max_lag*1000,"cpu_seconds":time.process_time()-cpu_start,
        "memory_samples":memories,"python":sys.version,"platform":platform.platform(),
        "limitations":["C only, no camera/MediaPipe/Qt/SQLite pipeline","memory includes bounded event ledger growth","receipts are simulated"]}
    if count!=finals or engine.open_rep_ids: raise AssertionError("Incomplete finalization")
    if verdicts!=Counter({"fail":(count+1)//2,"pass":count//2}): raise AssertionError("Unexpected quality verdicts")
    (args.out/"report.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({k:v for k,v in report.items() if k!="memory_samples"},indent=2))


if __name__=="__main__": main()
