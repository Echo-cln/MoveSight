"""MM-Fit real-pose smoke test; no quality labels or per-rep bounds are invented."""
import csv
from collections import Counter
from dataclasses import asdict, replace
from pathlib import Path
from .config import CoachingConfig
from .demo import execute_stream, export_result
from .geometry import landmark_angle_degrees
from .io import write_json, loads, dumps
from .public_sample import sha256, write_csv
from movesight.contracts.models import (Boundary, EventMeta, FrameMeta, Landmark,
    MotionFrame, MotionResult, PoseFrame, RepEvent, SetContext)

# OpenPose COCO-18 index -> MediaPipe-33 index; absent joints stay None.
COCO_TO_MEDIAPIPE={0:0,2:12,3:14,4:16,5:11,6:13,7:15,8:24,9:26,10:28,
                   11:23,12:25,13:27,14:5,15:2,16:8,17:7}


def convert_pose(xy):
    import math
    points=[None]*33
    for source,target in COCO_TO_MEDIAPIPE.items():
        x,y=float(xy[0,source]),float(xy[1,source])
        if math.isfinite(x) and math.isfinite(y) and not (x==0 and y==0):
            # The download has x/y only. Zero visibility is an explicit
            # conservative unobservable marker, not a measured probability.
            points[target]=Landmark(x/1280,y/720,0.0,0.0,None)
    return tuple(points)


def run_mmfit(data_root,output_dir):
    import numpy as np
    root,out=Path(data_root),Path(output_dir)
    if out.exists() and any(out.iterdir()): raise ValueError("Choose a fresh MM-Fit output directory")
    cfg=replace(CoachingConfig(),config_version="c-0.3.0-mmfit-probe",
        rules=replace(CoachingConfig().rules,experimental_rules_enabled=True))
    rows=[{"kind":"header","schema_version":"2.0.0","synthetic":False,
        "coaching_config":cfg.to_dict(),"id_prefix":"mmfit-probe","session_config_hash":cfg.digest(),
        "pose_source":"real MM-Fit OpenPose 2D","motion_source":"synthetic 3-second protocol probes, not true repetitions"}]
    recordings=[]; segments=[]; geometries=[]; timeline=1_000_000_000
    for workout in ("w00","w01"):
        pose_path=root/f"mm-fit/{workout}/{workout}_pose_2d.npy"
        label_path=root/f"mm-fit/{workout}/{workout}_labels.csv"
        array=np.load(pose_path,mmap_mode="r",allow_pickle=False)
        if array.ndim!=3 or array.shape[0]!=2 or array.shape[2]!=19: raise ValueError("Expected [2,frames,19] COCO-18 plus frame-id column")
        frame_ids=array[0,:,0]
        if not np.array_equal(frame_ids,array[1,:,0]) or not np.all(np.diff(frame_ids)>0) or not np.all(frame_ids==np.floor(frame_ids)):
            raise ValueError("Invalid/nonmonotonic source frame IDs")
        with label_path.open(newline="",encoding="utf-8") as stream:
            labels=[r for r in csv.reader(stream) if r[3]=="pushups"]
        recordings.append({"workout":workout,"shape":list(array.shape),"pose_sha256":sha256(pose_path),
            "labels_sha256":sha256(label_path),"first_source_frame":int(frame_ids[0]),"last_source_frame":int(frame_ids[-1])})
        for number,(start,end,count,activity) in enumerate(labels,1):
            start,end,count=int(start),int(end),int(count)
            indices=np.flatnonzero((frame_ids>=start)&(frame_ids<=end))
            if not len(indices): raise ValueError("Annotated pushup set has no matching frames")
            sid=f"mmfit-{workout}-set{number}"
            # Inspect all frames in the author-labeled set; retain left/right
            # measurements separately, without fitness verdicts or confidence.
            for index in indices:
                pts=convert_pose(array[:,index,1:])
                record={"workout":workout,"set":number,"source_frame_id":int(frame_ids[index])}
                for side,joints,trunk in (("left",(11,13,15),(11,23,27)),("right",(12,14,16),(12,24,28))):
                    for feature,ids in (("elbow_deg",joints),("trunk_deg",trunk)):
                        group=[pts[j] for j in ids]
                        record[side+"_"+feature]=landmark_angle_degrees(*group,1280,720) if all(p is not None for p in group) else None
                geometries.append(record)
            probe=indices[frame_ids[indices]<frame_ids[indices[0]]+90]
            first,last=int(frame_ids[probe[0]]),int(frame_ids[probe[-1]])
            begin,finish=round(first*1000/30),round((last+1)*1000/30)
            ctx=SetContext(sid,sid,1,"pushup","manual","pushup_side_v1",
                ("pushup_range","pushup_trunk_control"),cfg.digest(),"offline")
            rows.append({"kind":"context","now_ns":timeline,"context":asdict(ctx)})
            rid=sid+"-synthetic-probe"
            for index in probe:
                fid=int(frame_ids[index]); t=round(fid*1000/30); now=timeline+(t-begin)*1_000_000
                meta=FrameMeta("2.0.0",sid,fid,t,1280,720,now)
                pose=PoseFrame(meta,convert_pose(array[:,index,1:]),"low_quality","unknown","unknown",None,
                    ("SOURCE_CONFIDENCE_ABSENT","SOURCE_VIEW_UNLABELED"))
                started=RepEvent(EventMeta("2.0.0",rid+"-start",sid,sid,1,begin,now,"motion"),
                    "rep.started",rid,"pushup",1,"started",begin,None,first,None,None,None)
                # Turning is deliberately a synthetic probe phase. The lack
                # of observed view/confidence must still prevent grading.
                motion=MotionResult(MotionFrame(meta,1,sid,"pushup","turning",begin,rid,0,True,(),None,None),
                    (started,) if fid==first else ())
                rows.append({"kind":"frame","now_ns":now,"pose":asdict(pose),"motion":asdict(motion)})
            now=timeline+(finish-begin)*1_000_000
            close=RepEvent(EventMeta("2.0.0",rid+"-close",sid,sid,1,finish,now,"motion"),"rep.closed",rid,
                "pushup",1,"completed",begin,finish,first,last,1,None)
            rows.append({"kind":"boundary","now_ns":now,"boundary":asdict(Boundary(1,sid,finish,last,"stop")),"rep_events":[asdict(close)]})
            segments.append({"workout":workout,"set_index":number,"annotated_first":start,"annotated_last":end,
                "author_repetition_count":count,"available_frames":len(indices),"probe_frames":len(probe),
                "probe_is_true_repetition":False})
            timeline=now+1_000_000_000
    result=execute_stream(loads(dumps(rows)))
    summary=export_result(result,out,origin="MM-Fit real poses + synthetic B probe lifecycle")
    finals=[q for q in result["qualities"] if q.stage=="final"]
    if not all(q.overall=="unknown" for q in finals): raise AssertionError("Missing observability must prevent grading")
    write_csv(out/"raw_geometry.csv",geometries,("workout","set","source_frame_id","left_elbow_deg","right_elbow_deg","left_trunk_deg","right_trunk_deg"))
    report={"source":"https://mmfit.github.io/","code_reference":"https://github.com/KDMStromback/mm-fit",
        "recordings":recordings,"segments":segments,"author_pushup_sets":len(segments),
        "author_repetition_count":sum(s["author_repetition_count"] for s in segments),
        "real_pose_frames_inspected":len(geometries),"protocol_probes":len(finals),
        "all_probes_unknown":all(q.overall=="unknown" for q in finals),"quality_metrics":None,
        "reason_counts":dict(Counter(c.reason_code for q in finals for c in q.checks)),
        "pixel_canvas":{"width":1280,"height":720,"source":"paper section 3.1 body text; table contains conflicting 1080x720",
            "note":"used to normalize then recover original pixel angles; not independently verified video metadata"},
        "source_confidence":"not in 2D array; zero marker and None presence, no invented confidence",
        "source_view":"not labeled; unknown",
        "rep_bounds":"only set bounds/counts exist; synthetic three-second windows are protocol probes only",
        "limitations":["no form-quality ground truth","no per-rep segmentation evaluation","no physical camera metadata verification",
            "do not interpret probe completed_count as true pushup count","raw angle statistics are not fitness judgments"]}
    write_json(out/"research_report.json",report)
    return report
