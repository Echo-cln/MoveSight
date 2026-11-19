"""Score pre-labelled late side-view floor cycles and reproduce actual offline C requests."""

from argparse import ArgumentParser, Namespace
from pathlib import Path

from replay_c_floor_sets import replay_set
from study_c_side_pushups import (
    ROOT,
    capture,
    foreground,
    load_config,
    load_poses,
    locked_inputs,
    score_rows,
    sha256,
    summarize,
    write_json,
)

EVIDENCE = ROOT / "docs/C/evidence/camera_followup"
LABELS = EVIDENCE / "floor_labels.json"
SOURCES = EVIDENCE / "floor_sources.json"
CONFIG = ROOT / "configs/experimental_shoulder_travel.json"


def study(poses_path, out):
    labels, sources = locked_inputs(LABELS, SOURCES)
    poses = load_poses(poses_path, labels, sources)
    cfg = load_config(CONFIG)
    rows = score_rows(labels, sources, poses, cfg)
    for row in rows:
        key = row["clip"]
        clip = labels[key]
        label = clip["reps"][0]
        row["severity"] = label["severity"]
        row["author_sampling_stratum"] = sources[key]["author_clip_form"]
        if not foreground(poses[key][label["last"] + 1], clip):
            row["requests"] = None
            row["replay_status"] = "No foreground pose at the proposed cycle closure"
            continue
        row["requests"] = replay_set(key, clip, poses[key], [(1, label)], cfg, "displayed")
        row["replay_status"] = "public final checked; simulated text displayed"
    report = {
        "config": cfg.digest(),
        "poses": sha256(poses_path),
        "summary": summarize(rows),
        "results": rows,
    }
    write_json(out, report)
    print(report["summary"], flush=True)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--poses", type=Path, default=EVIDENCE / "floor_poses.jsonl.gz")
    parser.add_argument(
        "--model", type=Path, help="Recapture the frozen source intervals to a new --poses file"
    )
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    if args.out.exists():
        parser.error("Use a new output file")
    if args.model:
        capture(Namespace(model=args.model, out=args.poses), labels_path=LABELS, sources_path=SOURCES)
    study(args.poses, args.out)
