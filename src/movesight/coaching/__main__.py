"""C commands; only explicit probe-feedback executes actual Windows audio/UI."""
import argparse
import sys
from pathlib import Path
from .config import load_config
from .demo import SCENARIOS, experimental_config, replay_stream, run_demo
from .evaluation import evaluate_csv
from .io import dumps


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="MoveSight C 岗：合成联调、协议重放与质量评测")
    sub = parser.add_subparsers(dest="command", required=True)
    demo = sub.add_parser("demo", help="运行合成输入；默认实验示例配置，不代表真人效果")
    demo.add_argument("--scenario", choices=["all", *SCENARIOS], default="all")
    demo.add_argument("--config", type=Path)
    demo.add_argument("--out", type=Path, default=Path("outputs/demo"))
    demo.add_argument("--simulate-live", action="store_true", help="模拟live请求及回执；仍不会实际播音")
    check = sub.add_parser("check-config", help="验证配置并显示指纹")
    check.add_argument("--config", type=Path, required=True)
    replay = sub.add_parser("replay", help="离线重放A/B协议数据；不是视频播放器")
    replay.add_argument("--input", type=Path, required=True)
    replay.add_argument("--out", type=Path, default=Path("outputs/replay"))
    evaluate = sub.add_parser("evaluate", help="对齐逐次逐检查项预测和人工标签")
    evaluate.add_argument("--predictions", type=Path, required=True)
    evaluate.add_argument("--labels", type=Path, required=True)
    evaluate.add_argument("--out", type=Path, default=Path("outputs/evaluation"))
    sample=sub.add_parser("sample-real",help="用少量已下载的公开姿态与作者标签试跑；不下载数据")
    sample.add_argument("--pose",type=Path,default=Path("data/public/rehab26/poses/mediapipe/ex6/ex6_Petra_cam1_2d.npy"))
    sample.add_argument("--labels",type=Path,default=Path("data/public/rehab26/Segmentation.csv"))
    sample.add_argument("--metadata",type=Path,default=Path("data/public/rehab26/metadata/ex6_Petra_cam1.json"))
    sample.add_argument("--out",type=Path,default=Path("outputs/public_smoke"))
    sample.add_argument("--limit-per-class",type=int,default=3)
    sample.add_argument("--coordinates",choices=("normalized","pixels"),default="normalized")
    sample.add_argument("--config",type=Path)
    probe=sub.add_parser("probe-feedback",help="Windows 实际显示并播报短提示；仅此命令执行真实语音")
    probe.add_argument("--out",type=Path,default=Path("outputs/feedback_probe"))
    probe.add_argument("--suite",action="store_true",help="另测中断、过期及故障注入")
    probe.add_argument("--hold-ms",type=int,default=400)
    probe.add_argument("--repeats",type=int,default=1)
    timing=sub.add_parser("evaluate-feedback",help="一对一反馈时间匹配和真实回执延迟；不把请求当作已播报")
    timing.add_argument("--requests",type=Path,required=True)
    timing.add_argument("--acks",type=Path,required=True)
    timing.add_argument("--labels",type=Path)
    timing.add_argument("--frames",type=Path)
    timing.add_argument("--quality-events",type=Path,help="来源质量事件，用于单列证据时长和媒体阶段等待")
    timing.add_argument("--tolerance-ms",type=int,default=500)
    timing.add_argument("--exposure-ms",type=int)
    timing.add_argument("--out",type=Path,required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "check-config":
            cfg = load_config(args.config)
            print(dumps({"valid": True, "config_hash": cfg.digest(),
                         "experimental_rules_enabled": cfg.rules.experimental_rules_enabled}, pretty=True))
        elif args.command == "demo":
            cfg = load_config(args.config) if args.config else experimental_config()
            summary = run_demo(cfg, args.scenario, args.out, simulate_live=args.simulate_live)
            print("合成协议演示；角度阈值未做真人验证；没有真实摄像头或TTS。")
            print(dumps(summary["counts"], pretty=True))
            print(f"输出：{args.out.resolve()}")
        elif args.command == "replay":
            summary = replay_stream(args.input, args.out)
            print("离线协议重放完成；未播放声音，未写入训练数据库。")
            print(dumps(summary["counts"], pretty=True))
        elif args.command == "probe-feedback":
            from .delivery_probe import run_delivery_probe
            report=run_delivery_probe(args.out,suite=args.suite,hold_ms=args.hold_ms,repeats=args.repeats)
            print(dumps(report,pretty=True))
            return 0 if report["all_cases_passed"] else 1
        elif args.command == "evaluate-feedback":
            from .feedback_evaluation import evaluate_feedback_files
            result=evaluate_feedback_files(args.requests,args.acks,args.out,labels_path=args.labels,
                frames_path=args.frames,quality_path=args.quality_events,tolerance_ms=args.tolerance_ms,exposure_ms=args.exposure_ms)
            print(dumps(result,pretty=True))
        elif args.command == "sample-real":
            from .public_sample import run_sample
            result=run_sample(args.pose,args.labels,args.metadata,args.out,limit_per_class=args.limit_per_class,
                              config=load_config(args.config) if args.config else None,coordinate_mode=args.coordinates)
            print(dumps(result,pretty=True))
        else:
            result = evaluate_csv(args.predictions, args.labels, args.out)
            print(dumps(result["overall"], pretty=True))
    except (ValueError, OSError, KeyError, TypeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
