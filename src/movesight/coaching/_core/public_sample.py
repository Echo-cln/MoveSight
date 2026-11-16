"""Small REHAB26 smoke experiment using author poses and annotated rep bounds.

This is C-conditional evaluation: B boundaries are supplied by the annotation;
turning phase is a fixed geometry adapter, not the team's B implementation.
Only exact frontal/profile orientations and mapped author labels are scored.
No download, parameter search, model training, or label fabrication occurs.
"""
import csv
import hashlib
from collections import Counter
from dataclasses import asdict, replace
from pathlib import Path
from statistics import median
from .config import CoachingConfig
from .engine import RuleBasedCoachingEngine
from .geometry import landmark_angle_degrees
from .evaluation import evaluate_csv
from .io import write_json, write_jsonl, loads
from .runtime import FakeClock, SequentialIds
from movesight.coaching._core.contracts.reference import (
    AnalysisContext, Boundary, EventMeta, FrameMeta, Landmark, MotionFrame,
    MotionResult, PoseFrame, RepEvent, SetContext,
)
from movesight.coaching._core.contracts.checks import PROFILES


def _csv(path,rows,columns):
    with path.open("w",encoding="utf-8-sig",newline="") as stream:
        writer=csv.DictWriter(stream,fieldnames=columns,extrasaction="ignore")
        writer.writeheader(); writer.writerows(rows)


def run_sample(pose_file,labels_file,metadata_file,output_dir,*,limit_per_class=3,config=None,coordinate_mode="normalized"):
    import numpy as np  # optional experiment dependency; not required by C runtime
    pose_file,labels_file,metadata_file,out=map(Path,(pose_file,labels_file,metadata_file,output_dir))
    if out.exists() and any(out.iterdir()):
        raise ValueError("Output already contains files; choose a fresh --out")
    if type(limit_per_class) is not int or not 1<=limit_per_class<=10:
        raise ValueError("Small-sample limit_per_class must be in [1,10]")
    source=loads(metadata_file.read_text(encoding="utf-8"))
    width,height=source["width"],source["height"]
    if pose_file.stem.removesuffix("_2d")!=Path(source["member"]).stem:
        raise ValueError("Pose and video metadata refer to different recordings")
    array=np.load(pose_file,allow_pickle=False)
    if array.ndim!=3 or array.shape[1:]!=(33,4):
        raise ValueError("Expected [frames,33,(pixel_x,pixel_y,z,visibility)]")
    if coordinate_mode not in ("normalized","pixels"):
        raise ValueError("coordinate_mode must be explicitly normalized or pixels")
    xy_percentile=np.nanpercentile(np.abs(array[:,:,:2]),99,axis=(0,1)).tolist()
    if coordinate_mode=="pixels" and max(xy_percentile)<2:
        raise ValueError("Data appears normalized, not pixels; confirm the coordinate convention")
    if coordinate_mode=="normalized" and max(xy_percentile)>2:
        raise ValueError("Data does not look normalized; confirm the coordinate convention")
    video_id=pose_file.stem.removesuffix("_cam1_2d")
    if "_cam1_2d" not in pose_file.stem:
        raise ValueError("This sample adapter explicitly supports cam1 only")
    with labels_file.open(encoding="utf-8-sig",newline="") as stream:
        annotations=[r for r in csv.DictReader(stream,delimiter=";") if r["video_id"]==video_id]
    mapping={"squat_depth":("ERR_SHALLOW_SQUAT",90,"squat_side_v1"),
             "squat_knee_alignment":("ERR_KNEES_INSIDE",0,"squat_front_v1")}
    selected=[]; excluded=Counter(); class_counts=Counter()
    for check,(error,orientation,profile) in mapping.items():
        for row in annotations:
            if float(row["person_orientation"])!=orientation: continue
            errors={s.strip() for s in (row["error_description"]+","+row["additional_errors"]).split(",") if s.strip()}
            if error in errors: truth="fail"
            elif row["correctness_score"]=="1" and not errors: truth="pass"
            else:
                excluded[check+":other_error_type"]+=1; continue
            if class_counts[(check,truth)]>=limit_per_class: continue
            class_counts[(check,truth)]+=1
            selected.append((check,truth,profile,row))
    if not selected: raise ValueError("No author-labeled samples match this recording and the supported views")
    cfg=config or replace(CoachingConfig(),config_version="c-0.2.0-public-smoke-uncalibrated",
                          rules=replace(CoachingConfig().rules,experimental_rules_enabled=True))
    cfg=replace(cfg,feedback=replace(cfg.feedback,voice_enabled=False))
    out.mkdir(parents=True,exist_ok=True)
    qualities=[]; feedbacks=[]; diagnostics=[]; labels=[]; predictions=[]; traces=[]
    trace_header={"kind":"header","schema_version":"1.0.1","synthetic":False,
                  "coaching_config":cfg.to_dict(),"session_config_hash":cfg.digest(),
                  "id_prefix":"public-smoke","description":"Author poses/bounds; adapter phases; single-person smoke test"}
    traces.append(trace_header)
    timeline_ns=1_000_000_000
    for number,(check,truth,profile,row) in enumerate(selected,1):
        first,last=int(row["first_frame"]),int(row["last_frame"])
        if not 0<=first<=last<len(array):
            raise ValueError("Annotated interval is outside the supplied pose recording")
        session,set_id,rid=f"public-smoke-{number}",f"set-{number}",f"rep-{number}"
        ctx=SetContext(session,set_id,1,"squat","manual",profile,PROFILES[profile][1],cfg.digest(),"offline")
        analysis=AnalysisContext(ctx)
        # Side selection uses visibility only, before looking at angle values.
        left_vis=float(np.nanmedian(array[first:last+1,[23,25,27],3]))
        right_vis=float(np.nanmedian(array[first:last+1,[24,26,28],3]))
        side="left_side" if left_vis>=right_vis else "right_side"
        view=side if check=="squat_depth" else "front"
        joints=(23,25,27) if side=="left_side" else (24,26,28)
        def landmarks(frame):
            result=[]
            for x,y,z,visibility in array[frame]:
                result.append(Landmark(float(x)/(width if coordinate_mode=="pixels" else 1),
                                       float(y)/(height if coordinate_mode=="pixels" else 1),float(z),float(visibility),None)
                              if all(np.isfinite(v) for v in (x,y,z,visibility)) and 0<=visibility<=1 else None)
            return tuple(result)
        angles=[]
        for frame in range(first,last+1):
            pts=landmarks(frame); required=[pts[j] for j in joints]
            value=landmark_angle_degrees(*required,width,height) if all(p is not None and p.visibility>=cfg.rules.min_visibility for p in required) else None
            angles.append(value)
        smooth=[median([a for a in angles[max(0,i-3):i+4] if a is not None])
                if any(a is not None for a in angles[max(0,i-3):i+4]) else None for i in range(len(angles))]
        bottom=min((i for i,a in enumerate(smooth) if a is not None),key=lambda i:smooth[i],default=None)
        start_ms,end_ms=round(first*1000/30),round((last+1)*1000/30)
        clock=FakeClock(); ids=SequentialIds("public-"+str(number))
        engine=RuleBasedCoachingEngine(cfg,clock,ids); engine.reset(ctx)
        traces.append({"kind":"context","now_ns":timeline_ns,"scenario":"real_public_smoke","context":asdict(ctx)})
        def meta(label,t):
            return EventMeta("1.0.1",f"{rid}-{label}",session,set_id,1,t,clock.now_ns(),"motion")
        last_real=min(last+1,len(array)-1)
        for frame in range(first,last_real+1):
            t=round(frame*1000/30); clock.set_ns(timeline_ns+(t-start_ms)*1000000)
            closed=frame==last+1
            phase="unknown" if bottom is None else "turning" if abs((frame-first)-bottom)<=3 else "lowering" if frame-first<bottom else "rising"
            if closed: phase="ready"
            points=landmarks(frame); tracking="tracked" if any(p is not None for p in points) else "no_person"
            frame_meta=FrameMeta("1.0.1",session,frame,t,width,height,clock.now_ns())
            pose=PoseFrame(frame_meta,points,tracking,view,"manual",None,(),analysis)
            events=()
            if frame==first:
                events=(RepEvent(meta("start",t),"rep.started",rid,"squat",1,"started",start_ms,None,first,None,None,None),)
            if closed:
                events=(RepEvent(meta("close",t),"rep.closed",rid,"squat",1,"completed",start_ms,end_ms,first,last,1,None),)
                if tracking=="no_person":
                    # Use the explicit boundary path instead of claiming a
                    # live count could advance on a no-person observation.
                    last_real=last; break
            motion=MotionResult(MotionFrame(frame_meta,set_id,"squat",phase,start_ms,
                                            None if closed else rid,1 if closed else 0,tracking!="no_person",(),None,None,analysis),events)
            output=engine.process(pose,motion,ctx)
            qualities.extend(output.quality_events); feedbacks.extend(output.feedback_events)
            traces.append({"kind":"frame","now_ns":clock.now_ns(),"pose":asdict(pose),"motion":asdict(motion)})
        boundary=Boundary(1,set_id,end_ms+34,last_real,"stop")
        clock.set_ns(timeline_ns+(boundary.at_t_ms-start_ms)*1000000)
        endings=() if not engine.open_rep_ids else (
            RepEvent(meta("close",end_ms),"rep.closed",rid,"squat",1,"completed",start_ms,end_ms,first,last,1,None),)
        output=engine.flush(endings,boundary,ctx)
        qualities.extend(output.quality_events)
        traces.append({"kind":"boundary","now_ns":clock.now_ns(),"boundary":asdict(boundary),"rep_events":[asdict(e) for e in endings]})
        final=next(q for q in reversed(qualities) if q.rep_id==rid and q.stage=="final")
        assessed=next(c for c in final.checks if c.check_id==check)
        common={"session_id":session,"set_id":set_id,"rep_id":rid,"check_id":check,
                "participant_id":"public_p001","split":"smoke","exercise_id":"squat","view":view,
                "profile_id":profile,"check_version":assessed.check_version,"source_video_id":video_id,
                "data_version":"REHAB26-v1","interval_kind":"rep_boundary"}
        labels.append({**common,"verdict":truth,"start_ms":start_ms,"end_ms":end_ms,
                       "annotator":"original_dataset_physiotherapist","notes":"Mapped original error code; no new manual annotation"})
        predictions.append({**common,"verdict":assessed.verdict,"start_ms":assessed.start_ms,"end_ms":assessed.end_ms})
        diagnostics.append({**common,"truth":truth,"prediction":assessed.verdict,"reason":assessed.reason_code,
                            "source_first_frame":first,"source_last_frame":last,"features":[asdict(m) for m in assessed.metrics]})
        timeline_ns=clock.now_ns()+1_000_000_000
    columns=("session_id","set_id","rep_id","check_id","verdict","start_ms","end_ms","participant_id",
             "split","annotator","notes","exercise_id","view","profile_id","check_version","source_video_id",
             "data_version","interval_kind")
    _csv(out/"labels.csv",labels,columns); _csv(out/"predictions.csv",predictions,columns)
    write_jsonl(out/"input_stream.jsonl",traces)
    write_jsonl(out/"quality_events.jsonl",qualities); write_jsonl(out/"feedback_events.jsonl",feedbacks)
    write_jsonl(out/"diagnostics.jsonl",diagnostics)
    write_json(out/"config_snapshot.json",cfg.to_dict())
    metrics=evaluate_csv(out/"predictions.csv",out/"labels.csv",out/"evaluation")
    manifest={"source":"https://zenodo.org/records/23018128","source_type":"real_public",
              "purpose":"single-person functional smoke test, not independent validation",
              "participant_count":1,"labeled_check_rows":len(labels),"thresholds_calibrated":False,
              "geometry_adapter_phase":"7-frame median knee angle; turning +/-3 frames around minimum",
              "rep_boundaries":"original annotation (conditional on ground-truth repetition bounds)",
              "runtime_clock":"deterministic replay timeline, not real camera-capture latency",
              "view_selection":"cam1, author orientation exactly 0 or 90 degrees; side chosen by median visibility",
              "labels":"only target error or author-correct reps; other error types excluded and counted",
              "excluded":dict(excluded),"config_hash":cfg.digest(),"image_dimensions":source,
              "coordinate_mode":coordinate_mode,"xy_abs_99th_percentile":xy_percentile,
              "coordinate_note":"Dataset page describes pixel coordinates; downloaded 2d member is consistent with normalized image coordinates. Mode is explicit and recorded, not silently rescaled twice.",
              "input_sha256":{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (pose_file,labels_file,metadata_file)},
              "not_validated":["cross-person generalization","real B phase/counting","pushup real data",
                               "squat torso/symmetry fine-grained accuracy","live device end-to-end latency"]}
    write_json(out/"manifest.json",manifest)
    report=["# 真实小样本试跑", "", "本轮仅用于跑通与发现问题。单人样本、固定实验阈值、原作者周期边界；未做独立泛化验收。", "",
            "| 检查项 | 标签行 | TP | FP | FN（已判） | 覆盖率 | 总体错误召回 |", "|---|---:|---:|---:|---:|---:|---:|"]
    for check,values in metrics["by_check"].items():
        def fmt(key):
            value=values[key]; return "不可计算" if value is None else f"{value:.3f}"
        report.append(f"| {check} | {values['labeled_count']} | {values['tp']} | {values['fp']} | {values['fn_on_decided']} | {fmt('coverage')} | {fmt('operational_error_recall')} |")
    report += ["", "所有样本及错例见 diagnostics.jsonl，不能把本轮结果称为跨人准确率。",
               "躯干和对称性同时执行，但没有对应真值，因此不为它们填造分类指标。俯卧撑本轮保留合成回归验证。",
               "原始标注给的是动作区间，不是错误区间；本轮不计算错误定位 IoU。",
               "", "来源：https://zenodo.org/records/23018128；请遵守该数据的非商业研究条件。"]
    (out/"report.md").write_text("\n".join(report)+"\n",encoding="utf-8")
    return {"rows":len(labels),"participant_count":1,"by_check":metrics["by_check"],"out":str(out.resolve())}
