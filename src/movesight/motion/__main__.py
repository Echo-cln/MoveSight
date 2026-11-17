"""Offline B-module runner: stdlib only; consumes A's PoseFrame JSONL."""
from __future__ import annotations

import argparse
import json
import sys
from contextlib import nullcontext
from dataclasses import asdict
from pathlib import Path

from movesight.contracts import Boundary, ContractError, FrameMeta, Landmark, PoseFrame, SetContext
from .engine import BaselineMotionEngine, MotionConfig
from .synthetic import demo_context, demo_poses
from .io import atomic_output, loads
from .replay import replay_rows


def read_poses(path):
    with Path(path).open(encoding="utf-8-sig") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                data = loads(line)
                data["meta"] = FrameMeta(**data["meta"])
                data["landmarks"] = tuple(None if p is None else Landmark(**p) for p in data["landmarks"])
                data["reason_codes"] = tuple(data["reason_codes"])
                yield PoseFrame(**data)
            except (ValueError, TypeError, KeyError) as error:
                raise ValueError(f"Invalid PoseFrame at line {line_number}: {error}") from error


def main(argv=None):
    parser = argparse.ArgumentParser(description="MoveSight B offline motion baseline")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--demo", choices=("squat", "pushup"), help="Explicitly synthetic skeleton demo")
    source.add_argument("--poses", type=Path, help="A's PoseFrame JSONL, schema 2.0.0")
    parser.add_argument("--context", type=Path, help="SetContext JSON; required with --poses")
    parser.add_argument("--scenario", choices=("complete", "shallow", "stop_midway"), default="complete")
    parser.add_argument("--output", type=Path, help="New output JSONL file; refuses to overwrite")
    parser.add_argument("--format", choices=("motion", "c-replay"), default="motion")
    parser.add_argument("--coaching-config", type=Path, help="C config JSON, required for c-replay")
    parser.add_argument("--suggest", action=argparse.BooleanOptionalAction, default=True,
                        help="Advisory candidates enabled by default; never auto-switches the set")
    parser.add_argument("--legacy", action="store_true", help="Replay the fixed-threshold baseline for comparison")
    parser.add_argument("--diagnostics", action="store_true", help="Attach frame-bound B diagnostics to motion rows")
    args = parser.parse_args(argv)
    if args.poses and not args.context:
        parser.error("--poses requires --context")
    if args.format == "c-replay" and not args.coaching_config:
        parser.error("--format c-replay requires --coaching-config")
    try:
        if args.demo:
            context = demo_context(args.demo)
            poses = demo_poses(context, args.scenario)
        else:
            data = loads(args.context.read_text(encoding="utf-8-sig"))
            data["required_check_ids"] = tuple(data["required_check_ids"])
            context = SetContext(**data)
            poses = read_poses(args.poses)
        config = MotionConfig(suggest_actions=args.suggest,adaptive_range=not args.legacy)
        engine = BaselineMotionEngine(config)
        engine.reset(context)
        destination = atomic_output(args.output) if args.output else nullcontext(sys.stdout)
        with destination as out:
            def write(record):
                out.write(json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n")
            if args.format == "c-replay":
                cfg = loads(args.coaching_config.read_text(encoding="utf-8-sig"))
                if type(cfg) is not dict:
                    raise ValueError("Coaching config must be a JSON object")
                for row in replay_rows(poses, context, cfg, synthetic=bool(args.demo), config=config):
                    write(row)
                return 0
            write({"kind": "input", "synthetic": bool(args.demo), "context": asdict(context),
                   "motion_config": asdict(config)})
            last = None
            for pose in poses:
                result = engine.process(pose, context)
                last = pose.meta
                row={"kind":"motion","result":asdict(result)}
                if args.diagnostics:
                    row["diagnostics"]=engine.diagnostics()
                write(row)
            events = engine.flush(Boundary(context.context_rev, context.set_id,
                                          last.t_ms if last else 0,
                                          last.frame_id if last else None, "stop"), context)
            write({"kind": "flush", "events": [asdict(e) for e in events]})
            write({"kind": "summary", "synthetic": bool(args.demo),
                   "completed_reps": engine.completed_reps, "attempts": engine.attempt_count})
        return 0
    except (ContractError, ValueError, TypeError, KeyError, OSError) as error:
        print(f"B module failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
