"""Human-readable Markdown plus a static, auditable skeleton SVG (no frontend)."""
from __future__ import annotations

from html import escape
import json

from .geometry import normalized_points, region_polygon


def _fmt(value, digits=3):
    if value is None:
        return "—"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value).replace("|", "\\|").replace("\n", " ")


def _table(lines, columns, rows):
    if not rows:
        lines.extend(["暂无可列出的记录。", ""])
        return
    lines.extend(["| " + " | ".join(columns) + " |", "|" + "---|" * len(columns)])
    for row in rows:
        lines.append("| " + " | ".join(_fmt(x) for x in row) + " |")
    lines.append("")


def _address(item, role):
    ms = item.get(role + "_t_ms")
    return f"{item[role + '_frame_id']} / {ms/1000:.3f}s" if ms is not None else None


def _stage_label(report, role):
    prov = report["provenance"]
    stages = prov.get(role + "_stages", {})
    source = stages.get("source", prov.get("phase_source", {}).get(role))
    if source != "automatic":
        return "手工标注" if source == "manual" else "缺少阶段"
    selected = stages.get("selected", {})
    number = selected.get("index")
    return f"自动分段，第 {number} 次" if number else "自动分段未检出完整周期"


def report_markdown(report: dict) -> str:
    prov, series = report["provenance"], report.get("series")
    lines = [f"# {report['name_zh']} · 参考动作比较报告", "",
        "本报告比较同机位投影骨架。自动阶段需复核，百分制参数仍待老师确认。", "",
        f"- 用户采用{_stage_label(report, 'user')}。参考采用{_stage_label(report, 'reference')}。",
        f"- 测量侧为 `{prov.get('anatomical_side') or 'both'}`，动作 `{report['action_id']}`，版本 `{report['variant_id']}`。"]
    for role, name in (("user", "用户"), ("reference", "参考")):
        codes = prov.get(role + "_stages", {}).get("reason_codes", [])
        if codes:
            lines.append(f"- {name}全片出现过 " + "、".join(codes) + "。请复核自动边界。")
    if series:
        lines += ["", "## 连续动作逐次结果", "",
            f"共检出 {series['detected_cycles']} 个用户候选周期。下方详细报告对应首个周期，整段不计算平均分。"
            "其余周期的完整结果在 JSON 的 `series.additional_reports` 中。", ""]
        rows = []
        for item in [report, *series["additional_reports"]]:
            selected = item["provenance"].get("user_stages", {}).get("selected")
            if selected:
                cue = next((f["text"] for f in item["feedback"]), "无")
                rows.append([selected["index"], f"{selected['start_frame']}–{selected['end_frame']}",
                             f"{selected['start_t_ms']/1000:.3f}–{selected['end_t_ms']/1000:.3f}",
                             item["status"], item["provisional_score"], cue])
        _table(lines, ["次数", "用户原始帧", "起止秒数", "状态", "工程试算", "优先回看"], rows)
    lines += ["", "## 本次比较", "",
        f"- 处理状态 `{report['status']}`，评分状态 `{report['score_status']}`。",
        f"- 对外显示分 **{_fmt(report.get('score'))}**，完整证据的工程试算分 {_fmt(report.get('provisional_score'))}。",
        f"- 局部诊断分 {_fmt(report.get('diagnostic_score'))}。缺少核心证据时总分留空。", ""]
    if report.get("band"):
        raw = report["provisional_score"]
        lines += [f"本次属于{report['band']['label_zh']}，按权重合计扣 {100-raw:.3f} 分。"
                  "99、98、97 分分别代表累计扣 1、2、3 分。不同阶段可能有相同扣分，请按下表回看。"
                  "所有指标在容差内可得 100 分。", ""]
    if report.get("reason_codes"):
        lines += ["本次未计分原因 " + "、".join(report["reason_codes"]) + "。", ""]
    lines += ["## 给使用者的提示", ""] + ["- " + f["text"] for f in report["feedback"]]
    lines += ["", "## 阶段与原始帧范围", ""]
    phases = {p["id"]: p["name_zh"] for p in report["phases"]}
    _table(lines, ["阶段", "用户帧", "参考帧", "用户 / 参考时长（毫秒）", "阶段诊断分"],
           [[p["name_zh"], f"{p['user_start_frame']}–{p['user_end_frame']}",
             f"{p['reference_start_frame']}–{p['reference_end_frame']}",
             f"{_fmt(p['user_duration_ms'])} / {_fmt(p['reference_duration_ms'])}",
             p["diagnostic_score"]] for p in report["phases"]])
    lines += ["## 分项与扣分贡献", ""]
    _table(lines, ["可观测指标", "区域", "分项分", "相对权重", "对总分的扣分贡献", "状态"],
           [[m["label_zh"], m["region"], m["score"], m["weight"],
             m["weighted_deduction_from_100"], m["status"]] for m in report["metrics"]])
    lines += ["```text", report["scoring"]["metric_score_formula"], "```", "",
        "同阶段 DTW 配帧后，先在阶段内平均，再按每项适用阶段平均，最后用指标权重归一化。"
        "时序指标在配帧前计算，时序定位帧用于回看整段。", "",
        "## 阶段差异与原视频定位", "", "差值按用户减参考计算，按对总分的扣分贡献排序。", ""]
    _table(lines, ["阶段", "部位 / 指标", "差异均值", "最大绝对差异", "用户帧 / 秒", "参考帧 / 秒", "本阶段此项扣分", "提示"],
           [[d["phase_name_zh"], d["region"] + " / " + d["label_zh"], _fmt(d["mean_signed_delta"]) + " " + d["unit"],
             d["max_absolute_delta"], _address(d["evidence"], "user"), _address(d["evidence"], "reference"),
             d.get("weighted_deduction_from_100"), d["suggestion"]] for d in report["differences"]])
    findings = [x for x in report["extension_findings"] if x.get("reason") != "EXTERNAL_EVIDENCE_REQUIRED"]
    if findings:
        lines += ["## 专项观察（不重复扣分）", "", "时差、速度等数据需结合整段回看。", ""]
        _table(lines, ["阶段", "专项", "用户值", "参考值", "差值", "单位", "用户帧 / 秒", "参考帧 / 秒", "解读或缺测原因"],
               [[phases.get(x["phase_id"]), x["label_zh"], x["user_value"], x["reference_value"],
                 x["signed_delta"], x["unit"], _address(x, "user"), _address(x, "reference"),
                 ((x.get("reason") or "") + " " + x["suggestion"]).strip()] for x in findings])
    lines += ["## 区域形状解释（不计入默认总分）", ""]
    _table(lines, ["阶段", "骨架代理区域", "均值 IoU", "有效配帧 / 全部配帧"],
           [[phases.get(r["phase_id"]), r["region"], r["mean_iou"], f"{r['valid_pairs']} / {r['total_pairs']}"]
            for r in report["region_comparisons"]])
    lines += ["## 尚未实现或本视频无法确认的检查", ""]
    for item in report.get("unimplemented_checks", []):
        lines.append(f"- **{item['id']}** {item['description']}。需要 {item['required_evidence']}。入口 `{item['implementation_file']}`。")
    lines += ["", "## 适用范围", ""] + ["- " + x for x in report["limitations"]]
    for title, obj in (("证据完整性", report["coverage"]), ("复算来源", prov)):
        lines += ["", "## " + title, "", "```json", json.dumps(obj, ensure_ascii=False, indent=2), "```", ""]
    return "\n".join(lines)


def evidence_svg(report: dict, user_trace: dict, reference_trace: dict) -> str:
    evidence = next((d["evidence"] for d in report.get("differences", []) if d.get("evidence")), None)
    if evidence is None:
        path = next((p["alignment"] for p in report.get("phases", []) if p.get("alignment")), [])
        evidence = path[len(path)//2] if path else {}
    def frame(trace, key):
        selected = next((f for f in trace["frames"] if f["frame_id"] == evidence.get(key)), None)
        return selected
    uf, rf = frame(user_trace, "user_frame_id"), frame(reference_trace, "reference_frame_id")
    un = normalized_points(uf, user_trace["width"], user_trace["height"]) if uf else None
    rn = normalized_points(rf, reference_trace["width"], reference_trace["height"]) if rf else None
    allpoints = [p for values in (un, rn) if values for p in values[0] if p is not None]
    if allpoints:
        xmin, xmax = min(p[0] for p in allpoints), max(p[0] for p in allpoints)
        ymin, ymax = min(p[1] for p in allpoints), max(p[1] for p in allpoints)
        scale = min(300/max(xmax-xmin, .3), 335/max(ymax-ymin, .3))
    else:
        xmin, xmax, ymin, ymax, scale = -1, 1, -1, 1, 100
    cx, cy = (xmin+xmax)/2, (ymin+ymax)/2
    def xy(p, panel):
        return 210+panel*400+(p[0]-cx)*scale, 290+(p[1]-cy)*scale
    out = ['<svg xmlns="http://www.w3.org/2000/svg" width="1220" height="550" viewBox="0 0 1220 550">',
        '<rect width="1220" height="550" fill="#f5f7fb"/>',
        '<style>text{font-family:Arial,"Noto Sans CJK SC",sans-serif}.small{font-size:11px}.title{font-size:20px;font-weight:700}</style>',
        f'<text x="30" y="34" class="title">{escape(report["name_zh"])} · phase evidence / 骨架代理区域</text>',
        f'<text x="30" y="59" font-size="13">status: {escape(report["status"])} | reference similarity, provisional parameters | no anatomical silhouette</text>']
    for i, label in enumerate(("REFERENCE / 参考", "USER / 用户", "OVERLAY / 叠加")):
        out += [f'<rect x="{20+i*400}" y="82" width="380" height="414" rx="12" fill="white" stroke="#dbe2ea"/>',
                f'<text x="{40+i*400}" y="111" font-size="15" font-weight="700">{label}</text>']
    edges = [(11,12),(11,13),(13,15),(12,14),(14,16),(11,23),(12,24),(23,24),
             (23,25),(25,27),(24,26),(26,28),(27,29),(29,31),(28,30),(30,32),(7,11),(8,12)]
    def draw(values, panel, color, labels=True, dashed=False):
        if not values:
            out.append(f'<text x="{60+panel*400}" y="270" font-size="14">No visible normalized skeleton</text>')
            return
        points = values[0]
        for region in ("torso", "left_upper_arm", "right_upper_arm", "left_forearm", "right_forearm", "left_foot", "right_foot", "left_thigh", "right_thigh", "left_shin", "right_shin"):
            poly = region_polygon(points, region)
            if poly:
                coords = " ".join(f"{x:.2f},{y:.2f}" for x,y in (xy(p,panel) for p in poly))
                out.append(f'<polygon points="{coords}" fill="{color}" fill-opacity="0.08" stroke="{color}" stroke-opacity="0.25"/>')
        for a,b in edges:
            if points[a] is not None and points[b] is not None:
                x1,y1=xy(points[a],panel); x2,y2=xy(points[b],panel)
                dash=' stroke-dasharray="6 4"' if dashed else ''
                out.append(f'<line x1="{x1:.2f}" y1="{y1:.2f}" x2="{x2:.2f}" y2="{y2:.2f}" stroke="{color}" stroke-width="3"{dash}/>')
        for i,p in enumerate(points):
            if p is None or i < 7 or i in (9,10):
                continue
            x,y=xy(p,panel)
            out.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="3.1" fill="{color}"/>')
            if labels and i in (11,12,13,14,15,16,23,24,25,26,27,28):
                out.append(f'<text x="{x+4:.2f}" y="{y-4:.2f}" class="small" fill="{color}">{i}</text>')
    draw(rn,0,"#d56b36"); draw(un,1,"#087f8c")
    if rn and un:
        draw(rn,2,"#d56b36",False,True); draw(un,2,"#087f8c",False)
    else:
        out.append('<text x="855" y="270" font-size="15">缺少可配对的骨架，未生成叠加图</text>')
    for i,(f,tr) in enumerate(((rf,reference_trace),(uf,user_trace))):
        label = f"frame {f['frame_id']} / {f['t_ms']/1000:.3f}s" if f else "no frame"
        label += " | " + str(tr.get("source",{}).get("kind","unknown"))
        out.append(f'<text x="{40+i*400}" y="481" class="small">{escape(label)}</text>')
    out += ['<text x="840" y="481" class="small">orange dashed: reference | teal: user</text>',
            '<text x="30" y="525" font-size="12">Global hip translation + torso scale; no per-limb fitting. Frame IDs and times refer to original decoded video.</text>', '</svg>']
    return "\n".join(out)
