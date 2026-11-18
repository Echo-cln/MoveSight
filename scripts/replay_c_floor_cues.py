"""Replay research pose samples through the public C engine with offline cycle boundaries."""
from argparse import ArgumentParser
from collections import Counter
from dataclasses import replace
import json
from pathlib import Path

from study_c_directional_pushups import EVIDENCE, ROOT, floor, panel_paths
from movesight.contracts import models as dto
from movesight.coaching._boundary import to_public
from movesight.coaching._core.runtime import FakeClock, SequentialIds
from movesight.coaching.engine import RuleBasedCoachingEngine


def replay(panel, folder, cfg):
    label_file,source_file,pose_file = panel_paths(panel)
    labels,sources = floor.locked_inputs(label_file,source_file)
    poses = floor.load_poses(pose_file,labels,sources)
    expected = {(r["clip"],r["rep"]):r["caution"] for r in
                (json.loads(l) for l in (folder/"repetitions.jsonl").read_text(encoding="utf8").splitlines())}
    rows = []
    for key,clip in labels.items():
        for index,r in enumerate(clip["reps"],1):
            context = floor.SetContext(f"{key}-{index}","set",1,"pushup","manual","pushup_side_v1",floor.CHECKS,cfg.digest(),"offline")
            _,samples,close = floor.rep_inputs(poses[key],clip,r["first"],r["last"],context,cfg,1)
            ctx,close = to_public(context),to_public(close)
            clock = FakeClock()
            engine = RuleBasedCoachingEngine(cfg,clock,SequentialIds(key))
            engine.reset(ctx)
            started = replace(close,event_type="rep.started",status="started",end_ms=None,end_frame_id=None,completed_index=None,
                              meta=replace(close.meta,event_id=key+"-start",source_t_ms=close.start_ms,
                                           emitted_mono_ns=close.start_ms*1_000_000))
            pairs = [(to_public(p),to_public(m)) for p,m in samples]
            previous_pose,previous_motion = pairs[-1]
            frame = poses[key][r["last"]+1]
            i,t,w,h,_ = frame
            meta = replace(previous_pose.meta,frame_id=i,t_ms=t,width=w,height=h,captured_mono_ns=t*1_000_000)
            points = floor.foreground(frame,clip)
            joints = [None]*33
            for j,(x,y,visibility,presence) in points.items():
                joints[j] = dto.Landmark(x,y,0.,visibility,presence)
            closing_pose = replace(previous_pose,meta=meta,landmarks=tuple(joints),
                                   tracking_status="tracked" if points else "no_person")
            closing_motion = replace(previous_motion,meta=meta,phase="ready",phase_started_ms=t,active_rep_id=None,completed_reps=1)
            if points:
                pairs.append((closing_pose,closing_motion))
            finals,requests = [],[]
            for n,(pose,state) in enumerate(pairs):
                clock.set_ns(pose.meta.captured_mono_ns)
                if pose.tracking_status == "no_person":
                    state = replace(state,can_count=False,reason_codes=("NO_PERSON",))
                events = (started,) if n == 0 else (close,) if points and n == len(pairs)-1 else ()
                result = engine.process(pose,dto.MotionResult(state,events),ctx)
                finals.extend(q for q in result.quality_events if q.stage=="final")
                requests.extend(dict(template_id=f.template_id,text=f.text,channels=list(f.channels),t_ms=f.meta.source_t_ms)
                                for f in result.feedback_events)
            if not points:
                clock.set_ns(close.meta.emitted_mono_ns)
                boundary = dto.Boundary(ctx.context_rev,ctx.set_id,close.end_ms,close.end_frame_id,"stop")
                finals.extend(engine.flush((close,),boundary,ctx).quality_events)
            final, = finals
            for check in final.checks:
                wanted = expected[key,index][check.check_id]
                if (check.verdict,check.reason_code,[check.start_ms,check.end_ms]) != (
                        wanted["verdict"],wanted["reason"],wanted["evidence_ms"]):
                    raise ValueError(f"C entry point differs from offline scorer: {panel} {key} {index} {check.check_id}")
            rows.append(dict(panel=panel,clip=key,rep=index,close_path="frame" if points else "offline_stop_boundary",
                             overall=final.overall,requests=requests))
    return rows


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--out",required=True,type=Path)
    out = p.parse_args().out
    cfg = floor.load_config(ROOT/"configs/experimental_floor_caution.json")
    rows = [r for panel,folder in (("development","caution_development"),("transfer","caution_transfer"),("later","later/score"))
            for r in replay(panel,EVIDENCE/folder,cfg)]
    floor.write_jsonl(out,rows)
    print(len(rows),dict(Counter(f["template_id"] for r in rows for f in r["requests"])))
