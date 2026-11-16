"""Post-hoc hip-height proxy study after knee-angle failure analysis.

This explicitly reuses the viewed held-out subjects. It does not create a new
independent test result or enable the candidate in the production C engine.
"""
import itertools
import json
import math
import sys
from dataclasses import asdict,replace
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from movesight.coaching.research import _prepare,_cached
from movesight.coaching._core.rules import evaluate_checks
from movesight.coaching._core.rules.side_view import _observe,_stable
from movesight.coaching.config import config_from_dict
from movesight.coaching.io import write_json,write_jsonl
from movesight.coaching.public_sample import write_csv,sha256


def features(cache,settings):
    records=[]
    for rep,samples,close,context in cache:
        if rep.check!="squat_depth": continue
        base=evaluate_checks(samples,close,context,settings)[0]
        reason=base.reason_code
        if reason in (None,"EXPERIMENTAL_PROJECTION_DEVIATION","BORDERLINE_OR_UNSTABLE_EVIDENCE"):
            rows=[]
            for i,(pose,motion) in enumerate(samples):
                if motion.phase!="turning": continue
                observation=_observe(i,pose,motion,"squat_depth",settings)
                if observation.angle is not None:
                    hip,knee=(pose.landmarks[j] for j in observation.joints[:2])
                    dx=(knee.x-hip.x)*pose.meta.width; dy=(knee.y-hip.y)*pose.meta.height
                    length=math.hypot(dx,dy)
                    observation=replace(observation,angle=dy/length if length>=settings.min_reference_length_px else None)
                rows.append(observation)
            reason=None
        else: rows=[]
        records.append((rep,rows,reason))
    return records


def judge(rows,reason,low,high,settings):
    if reason: return "unknown",reason
    valid=[r for r in rows if r.angle is not None]
    if len(valid)<settings.min_valid_samples or len(valid)/len(rows)<settings.min_valid_coverage:
        return "unknown","INSUFFICIENT_HEIGHT_EVIDENCE"
    if _stable(rows,lambda v:v<=low,settings): return "pass",None
    if _stable(rows,lambda v:v>=high,settings) and sum(r.angle>=high for r in valid)/len(valid)>=settings.min_valid_coverage:
        return "fail","EXPLORATORY_HIP_HEIGHT"
    return "unknown","BORDERLINE_OR_UNSTABLE_EVIDENCE"


def score(records,low,high,settings):
    values=[(r.truth,judge(rows,reason,low,high,settings)[0]) for r,rows,reason in records]
    tp=sum(t==p=="fail" for t,p in values); fp=sum(t=="pass" and p=="fail" for t,p in values)
    fn=sum(t=="fail" and p=="pass" for t,p in values); failures=sum(t=="fail" for t,p in values)
    decided=sum(p!="unknown" for t,p in values)
    return {"n":len(values),"tp":tp,"fp":fp,"fn_on_decided":fn,"gt_fail_count":failures,
        "coverage":decided/len(values) if values else None,
        "operational_error_recall":tp/failures if failures else None,
        "decided_precision":tp/(tp+fp) if tp+fp else None,
        "decided_recall":tp/(tp+fn) if tp+fn else None,
        "decided_f1":2*tp/(2*tp+fp+fn) if 2*tp+fp+fn else None}


def run(out):
    out=Path(out); out.mkdir(parents=True,exist_ok=False)
    root=Path(__file__).resolve().parents[1]
    source=root/"outputs/research_v03_final"
    config=config_from_dict(json.loads((source/"baseline_calibration/config_snapshot.json").read_text(encoding="utf-8")))
    plan={"status":"post_hoc_exploratory","trigger":"knee-angle false negatives already inspected",
        "feature":"(knee_pixel_y - hip_pixel_y) / pixel thigh length during fixed original turning window",
        "calibration_participants":["Petra","Terka"],"reused_viewed_subjects":["Honza","Mima","Vasil"],
        "pass_grid":[0,.1,.2,.3],"fail_grid":[.3,.4,.5,.6],
        "selection":"minimize calibration FP; maximize operational recall; maximize coverage; wider unknown band",
        "shared_gates":"original visibility, view, timing and coverage gates retained; candidate also rejects thigh <5 pixels",
        "promotion":"none; new independently held-out annotated recordings required"}
    write_json(out/"exploratory_plan.json",plan)
    train,_=_prepare(root/"data/public/rehab26",plan["calibration_participants"],"calibration")
    training=features(_cached(train,config),config.rules)
    grid=[]
    for low,high in itertools.product(plan["pass_grid"],plan["fail_grid"]):
        if low>=high: continue
        grid.append({"pass_max":low,"fail_min":high,**score(training,low,high,config.rules)})
    winner=max(grid,key=lambda r:(-r["fp"],r["operational_error_recall"] or 0,r["coverage"] or 0,r["fail_min"]-r["pass_max"]))
    write_json(out/"calibration_grid.json",grid); write_json(out/"selected_thresholds.json",winner)
    viewed,_=_prepare(root/"data/public/rehab26",plan["reused_viewed_subjects"],"post_hoc_reused")
    reused=features(_cached(viewed,config),config.rules)
    diagnostics=[]
    for split,records in (("calibration",training),("post_hoc_reused",reused)):
        for rep,rows,reason in records:
            verdict,why=judge(rows,reason,winner["pass_max"],winner["fail_min"],config.rules)
            valid=[r.angle for r in rows if r.angle is not None]
            diagnostics.append({"split":split,"identity":rep.identity,"person":rep.person,"truth":rep.truth,
                "prediction":verdict,"reason":why,"minimum_height_ratio":min(valid) if valid else None,
                "maximum_height_ratio":max(valid) if valid else None,"source_first_frame":rep.first,"source_last_frame":rep.last})
    write_jsonl(out/"diagnostics.jsonl",diagnostics)
    report={"status":"post_hoc_exploratory_not_independent","plan_sha256":sha256(out/"exploratory_plan.json"),
        "selected_thresholds":{"pass_max":winner["pass_max"],"fail_min":winner["fail_min"]},
        "calibration":score(training,winner["pass_max"],winner["fail_min"],config.rules),
        "reused_viewed_subjects":score(reused,winner["pass_max"],winner["fail_min"],config.rules),
        "baseline_reused_subjects":json.loads((source/"baseline_test/evaluation/metrics.json").read_text(encoding="utf-8"))["by_check"]["squat_depth"],
        "production_enabled":False,"next_validation":"freeze candidate, obtain unseen participants and actual B pairing before promotion",
        "limitations":["test subjects were already viewed before proposing this proxy","only 3 reused participants and 6 depth-error labels",
            "same author bounds and knee-angle phase adapter","relative 2D height is still a projection proxy"]}
    write_json(out/"report.json",report)
    print(json.dumps(report,indent=2))


if __name__=="__main__":
    if len(sys.argv)!=2: raise SystemExit("Usage: py -3.13 scripts/explore_depth_proxy.py OUTPUT_DIR")
    run(sys.argv[1])
