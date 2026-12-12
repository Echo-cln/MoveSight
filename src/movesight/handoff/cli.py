"""Command line for the 42-action handoff; no frontend or GPU required."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from .catalog import describe_action, list_actions, load_action, validate_catalog
from .io import load_json, phases_from_file, write_json
from .workflow import compare_inputs, detect_trace, manual_trace


def _camera_arguments(parser):
    parser.add_argument("--view", choices=["front", "side", "oblique", "rear_oblique"], required=True)
    parser.add_argument("--facing", choices=["left", "right", "front", "rear"], required=True,
                        help="Image orientation. Must match the reference; not anatomical left/right side.")
    parser.add_argument("--visible-side", choices=["left", "right", "both"], required=True,
                        help="Anatomical side nearest camera, independent of facing.")
    parser.add_argument("--working-side", choices=["left", "right"],
                        help="Working arm for single-arm rows or supporting foot for single-leg calf raises.")


def _phase_options(parser, *, compare=False):
    parser.add_argument("--auto-phases", action="store_true",
                        help="Detect complete cycles for inputs without reviewed annotations.")
    parser.add_argument("--cycle", type=int, default=1, help="Select a detected user cycle, starting at 1.")
    if compare:
        parser.add_argument("--reference-cycle", type=int, default=1)
        parser.add_argument("--all-cycles", action="store_true",
                            help="Compare every detected user cycle with the selected reference cycle.")


def _compare(args, action, user, reference):
    return compare_inputs(action, user, reference, auto_phases=args.auto_phases,
                          cycle=args.cycle, reference_cycle=args.reference_cycle,
                          all_cycles=args.all_cycles, allow_provisional=args.allow_provisional)


def _selected_trace(args, action, trace):
    from .trace import validate_trace
    if args.working_side:
        trace["working_side"] = args.working_side
    if args.auto_phases:
        if trace["phases"]:
            raise ValueError("Choose either reviewed annotations or --auto-phases")
        return detect_trace(action, trace, cycle=args.cycle)
    if args.cycle != 1:
        raise ValueError("Use --auto-phases to select a cycle")
    return validate_trace(trace)


def _video_arguments(parser):
    _camera_arguments(parser)
    parser.add_argument("--model", type=Path)
    parser.add_argument("--max-frames", type=int, default=18000)
    parser.add_argument("--stride", type=int, default=1)
    parser.add_argument("--rotation-degrees", type=int, choices=[0, 90, 180, 270], default=0)


def _save_report(out, report, user=None, reference=None):
    from .report import report_markdown, evidence_svg

    output = Path(out)
    if output.suffix.lower() != ".json":
        raise ValueError("Report --out must end with .json; .md and .svg sidecars are generated separately")
    # All requested outputs must be fresh before any write occurs.
    sidecars = [output, output.with_suffix(".md")]
    if user is not None and reference is not None:
        sidecars.append(output.with_suffix(".svg"))
    for p in sidecars:
        if p.exists():
            raise FileExistsError(f"Output already exists; choose a new name: {p}")
    write_json(output, report)
    output.with_suffix(".md").write_text(report_markdown(report), encoding="utf-8")
    if user is not None and reference is not None:
        output.with_suffix(".svg").write_text(evidence_svg(report, user, reference), encoding="utf-8")


def create_template(action, out):
    directory = Path(out)
    directory.mkdir(parents=True, exist_ok=False)
    phases = [{"id": p["id"], "name_zh": p["name_zh"], "start_frame": None, "end_frame": None,
               "annotation_instruction": p["description"]} for p in action["phases"]]
    write_json(directory / "user.phases.json", {"action_id": action["action_id"], "phases": phases})
    write_json(directory / "reference.phases.json", {"action_id": action["action_id"], "phases": phases})
    write_json(directory / "reference.manifest.json", {
        "action_id": action["action_id"], "variant_id": action["variant_id"],
        "video": "FILL_REFERENCE_VIDEO_PATH", "view": action["camera"]["primary"],
        "facing": "FILL_IMAGE_ORIENTATION", "visible_side": action["camera"].get("required_visible_side", "both"),
        "approval_status": "pending_teacher_confirmation", "approved_by": None,
        "equipment_and_setup": "FILL_THIS_VARIANT_SETUP", "reference_sha256": None,
        "calibration_status": "pending_teacher_confirmation",
    })
    (directory / "README.md").write_text(
        f"# {action['name_zh']} 输入模板\n\n"
        "先从用户与参考视频各选择一次完整动作；保持类选一个稳定时段。\n\n"
        "用 extract 导出原始帧号，再分别填写两份 phases JSON 的整数 start_frame/end_frame；"
        "各阶段连续、有序、不重叠，不按固定百分比猜测阶段。参考/用户阶段时长可以不同。\n\n"
        f"说明见 docs/comparison/actions/ 下的同名文档。配置见 configs/handoff/actions/{action['action_id']}.json。\n\n"
        "这些空模板不能直接评分；缺少阶段会保留缺证据状态。参考审批信息是待人工补充的元数据。\n", encoding="utf-8")
    return directory


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    catalog = sub.add_parser("catalog", help="List all 42 exact Excel actions or inspect one")
    catalog.add_argument("--action")
    sub.add_parser("validate", help="Check all action IDs, docs, configs and extension entries")
    template = sub.add_parser("template", help="Create blank phase/reference metadata templates")
    template.add_argument("--action", required=True)
    template.add_argument("--out", type=Path, required=True)
    compare_parser = sub.add_parser("compare", help="Compare two annotated Pose33 trace JSON files")
    compare_parser.add_argument("--action", required=True)
    compare_parser.add_argument("--user", type=Path, required=True)
    compare_parser.add_argument("--reference", type=Path, required=True)
    compare_parser.add_argument("--out", type=Path, required=True)
    compare_parser.add_argument("--allow-provisional", action="store_true")
    _phase_options(compare_parser, compare=True)
    stages = sub.add_parser("stages", help="Detect cycles from a Pose33 trace and export reviewable boundaries")
    stages.add_argument("--action", required=True)
    stages.add_argument("--trace", type=Path, required=True)
    stages.add_argument("--out", type=Path, required=True)
    stages.add_argument("--cycle", type=int, default=1)
    demo = sub.add_parser("demo", help="Run positive/negative synthetic examples for five action families")
    demo.add_argument("--out", type=Path, required=True)
    extract = sub.add_parser("extract", help="Decode a real local video and infer Pose33 with the bundled model")
    extract.add_argument("--action", required=True)
    extract.add_argument("--video", type=Path, required=True)
    extract.add_argument("--annotations", type=Path)
    extract.add_argument("--out", type=Path, required=True)
    _video_arguments(extract)
    _phase_options(extract)
    annotate = sub.add_parser("annotate", help="Attach manually reviewed phase boundaries to an extracted trace")
    annotate.add_argument("--trace", type=Path, required=True)
    annotate.add_argument("--annotations", type=Path, required=True)
    annotate.add_argument("--out", type=Path, required=True)
    imp = sub.add_parser("import-jsonl", help="Adapt existing MoveSight schema2 PoseFrame JSONL")
    imp.add_argument("--action", required=True)
    imp.add_argument("--input", type=Path, required=True)
    imp.add_argument("--annotations", type=Path)
    _phase_options(imp)
    imp.add_argument("--out", type=Path, required=True)
    _camera_arguments(imp)
    analyze = sub.add_parser("analyze", help="Both videos -> Pose33 -> annotated phases -> similarity/report")
    analyze.add_argument("--action", required=True)
    analyze.add_argument("--user-video", type=Path, required=True)
    analyze.add_argument("--reference-video", type=Path, required=True)
    analyze.add_argument("--user-phases", type=Path)
    analyze.add_argument("--reference-phases", type=Path)
    _phase_options(analyze, compare=True)
    analyze.add_argument("--out", type=Path, required=True, help="A new result directory")
    analyze.add_argument("--allow-provisional", action="store_true")
    _video_arguments(analyze)
    replay = sub.add_parser("replay", help="Export original frame pairs from a report and its two local videos")
    replay.add_argument("--report", type=Path, required=True)
    replay.add_argument("--user-video", type=Path, required=True)
    replay.add_argument("--reference-video", type=Path, required=True)
    replay.add_argument("--out", type=Path, required=True)
    replay.add_argument("--top", type=int, default=1, choices=range(1, 6))
    server = sub.add_parser("serve", help="Start loopback-only JSON/video backend on port 8878")
    server.add_argument("--port", type=int, default=8878)
    server.add_argument("--data-dir", type=Path, default=Path("local-data/handoff"))
    server.add_argument("--token", help="Optional explicit bearer token; otherwise generate and print one")
    server.add_argument("--max-upload-mb", type=int, default=1024)
    args = parser.parse_args(argv)
    try:
        command = args.command
        if command == "catalog":
            value = describe_action(load_action(args.action)) if args.action else [
                describe_action(a, summary=True) for a in list_actions()]
            print(json.dumps(value, ensure_ascii=False, indent=2))
        elif command == "validate":
            errors = validate_catalog()
            catalog = list_actions()
            count = sum(describe_action(a, summary=True)["capabilities"]["special_check_count"]
                        for a in catalog) if not errors else None
            print(json.dumps({"action_count": len(catalog), "special_checks": count,
                              "errors": errors}, ensure_ascii=False, indent=2))
            return int(bool(errors))
        elif command == "template":
            print(create_template(load_action(args.action), args.out).resolve())
        elif command == "stages":
            trace = detect_trace(load_action(args.action), load_json(args.trace), cycle=args.cycle)
            write_json(args.out, trace)
            print(json.dumps(trace["stage_detection"], ensure_ascii=False))
        elif command == "compare":
            action, user, reference = load_action(args.action), load_json(args.user), load_json(args.reference)
            report, user, reference = _compare(args, action, user, reference)
            _save_report(args.out, report, user, reference)
            print(json.dumps({"status": report["status"], "score": report.get("score"),
                              "user_cycles": user.get("stage_detection", {}).get("cycle_count"),
                              "selected_cycle": user.get("selected_cycle"),
                              "provisional_score": report.get("provisional_score"), "report": str(args.out.resolve())}, ensure_ascii=False))
        elif command == "demo":
            from .demo import run_demo

            print(json.dumps(run_demo(args.out), ensure_ascii=False, indent=2))
        elif command in ("extract", "analyze"):
            from .video import extract_video

            action = load_action(args.action)
            kw = dict(view=args.view, facing=args.facing, visible_side=args.visible_side, model=args.model,
                      max_frames=args.max_frames, stride=args.stride, rotation_degrees=args.rotation_degrees)
            if command == "extract":
                if args.out.exists() or args.out.with_suffix(".vision.json").exists():
                    raise FileExistsError("Choose a fresh output trace filename")
                trace, stats = extract_video(args.video, action,
                    phases=phases_from_file(args.annotations) if args.annotations else [], **kw)
                trace = _selected_trace(args, action, trace)
                write_json(args.out, trace)
                write_json(args.out.with_suffix(".vision.json"), stats)
                print(json.dumps(stats, ensure_ascii=False))
            else:
                if args.out.exists():
                    raise FileExistsError("Choose a new output directory")
                if not args.auto_phases and not (args.user_phases and args.reference_phases):
                    raise ValueError("Supply both phase files or enable --auto-phases")
                up = phases_from_file(args.user_phases) if args.user_phases else []
                rp = phases_from_file(args.reference_phases) if args.reference_phases else []
                user, us = extract_video(args.user_video, action, phases=up, **kw)
                ref, rs = extract_video(args.reference_video, action, phases=rp, **kw)
                if args.working_side:
                    user["working_side"] = ref["working_side"] = args.working_side
                report, user, ref = _compare(args, action, user, ref)
                args.out.mkdir(parents=True, exist_ok=False)
                write_json(args.out / "user.trace.json", user)
                write_json(args.out / "reference.trace.json", ref)
                write_json(args.out / "vision.stats.json", {"user": us, "reference": rs})
                _save_report(args.out / "report.json", report, user, ref)
                print(json.dumps({"status": report["status"], "score": report.get("score"),
                                  "user_cycles": user.get("stage_detection", {}).get("cycle_count"),
                                  "selected_cycle": user.get("selected_cycle"), "out": str(args.out.resolve())}, ensure_ascii=False))
        elif command == "replay":
            from .replay import export_pairs
            print(json.dumps(export_pairs(load_json(args.report), args.user_video, args.reference_video,
                                          args.out, args.top), ensure_ascii=False))
        elif command == "annotate":
            trace = load_json(args.trace)
            if not isinstance(trace, dict):
                raise ValueError("Trace must be a JSON object")
            trace = manual_trace(trace, phases_from_file(args.annotations))
            write_json(args.out, trace)
            print(args.out.resolve())
        elif command == "import-jsonl":
            from .video import import_legacy_jsonl
            action = load_action(args.action)
            trace = import_legacy_jsonl(args.input, action, view=args.view, facing=args.facing,
                visible_side=args.visible_side, phases=phases_from_file(args.annotations) if args.annotations else [])
            trace = _selected_trace(args, action, trace)
            write_json(args.out, trace)
            print(args.out.resolve())
        elif command == "serve":
            from .api import serve

            serve(args.data_dir, port=args.port, token=args.token, max_upload_mb=args.max_upload_mb)
        return 0
    except (ValueError, OSError, RuntimeError, ImportError, KeyError, TypeError) as exc:
        print(f"MoveSight handoff: {exc}", file=sys.stderr)
        return 1
