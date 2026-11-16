"""REHAB26 adapter and conditional research runner using canonical schema 2 DTOs.

Original rep bounds substitute for B. A fixed, label-blind geometry adapter
supplies phases. Author labels are used only for selection/scoring. This is
not a test of B segmentation or a clinical validation of projection proxies.
"""
import csv
import hashlib
import re
from collections import Counter
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from statistics import median

from movesight.contracts.models import (Boundary, EventMeta, FrameMeta, Landmark,
    MotionFrame, MotionResult, PoseFrame, RepEvent, SetContext)
from .config import CoachingConfig, PROFILES
from .engine import RuleBasedCoachingEngine
from .geometry import landmark_angle_degrees
from .evaluation import evaluate_csv
from .io import write_json, write_jsonl, loads
from .runtime import FakeClock, SequentialIds
from .registry import definitions, snapshot
from .version import VERSION

MAPPING={"squat_depth":("ERR_SHALLOW_SQUAT",90,"squat_side_v1"),
         "squat_knee_alignment":("ERR_KNEES_INSIDE",0,"squat_front_v1")}
COLUMNS=("session_id","set_id","rep_id","check_id","verdict","start_ms","end_ms",
         "participant_id","split","annotator","notes","exercise_id","view","profile_id",
         "check_version","source_video_id","data_version","interval_kind")


def write_csv(path, rows, columns=COLUMNS):
    with Path(path).open("w",encoding="utf-8-sig",newline="") as stream:
        writer=csv.DictWriter(stream,fieldnames=columns,extrasaction="ignore")
        writer.writeheader(); writer.writerows(rows)


def sha256(path):
    digest=hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda:stream.read(1024*1024),b""): digest.update(chunk)
    return digest.hexdigest()


@dataclass
class PreparedRep:
    identity: str
    person: str
    video_id: str
    camera: int
    split: str
    check: str
    truth: str
    profile: str
    view: str
    first: int
    last: int
    samples: tuple
    bottom_index: int | None

    def context(self, config):
        return SetContext(self.identity,"set-"+self.identity,1,"squat","manual",self.profile,
                          PROFILES[self.profile][1],config.digest(),"offline")

    @property
    def start_ms(self): return round(self.first*1000/30)

    @property
    def end_ms(self): return round((self.last+1)*1000/30)


def prepare_recording(pose_file, labels_file, metadata_file, *, split="smoke",
                      limit_per_class=None, coordinate_mode="normalized", visibility=0.6):
    import numpy as np
    pose_file,labels_file,metadata_file=map(Path,(pose_file,labels_file,metadata_file))
    match=re.fullmatch(r"(ex6_(.+))_cam([13])_2d",pose_file.stem)
    if not match: raise ValueError("Expected an ex6 camera 1 or 3 pose file")
    video_id,person,camera=match.group(1),match.group(2),int(match.group(3))
    source=loads(metadata_file.read_text(encoding="utf-8"))
    if pose_file.stem.removesuffix("_2d")!=Path(source["member"]).stem:
        raise ValueError("Pose and dimension metadata refer to different recordings")
    width,height=source["width"],source["height"]
    array=np.load(pose_file,allow_pickle=False,mmap_mode="r")
    if array.ndim!=3 or array.shape[1:]!=(33,4): raise ValueError("Expected [frames,33,4]")
    if coordinate_mode not in ("normalized","pixels"): raise ValueError("Explicit coordinate mode required")
    p99=np.nanpercentile(np.abs(array[:,:,:2]),99,axis=(0,1)).tolist()
    if (coordinate_mode=="pixels" and max(p99)<2) or (coordinate_mode=="normalized" and max(p99)>2):
        raise ValueError("Coordinate mode disagrees with inspected data range")
    with labels_file.open(encoding="utf-8-sig",newline="") as stream:
        annotations=[r for r in csv.DictReader(stream,delimiter=";") if r["video_id"]==video_id]
    selected=[]; excluded=Counter(); counts=Counter()
    for check,(error,angle,profile) in MAPPING.items():
        for row in annotations:
            relative=abs((0 if camera==1 else 90)-float(row["person_orientation"]))
            if relative!=angle:
                excluded[check+":unsupported_orientation"]+=1; continue
            errors={s.strip() for s in (row["error_description"]+","+row["additional_errors"]).split(",") if s.strip()}
            if error in errors: truth="fail"
            elif row["correctness_score"]=="1" and not errors: truth="pass"
            else:
                excluded[check+":other_error_type"]+=1; continue
            first,last=int(row["first_frame"]),int(row["last_frame"])
            if not 0<=first<=last<len(array):
                excluded[check+":outside_pose_recording"]+=1; continue
            if limit_per_class is not None and counts[(check,truth)]>=limit_per_class:
                excluded[check+":smoke_limit"]+=1; continue
            counts[(check,truth)]+=1
            # Choose the visible side before measuring any angle, without labels.
            left=float(np.nanmedian(array[first:last+1,[23,25,27],3]))
            right=float(np.nanmedian(array[first:last+1,[24,26,28],3]))
            side="left_side" if left>=right else "right_side"
            view=side if angle==90 else "front"
            joints=(23,25,27) if side=="left_side" else (24,26,28)
            identity=f"rehab-{person}-cam{camera}-{check}-{first}"
            points=[]; angles=[]
            for frame in range(first,last+1):
                pts=tuple(Landmark(float(x)/(width if coordinate_mode=="pixels" else 1),
                    float(y)/(height if coordinate_mode=="pixels" else 1),float(z),float(v),None)
                    if all(np.isfinite(a) for a in (x,y,z,v)) and 0<=v<=1 else None
                    for x,y,z,v in array[frame])
                points.append(pts)
                group=[pts[j] for j in joints]
                angles.append(landmark_angle_degrees(*group,width,height)
                    if all(p is not None and p.visibility>=visibility for p in group) else None)
            smooth=[median([a for a in angles[max(0,i-3):i+4] if a is not None])
                if any(a is not None for a in angles[max(0,i-3):i+4]) else None for i in range(len(angles))]
            bottom=min((i for i,a in enumerate(smooth) if a is not None),key=lambda i:smooth[i],default=None)
            samples=[]; previous_phase=None; phase_start=None
            for i,pts in enumerate(points):
                frame=first+i; t=round(frame*1000/30)
                meta=FrameMeta("2.0.0",identity,frame,t,width,height,1_000_000_000+t*1_000_000)
                phase="unknown" if bottom is None else "turning" if abs(i-bottom)<=3 else "lowering" if i<bottom else "rising"
                if phase!=previous_phase:
                    phase_start=None if phase=="unknown" else t
                    previous_phase=phase
                pose=PoseFrame(meta,pts,"tracked" if any(p is not None for p in pts) else "no_person",view,"manual",None,())
                motion=MotionFrame(meta,1,"set-"+identity,"squat",phase,phase_start,
                                   identity,0,pose.tracking_status!="no_person",(),None,None)
                samples.append((pose,motion))
            selected.append(PreparedRep(identity,person,video_id,camera,split,check,truth,profile,view,
                                        first,last,tuple(samples),bottom))
    provenance={"pose_file":pose_file.name,"pose_sha256":sha256(pose_file),"labels_sha256":sha256(labels_file),
        "metadata_sha256":sha256(metadata_file),"dimensions":source,"frames":len(array),
        "coordinate_mode":coordinate_mode,"xy_abs_99th_percentile":p99,"excluded":dict(excluded)}
    return selected,provenance


def closed_event(rep, clock):
    return RepEvent(EventMeta("2.0.0",rep.identity+"-close",rep.identity,"set-"+rep.identity,1,
        rep.end_ms,clock.now_ns(),"motion"),"rep.closed",rep.identity,"squat",1,"completed",
        rep.start_ms,rep.end_ms,rep.first,rep.last,1,None)


def assess_reps(reps,config,output_dir,*,provenance=(),export_trace=True):
    out=Path(output_dir)
    if out.exists() and any(out.iterdir()): raise ValueError("Choose a fresh experiment output directory")
    out.mkdir(parents=True,exist_ok=True)
    qualities=[]; feedbacks=[]; diagnostics=[]; labels=[]; predictions=[]; traces=[]
    clock=FakeClock(); ids=SequentialIds("real-replay")
    engine=RuleBasedCoachingEngine(config,clock,ids)
    traces.append({"kind":"header","schema_version":"2.0.0","synthetic":False,
        "coaching_config":config.to_dict(),"session_config_hash":config.digest(),"id_prefix":"real-replay",
        "description":"REHAB26 author poses and rep bounds, geometry phase adapter; conditional C evaluation"})
    versions=definitions(config)
    for rep in reps:
        ctx=rep.context(config); engine.reset(ctx)
        origin=clock.now_ns()+1_000_000_000
        clock.set_ns(origin)
        if export_trace: traces.append({"kind":"context","now_ns":origin,"context":asdict(ctx)})
        for i,(old_pose,old_motion) in enumerate(rep.samples):
            clock.set_ns(origin+(old_pose.meta.t_ms-rep.start_ms)*1_000_000)
            meta=replace(old_pose.meta,captured_mono_ns=clock.now_ns())
            pose=replace(old_pose,meta=meta); motion=replace(old_motion,meta=meta)
            started=RepEvent(EventMeta("2.0.0",rep.identity+"-start",ctx.session_id,ctx.set_id,1,rep.start_ms,
                clock.now_ns(),"motion"),"rep.started",rep.identity,"squat",1,"started",rep.start_ms,None,rep.first,None,None,None)
            result=MotionResult(motion,(started,) if i==0 else ())
            output=engine.process(pose,result,ctx)
            qualities.extend(output.quality_events); feedbacks.extend(output.feedback_events)
            if export_trace: traces.append({"kind":"frame","now_ns":clock.now_ns(),"pose":asdict(pose),"motion":asdict(result)})
        clock.set_ns(origin+(rep.end_ms-rep.start_ms)*1_000_000)
        close=closed_event(rep,clock)
        # Annotation supplies the close boundary; no invented next pose/count.
        boundary=Boundary(1,ctx.set_id,rep.end_ms,rep.last,"stop")
        output=engine.flush((close,),boundary,ctx)
        qualities.extend(output.quality_events); feedbacks.extend(output.feedback_events)
        if export_trace: traces.append({"kind":"boundary","now_ns":clock.now_ns(),"boundary":asdict(boundary),"rep_events":[asdict(close)]})
        final=next(q for q in output.quality_events if q.stage=="final")
        assessed=next(c for c in final.checks if c.check_id==rep.check)
        common={"session_id":rep.identity,"set_id":ctx.set_id,"rep_id":rep.identity,"check_id":rep.check,
            "participant_id":rep.person,"split":rep.split,"exercise_id":"squat","view":rep.view,
            "profile_id":rep.profile,"check_version":versions[rep.check].check_version,"source_video_id":rep.video_id,
            "data_version":"REHAB26-v1","interval_kind":"rep_boundary"}
        labels.append({**common,"verdict":rep.truth,"start_ms":rep.start_ms,"end_ms":rep.end_ms,
            "annotator":"original_dataset_physiotherapist","notes":"Target error or explicit author-correct rep only"})
        predictions.append({**common,"verdict":assessed.verdict,"start_ms":assessed.start_ms,"end_ms":assessed.end_ms})
        diagnostics.append({**common,"camera":rep.camera,"truth":rep.truth,"prediction":assessed.verdict,
            "reason":assessed.reason_code,"source_first_frame":rep.first,"source_last_frame":rep.last,
            "adapter_bottom_index":rep.bottom_index,"features":[asdict(m) for m in assessed.metrics],
            "all_checks":[asdict(c) for c in final.checks]})
    write_csv(out/"labels.csv",labels); write_csv(out/"predictions.csv",predictions)
    if export_trace: write_jsonl(out/"input_stream.jsonl",traces)
    write_jsonl(out/"quality_events.jsonl",qualities); write_jsonl(out/"feedback_events.jsonl",feedbacks)
    write_jsonl(out/"diagnostics.jsonl",diagnostics)
    write_json(out/"registry_snapshot.json",snapshot(config)); write_json(out/"config_snapshot.json",config.to_dict())
    metrics=evaluate_csv(out/"predictions.csv",out/"labels.csv",out/"evaluation")
    exposure=sum(r.end_ms-r.start_ms for r in reps)/60000
    alerts={}
    for check in MAPPING:
        subset=[r for r in reps if r.check==check]
        duration=sum(r.end_ms-r.start_ms for r in subset)/60000
        values=metrics["by_check"].get(check,{})
        alerts[check]={"final_false_quality_alerts":values.get("fp",0),"labeled_rep_exposure_minutes":duration,
            "false_final_quality_alerts_per_minute":values.get("fp",0)/duration if duration else None}
    manifest={"source":"https://zenodo.org/records/23018128","source_type":"real_public","wire_schema":"2.0.0",
        "participant_count":len({r.person for r in reps}),"labeled_check_rows":len(labels),"config_hash":config.digest(),
        "purpose":"conditional C study using original rep bounds and a fixed phase adapter",
        "phase_adapter":"7-frame median knee angle, turning +/-3 frames; fixed visibility=0.6, no labels",
        "view_selection":"relative camera-person angle exactly 0 or 90; side by median source visibility",
        "label_scope":"target error or explicit correct; other errors and outside-recording intervals excluded",
        "labeled_rep_exposure_minutes":exposure,"false_alerts":alerts,"recordings":list(provenance),
        "clock":"deterministic replay; not camera-to-feedback latency",
        "unvalidated":["real B segmentation","forward torso control","symmetry","human corrective benefit"],
        "license":"original noncommercial research terms; raw samples not included in release"}
    write_json(out/"manifest.json",manifest)
    return {"rows":len(labels),"participant_count":manifest["participant_count"],"by_check":metrics["by_check"],
            "false_alerts":alerts,"out":str(out.resolve())}


def run_sample(pose_file,labels_file,metadata_file,output_dir,*,limit_per_class=3,config=None,coordinate_mode="normalized"):
    if type(limit_per_class) is not int or not 1<=limit_per_class<=10: raise ValueError("limit_per_class must be in [1,10]")
    cfg=config or replace(CoachingConfig(),config_version=f"c-{VERSION}-public-smoke",
        rules=replace(CoachingConfig().rules,experimental_rules_enabled=True))
    cfg=replace(cfg,feedback=replace(cfg.feedback,voice_enabled=False))
    reps,provenance=prepare_recording(pose_file,labels_file,metadata_file,
        limit_per_class=limit_per_class,coordinate_mode=coordinate_mode)
    if not reps: raise ValueError("No matching author-labeled observations")
    return assess_reps(reps,cfg,output_dir,provenance=[provenance])
