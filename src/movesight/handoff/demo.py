"""Deterministic analytic skeleton fixtures; never represented as human videos."""
from __future__ import annotations

from copy import deepcopy
import math
from pathlib import Path

from .catalog import load_action
from .io import write_json

REPRESENTATIVES = ["standard_push_up", "bodyweight_squat", "dumbbell_lateral_raise", "jumping_jack", "forearm_plank"]


def _base():
    p = [{"x": .5, "y": .20, "z": 0.0, "visibility": .99, "presence": .99} for _ in range(33)]
    def setp(i,x,y): p[i].update(x=x,y=y)
    for i in range(11): setp(i,.5+(i%3-1)*.012,.19+(i//3)*.008)
    for i,x,y in [(11,.4,.35),(12,.6,.35),(13,.38,.49),(14,.62,.49),
        (15,.37,.62),(16,.63,.62),(23,.44,.60),(24,.56,.60),
        (25,.45,.74),(26,.55,.74),(27,.46,.89),(28,.54,.89),
        (29,.44,.90),(30,.52,.90),(31,.48,.90),(32,.56,.90)]: setp(i,x,y)
    for ids,w in [((17,19,21),15),((18,20,22),16)]:
        for k,i in enumerate(ids): setp(i,p[w]["x"]+(k-1)*.008,p[w]["y"]+.018)
    return p


def _set(p,i,x,y):
    p[i].update(x=x,y=y)


def _arm(p,left,theta):
    s,e,w = (11,13,15) if left else (12,14,16)
    sign=-1 if left else 1
    sx,sy=p[s]["x"],p[s]["y"]
    ex,ey=sx+sign*.14*math.sin(theta),sy+.14*math.cos(theta)
    wx,wy=ex+sign*.13*math.sin(theta+.12),ey+.13*math.cos(theta+.12)
    _set(p,e,ex,ey); _set(p,w,wx,wy)
    for k,i in enumerate((17,19,21) if left else (18,20,22)):
        _set(p,i,wx+sign*.015*math.sin(theta)+(k-1)*.004,wy+.015*math.cos(theta))


def _side_other(p):
    for a,b in ((11,12),(13,14),(15,16),(23,24),(25,26),(27,28),(29,30),(31,32)):
        _set(p,b,p[a]["x"]+.012,p[a]["y"]-.006)
    for ids,w in [((17,19,21),15),((18,20,22),16)]:
        for k,i in enumerate(ids): _set(p,i,p[w]["x"]+.008*(k-1),p[w]["y"]+.009)
    sx,sy=p[11]["x"],p[11]["y"]
    for i in range(11): _set(p,i,sx-.065+(i%3)*.005,sy-.025+(i//3)*.005)


def _pose(action_id, phase, progress, bad=False, frame_index=0):
    p=_base()
    if action_id in ("standard_push_up","bodyweight_squat","dumbbell_lateral_raise"):
        if phase in ("lower","descend","raise"):
            q=progress
        elif phase in ("bottom","top"):
            q=1.0
        elif phase in ("push","ascend") or (phase=="lower" and action_id=="dumbbell_lateral_raise"):
            q=1-progress
        else:
            q=0.0
        # Lateral raise has 'lower' as return rather than lowering a push-up.
        if action_id=="dumbbell_lateral_raise" and phase=="lower": q=1-progress
        if action_id=="dumbbell_lateral_raise":
            _arm(p,True,q*math.pi/2)
            _arm(p,False,q*math.pi/2*(.65 if bad else 1.0))
        elif action_id=="bodyweight_squat":
            q*=.55 if bad else 1
            _set(p,27,.55,.88)
            _set(p,25,.55+.10*q,.65+.05*q)
            _set(p,23,.55-.13*q,.43+.26*q)
            _set(p,11,.55-.07*q,.20+.27*q)
            _set(p,13,p[11]["x"]-.09,.38+.18*q)
            _set(p,15,p[11]["x"]-.17,.48+.10*q)
            _set(p,29,.51,.89); _set(p,31,.63,.89)
            _side_other(p)
        else:
            sx,sy=.28,.45+.18*q
            _set(p,11,sx,sy)
            _set(p,15,.25,.74)
            _set(p,13,.265+.12*q,.595+.05*q)
            _set(p,27,.85,.55)
            _set(p,23,sx+.50*(.85-sx),sy+.50*(.55-sy)+(.075*q if bad else 0))
            _set(p,25,.72,.55+.01*q)
            _set(p,29,.87,.55); _set(p,31,.84,.60)
            _side_other(p)
    elif action_id=="jumping_jack":
        if phase=="open_cycle":
            def bump(peak):
                return progress/peak if progress<=peak else 1-.08*(progress-peak)/(1-peak)
            qa=bump(.60); qf=bump(.87 if bad else .60)
        elif phase=="return":
            qa=qf=.92*(1-progress)
        else:
            qa=qf=0
        _arm(p,True,qa*math.pi*.92); _arm(p,False,qa*math.pi*.92)
        for i,x,y in [(27,.46-.17*qf,.89),(28,.54+.17*qf,.89),
                      (25,.45-.08*qf,.74),(26,.55+.08*qf,.74),
                      (29,.44-.17*qf,.90),(30,.52+.17*qf,.90),
                      (31,.48-.17*qf,.90),(32,.56+.17*qf,.90)]: _set(p,i,x,y)
    elif action_id=="forearm_plank":
        _set(p,11,.25,.46); _set(p,13,.25,.62); _set(p,15,.13,.62)
        sag=(.075+.02*math.sin(frame_index*.55)) if bad and phase=="hold" else 0
        _set(p,23,.54,.5035+sag); _set(p,25,.71,.53); _set(p,27,.85,.55)
        _set(p,29,.87,.55); _set(p,31,.84,.60)
        _side_other(p)
    else:
        raise ValueError("Synthetic biomechanical fixture only implemented for the five representative IDs")
    return p


def make_trace(action_id, *, deviation=False):
    action=load_action(action_id)
    if action_id=="jumping_jack": lengths=[8,40,20,8]
    elif action_id=="forearm_plank": lengths=[8,50,8]
    else: lengths=[8,16,8,16,8]
    trace={"schema_version":"1.0","action_id":action_id,"variant_id":action["variant_id"],
        "view":action["camera"]["primary"],
        "facing":"left" if action["camera"]["primary"]=="side" else "front",
        "visible_side":action["camera"].get("required_visible_side","both"),
        "width":1000,"height":1000,
        "source":{"kind":"synthetic","path":"analytic_pose_fixture",
                  "description":"Deterministic analytic skeleton, not extracted from a human video; verifies arithmetic and flow only.",
                  "generator":"movesight.handoff.demo.make_trace","deviation":deviation},
        "reference_approval":"synthetic_test_only_not_teacher_approved","frames":[],"phases":[]}
    fid=0
    for phase,count in zip(action["phases"],lengths):
        start=fid
        for i in range(count):
            trace["frames"].append({"frame_id":fid,"t_ms":fid*40,
                "landmarks":_pose(action_id,phase["id"],i/(count-1),deviation,fid)})
            fid+=1
        trace["phases"].append({"id":phase["id"],"start_frame":start,"end_frame":fid-1})
    return trace


def run_demo(out):
    from .pipeline import compare
    from .cli import _save_report

    root=Path(out)
    root.mkdir(parents=True,exist_ok=False)
    checks=[]
    for aid in REPRESENTATIVES:
        directory=root/aid; directory.mkdir()
        action=load_action(aid)
        ref=make_trace(aid)
        bad=make_trace(aid,deviation=True)
        missing=deepcopy(bad)
        hold=next((p for p in missing["phases"] if p["id"]=="hold"),missing["phases"][len(missing["phases"])//2])
        target=next(f for f in missing["frames"] if f["frame_id"]==(hold["start_frame"]+hold["end_frame"])//2)
        target["landmarks"][11]=None
        write_json(directory/"reference.trace.json",ref)
        write_json(directory/"user_deviation.trace.json",bad)
        write_json(directory/"user_missing.trace.json",missing)
        exact=compare(action,ref,ref,allow_provisional=True)
        changed=compare(action,bad,ref,allow_provisional=True)
        incomplete=compare(action,missing,ref,allow_provisional=True)
        _save_report(directory/"report_same.json",exact,ref,ref)
        _save_report(directory/"report_deviation.json",changed,bad,ref)
        _save_report(directory/"report_missing.json",incomplete,missing,ref)
        passed=(exact.get("provisional_score")==100 and changed.get("provisional_score") is not None
                and changed["provisional_score"]<100 and incomplete.get("score") is None
                and incomplete.get("provisional_score") is None)
        checks.append({"action_id":aid,"same_raw_score":exact.get("provisional_score"),
            "deviation_raw_score":changed.get("provisional_score"),"deviation_status":changed["status"],
            "missing_status":incomplete["status"],"missing_raw_score":incomplete.get("provisional_score"),"passed":passed})
    result={"fixture_type":"analytic_synthetic_pose_only","real_video_accuracy":None,
        "purpose":"Verify shared flow, evidence and score monotonicity across five families",
        "checks":checks,"all_passed":all(c["passed"] for c in checks)}
    write_json(root/"demo_summary.json",result)
    (root/"README.md").write_text("# 五类动作的可复算样例\n\n"
        "本目录全是解析生成的合成骨架，没有真人动作准确率含义。\n\n"
        "每个动作包含相同参考、指定偏差、单个关键点缺失三种比较，输出 JSON、Markdown 和静态 SVG。"
        "same 应为工程试算100；deviation 应降低；missing 必须不给完整分。\n\n"
        "侧平举：右侧抬臂较低；开合跳：脚最大开度晚于手最高点；深蹲：下降幅度较小；"
        "俯卧撑：髋部偏离肩踝连线；平板：保持段髋位置偏离并波动。\n\n"
        "可自行修改 trace 中的点位/visibility，重新使用 compare 命令复算。不要用这些数据评估真人识别准确率。\n",encoding="utf-8")
    if not result["all_passed"]:
        raise RuntimeError("Representative demo failed; inspect demo_summary.json")
    return result
