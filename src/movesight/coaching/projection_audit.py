"""Research-only scoring of REHAB24 projected motion-capture geometry.

These are author-projected GT joints, not MediaPipe detector observations.
Visibility, camera dimensions and fine-grained error labels are absent. This
module does not construct PoseFrames or enable any production quality rule.
"""
import csv
import json
from pathlib import Path
from statistics import median

from .geometry import angle_degrees, projected_angle_observable, shoulder_span_to_torso
from .config import RuleSettings
from ._core.rules.side_view import _Observation, _stable
from .evaluation import evaluate_csv
from .io import write_json, write_jsonl
from .public_sample import sha256, write_csv


def _decision(values, first, *, range_rule, settings, phase_values=None):
    rows=[_Observation(i,round((first+i)*1000/30),"turning",value,None,(),None)
          for i,value in enumerate(values)]
    if range_rule:
        # A reliability gate must not move the inferred bottom to an easier
        # observable frame. Retain the raw-angle locator, then censor scoring.
        locator=values if phase_values is None else phase_values
        smoothed=[median(v for v in locator[max(0,i-3):i+4] if v is not None)
                  if any(v is not None for v in locator[max(0,i-3):i+4]) else None for i in range(len(locator))]
        candidates=[i for i,v in enumerate(smoothed) if v is not None]
        if not candidates: return {"verdict":"unknown","reason":"NO_GEOMETRY"}
        bottom=min(candidates,key=lambda i:smoothed[i])
        rows=rows[max(0,bottom-3):bottom+4]
        good=lambda v:v<=settings.pushup_range_pass_max_deg
        bad=lambda v:v>=settings.pushup_range_fail_min_deg
    else:
        good=lambda v:v>=settings.pushup_trunk_pass_min_deg
        bad=lambda v:v<=settings.pushup_trunk_fail_max_deg
    valid=[r for r in rows if r.angle is not None]
    if len(valid)<settings.min_valid_samples or len(valid)/len(rows)<settings.min_valid_coverage:
        return {"verdict":"unknown","reason":"INSUFFICIENT_GEOMETRY"}
    if not range_rule and settings.pushup_trunk_max_shoulder_span_ratio is not None:
        times = [rows[0].t_ms, *[r.t_ms for r in valid], rows[-1].t_ms + round(1000/30)]
        if max(b-a for a,b in zip(times,times[1:])) > settings.max_gap_ms:
            return {"verdict":"unknown","reason":"TRACKING_GAP"}
    good_window=_stable(rows,good,settings); bad_window=_stable(rows,bad,settings)
    verdict="unknown"; evidence=()
    if range_rule and good_window:
        verdict,evidence="pass",good_window
    elif bad_window and (not range_rule or sum(bad(r.angle) for r in valid)/len(valid)>=settings.min_valid_coverage):
        boundaries=[rows[0].t_ms,*[r.t_ms for r in valid],rows[-1].t_ms]
        if range_rule and max(b-a for a,b in zip(boundaries,boundaries[1:]))>settings.stable_window_ms:
            return {"verdict":"unknown","reason":"TURNING_WINDOW_UNOBSERVED"}
        verdict,evidence="fail",bad_window
    elif not range_rule and good_window and sum(good(r.angle) for r in valid)/len(valid)>=settings.min_valid_coverage:
        boundaries=[rows[0].t_ms,*[r.t_ms for r in valid],rows[-1].t_ms+round(1000/30)]
        guarded = settings.projection_observability_enabled or settings.pushup_trunk_max_shoulder_span_ratio is not None
        if guarded and max(b-a for a,b in zip(boundaries,boundaries[1:]))>settings.stable_window_ms:
            return {"verdict":"unknown","reason":"OBSERVATION_WINDOW_UNOBSERVED"}
        verdict,evidence="pass",good_window
    return {"verdict":verdict,"reason":"BORDERLINE_OR_UNSTABLE" if verdict=="unknown" else None,
        "minimum_deg":min(r.angle for r in valid),"maximum_deg":max(r.angle for r in valid),
        "first_evidence_frame":first+evidence[0].index if evidence else None,
        "last_evidence_frame":first+evidence[-1].index if evidence else None}


def assess_projection(frames,first,settings=None):
    settings=settings or RuleSettings(experimental_rules_enabled=True)
    sides={}
    for side,(shoulder,elbow,wrist,hip,ankle) in {"left":(7,8,9,16,18),"right":(12,13,14,21,23)}.items():
        ranges=[angle_degrees(tuple(f[shoulder]),tuple(f[elbow]),tuple(f[wrist])) for f in frames]
        trunks=[angle_degrees(tuple(f[shoulder]),tuple(f[hip]),tuple(f[ankle])) for f in frames]
        raw_ranges=ranges[:];rejected={"range":0,"trunk":0}
        if settings.projection_observability_enabled:
            for name,joints,values in (("range",(shoulder,elbow,wrist),ranges),("trunk",(shoulder,hip,ankle),trunks)):
                for i,f in enumerate(frames):
                    if not projected_angle_observable(*(tuple(f[j]) for j in joints),
                            min_length=settings.min_reference_length_px,min_ratio=settings.min_angle_segment_ratio):
                        values[i]=None;rejected[name]+=1
        limit = settings.pushup_trunk_max_shoulder_span_ratio
        view_rejections = 0
        if limit is not None:
            far_shoulder = 12 if side == "left" else 7
            for i, f in enumerate(frames):
                ratio = shoulder_span_to_torso(f[shoulder], f[far_shoulder], f[hip], settings.min_reference_length_px)
                if ratio is None or ratio >= limit:
                    trunks[i] = None
                    view_rejections += 1
        checks={"range":_decision(ranges,first,range_rule=True,settings=settings,phase_values=raw_ranges),
                "trunk":_decision(trunks,first,range_rule=False,settings=settings)}
        if settings.projection_observability_enabled:
            for name,result in checks.items():
                result['unresolved_segment_frames']=rejected[name]
                if result['verdict']=='unknown' and rejected[name] and result['reason'] in ('NO_GEOMETRY','INSUFFICIENT_GEOMETRY'):
                    result['reason']='UNRESOLVED_PROJECTED_SEGMENT'
        if limit is not None:
            trunk = checks["trunk"]
            trunk["unresolved_trunk_view_frames"] = view_rejections
            if view_rejections > rejected["trunk"] and trunk["reason"] in ("INSUFFICIENT_GEOMETRY", "UNRESOLVED_PROJECTED_SEGMENT"):
                trunk["reason"] = "UNRESOLVED_TRUNK_PROJECTION"
        results=[v["verdict"] for v in checks.values()]
        overall="fail" if "fail" in results else "pass" if all(v=="pass" for v in results) else "unknown"
        sides[side]={"checks":checks,"screening_verdict":overall}
    verdicts={side["screening_verdict"] for side in sides.values()}
    return {"verdict":next(iter(verdicts)) if len(verdicts)==1 else "unknown","sides":sides,
            "reason":"SIDE_DISAGREEMENT" if len(verdicts)>1 else None}


def run_projection_audit(data_root,plan_path,out):
    import numpy as np
    root,plan_path,out=map(Path,(data_root,plan_path,out))
    if out.exists() and any(out.iterdir()): raise ValueError("Choose a fresh projection audit directory")
    plan=json.loads(plan_path.read_text(encoding="utf-8"))
    lock=json.loads(plan_path.with_name("c_rehab24_data_lock.json").read_text(encoding="utf-8"))
    expected={r["path"]:r["sha256"] for r in lock["poses"]["files"]}
    expected_labels=next(r["sha256"] for r in lock["metadata"] if r["path"]=="Segmentation.csv")
    if sha256(root/"Segmentation.csv")!=expected_labels: raise ValueError("Annotation SHA-256 differs from frozen source")
    if plan["fps"]!=30 or plan["camera"]!=17: raise ValueError("This audit supports the frozen 30 FPS camera 17 plan")
    rule=plan["rules"]
    settings=RuleSettings(experimental_rules_enabled=True,pushup_range_pass_max_deg=rule["range_pass_deg"],
        pushup_range_fail_min_deg=rule["range_fail_deg"],pushup_trunk_pass_min_deg=rule["trunk_pass_deg"],
        pushup_trunk_fail_max_deg=rule["trunk_fail_deg"],stable_window_ms=rule["stable_ms"],
        min_valid_samples=rule["minimum_samples"],min_valid_coverage=rule["minimum_coverage"])
    out.mkdir(parents=True,exist_ok=True); write_json(out/"frozen_plan.json",plan)
    raw=list(csv.DictReader((root/"Segmentation.csv").open(encoding="utf-8-sig"),delimiter=";"))
    labels=[]; predictions=[]; diagnostics=[]; provenance=[]
    for video in plan["recordings"]:
        member=f"Ex3/{video}-c17-30fps.npy"
        path=root/"poses"/member
        if sha256(path)!=expected.get(member): raise ValueError("Pose SHA-256 differs from frozen source")
        array=np.load(path,allow_pickle=False)
        if array.ndim!=3 or array.shape[1:]!=(26,2): raise ValueError("Expected author (frames,26,2) pixel joints")
        provenance.append({"video":video,"path":str(path.relative_to(root)),"sha256":sha256(path),"shape":list(array.shape)})
        for row in (r for r in raw if r["video_id"]==video):
            if row["exercise_id"]!="3" or row["mocap_erroneous"]!="0" or row["cam17_orientation"]!="profile":
                raise ValueError("Plan/input mismatch; do not silently drop an inconvenient rep")
            first,last=int(row["first_frame"]),int(row["last_frame"])
            if not 0<=first<=last<len(array): raise ValueError("Annotation outside pose recording")
            result=assess_projection(array[first:last+1],first,settings)
            identity=video+"-"+row["repetition_number"]
            common={"session_id":video,"set_id":video,"rep_id":identity,"check_id":"projection_screening_research",
                "start_ms":round(first*1000/30),"end_ms":round((last+1)*1000/30),"participant_id":row["person_id"],
                "exercise_id":"incline_pushup","view":"author_profile","profile_id":"rehab24_geometry_audit_v1",
                "check_version":"1.0.0","source_video_id":video,"data_version":"REHAB24-6-v1","split":"frozen_threshold_audit",
                "interval_kind":"rep_boundary"}
            truth="pass" if row["correctness"]=="1" else "fail"
            labels.append({**common,"verdict":truth,"annotator":"original_physiotherapist",
                "notes":"Overall table-push-up correctness, no per-check error labels"})
            predictions.append({**common,"verdict":result["verdict"]})
            diagnostics.append({**common,"truth":truth,**result,"source_first_frame":first,"source_last_frame":last})
    write_csv(out/"labels.csv",labels); write_csv(out/"predictions.csv",predictions)
    write_jsonl(out/"diagnostics.jsonl",diagnostics)
    metrics=evaluate_csv(out/"predictions.csv",out/"labels.csv",out/"evaluation")
    report={"plan_sha256":sha256(plan_path),"labels_sha256":sha256(root/"Segmentation.csv"),"recordings":provenance,
        "participants":len({r["participant_id"] for r in labels}),"repetitions":len(labels),"screening_metrics":metrics["overall"],
        "thresholds_tuned":False,"canonical_C_evaluated":False,"safe_rules_enabled":False,
        "limitations":["Projected motion capture GT, not camera pose detection; no visibility confidence was invented",
            "Table-supported inclined push-ups, not floor push-ups",
            "Overall correctness labels cannot identify range/trunk mistakes; metrics only measure aggregate screening association",
            "Original rep bounds and geometry-derived phases replace B; no actual A/B/D pipeline",
            "Both sides evaluated, agreement required; no favorable-side selection",
            "No production promotion; no generalization claim beyond this small public subset"]}
    write_json(out/"report.json",report)
    return report
