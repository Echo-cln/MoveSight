"""Reproduce the frozen two-person calibration / three-person held-out study."""
import itertools
import json
from collections import Counter
from dataclasses import replace
from pathlib import Path
from ._boundary import to_core
from ._core.rules import evaluate_checks
from .config import CoachingConfig
from .io import write_json, write_jsonl
from .public_sample import (MAPPING, assess_reps, closed_event, prepare_recording, sha256)
from .runtime import FakeClock


def _prepare(root,people,split):
    reps=[]; provenance=[]
    for person in people:
        for cam in (1,3):
            name=f"ex6_{person}_cam{cam}"
            rows,record=prepare_recording(root/f"poses/mediapipe/ex6/{name}_2d.npy",root/"Segmentation.csv",
                root/f"metadata/{name}.json",split=split)
            reps.extend(rows); provenance.append(record)
    return reps,provenance


def _cached(reps,config):
    cached=[]
    for rep in reps:
        ctx=rep.context(config)
        private_ctx=replace(to_core(ctx),required_check_ids=(rep.check,))
        samples=tuple((to_core(p,ctx),to_core(m,ctx)) for p,m in rep.samples)
        cached.append((rep,samples,to_core(closed_event(rep,FakeClock(1_000_000_000))),private_ctx))
    return cached


def _score(cache,settings,check):
    values=[]
    for rep,samples,close,ctx in cache:
        if rep.check==check:
            prediction=evaluate_checks(samples,close,ctx,settings)[0]
            values.append((rep.truth,prediction.verdict))
    tp=sum(a==b=="fail" for a,b in values)
    fp=sum(a=="pass" and b=="fail" for a,b in values)
    decided=sum(b!="unknown" for a,b in values)
    failures=sum(a=="fail" for a,b in values)
    return {"n":len(values),"tp":tp,"fp":fp,"decided":decided,"gt_fail":failures,
        "coverage":decided/len(values) if values else None,
        "operational_error_recall":tp/failures if failures else None}


def calibrate(reps,baseline,plan):
    cache=_cached(reps,baseline); choices={}; grid=[]
    pairs={"squat_depth":("squat_depth_pass_max_deg","squat_depth_fail_min_deg"),
           "squat_knee_alignment":("squat_knee_pass_max_ratio","squat_knee_fail_min_ratio")}
    for check,(lo,hi) in pairs.items():
        candidates=[]
        for low,high in itertools.product(plan[lo],plan[hi]):
            if low>=high: continue
            settings=replace(baseline.rules,**{lo:low,hi:high})
            score=_score(cache,settings,check)
            row={"check_id":check,lo:low,hi:high,**score}
            grid.append(row)
            rank=(-score["fp"],score["operational_error_recall"] or 0,score["coverage"] or 0,high-low)
            candidates.append((rank,row))
        if not candidates or not candidates[0][1]["n"]: raise ValueError("Missing calibration samples")
        winner=max(candidates,key=lambda item:item[0])[1]
        choices[lo]=winner[lo]; choices[hi]=winner[hi]
    return replace(baseline,config_version="c-0.4.0-rehab-calibrated-experimental",rules=replace(baseline.rules,**choices)),grid


def run_study(data_root,plan_file,output_dir):
    root,plan_file,out=map(Path,(data_root,plan_file,output_dir))
    if out.exists() and any(out.iterdir()): raise ValueError("Choose a fresh study output directory")
    plan=json.loads(plan_file.read_text(encoding="utf-8")); protocol=plan["rehab26"]
    calibration=protocol["calibration_participants"]; heldout=protocol["held_out_participants"]
    if set(calibration)&set(heldout): raise ValueError("Participant leakage between splits")
    out.mkdir(parents=True,exist_ok=True)
    write_json(out/"frozen_plan.json",plan)
    baseline=replace(CoachingConfig(),config_version="c-0.4.0-rehab-baseline-experimental",
                     rules=replace(CoachingConfig().rules,experimental_rules_enabled=True))
    train,train_sources=_prepare(root,calibration,"calibration")
    selected,grid=calibrate(train,baseline,protocol["calibration"])
    # Persist the selected config before any held-out pose is prepared/scored.
    write_json(out/"calibration_grid.json",grid)
    write_json(out/"selected_config.json",selected.to_dict())
    write_json(out/"calibration_lock.json",{"plan_sha256":sha256(plan_file),
        "selected_config_sha256":sha256(out/"selected_config.json"),"coaching_config_hash":selected.digest(),
        "calibration_participants":calibration,"held_out_participants":heldout,
        "lock_order":"configuration written before held-out pose preparation",
        "source_labels_sha256":sha256(root/"Segmentation.csv")})
    print("Calibration locked; preparing held-out subjects",flush=True)
    test,test_sources=_prepare(root,heldout,"test")
    results={}
    for name,cfg in (("baseline",baseline),("calibrated",selected)):
        for split,reps,provenance in (("calibration",train,train_sources),("test",test,test_sources)):
            key=name+"_"+split
            results[key]=assess_reps(reps,cfg,out/key,provenance=provenance,export_trace=name=="calibrated")
            print(key,results[key]["rows"],flush=True)
    ablations={
        "minimal_time_gate":replace(selected.rules,stable_window_ms=1,min_valid_samples=2),
        "no_visibility_gate":replace(selected.rules,min_visibility=0,min_presence=0),
        "almost_no_unknown_band":replace(selected.rules,
            squat_depth_fail_min_deg=selected.rules.squat_depth_pass_max_deg+1e-6,
            squat_knee_fail_min_ratio=selected.rules.squat_knee_pass_max_ratio+1e-6)}
    for name,rules in ablations.items():
        cfg=replace(selected,config_version="c-0.4.0-ablation-"+name,rules=rules)
        results[name+"_test"]=assess_reps(test,cfg,out/(name+"_test"),provenance=test_sources,export_trace=False)
        print(name,flush=True)
    report={"plan_sha256":sha256(plan_file),"selected_config_hash":selected.digest(),"conditions":results,
        "known_data_reuse":"V0.4 reruns the previously examined V0.3 participants; this is not a new independent test",
        "splits":{"calibration":calibration,"test":heldout},"unit":"per original repetition and target check",
        "ablations":"diagnostic only; minimal gate still requires two samples and 1 ms; unknown band epsilon 1e-6",
        "proxies_without_matching_truth":["squat_torso_control","squat_symmetry"],
        "limitations":["Only five participants; three held out, not population validation",
            "Only exact front/profile views; pose estimator and visibility failures retained as unknown",
            "Original rep bounds and geometry-derived phases, not actual B outputs",
            "Two camera files per participant remain in the same split",
            "Alert rates use only annotated selected rep duration, not full workout duration",
            "No automatic promotion to safe/production configuration"]}
    write_json(out/"study_report.json",report)
    lines=["# C 多人姿态研究", "", "两人校准、三人保留测试；使用作者动作边界和固定阶段适配器。结果用于检查代理规则，不能当作整机准确率。", "",
        "| 条件 | 检查 | 样本 | TP | FP | 已判FN | 覆盖率 | 错误召回（含拒判） |", "|---|---|---:|---:|---:|---:|---:|---:|"]
    for condition,result in results.items():
        for check,m in result["by_check"].items():
            def fmt(k): return "—" if m[k] is None else f"{m[k]:.3f}"
            lines.append(f"| {condition} | {check} | {m['labeled_count']} | {m['tp']} | {m['fp']} | {m['fn_on_decided']} | {fmt('coverage')} | {fmt('operational_error_recall')} |")
    lines += ["", "阈值选择先最小化校准集误报，再最大化总体错误召回、覆盖率和拒判带宽度。选择结果在加载保留测试姿态前写入 calibration_lock.json。",
        "", "每人、视角和检查项细分在各条件 evaluation/metrics.json；全部拒判和错例在 diagnostics.jsonl。",
        "每分钟误报分母为已标注且入选的动作时长；不包含未标注时间，也不等于真实播音误报率。",
        "深蹲躯干控制和对称性随同运行，但缺少匹配真值，没有填入分类性能指标。默认安全配置保持拒判。",
        "", "来源：[REHAB26](https://zenodo.org/records/23018128)。原始数据不随交付包分发。"]
    (out/"report.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    return report
