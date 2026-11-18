"""Select a directional trunk rule on v080 and score the separately locked v090 panel."""
import argparse
from collections import Counter
from dataclasses import replace
from pathlib import Path

import study_c_side_pushups as floor
from fetch_c_symmetry_floor import floor_names
from movesight.coaching.io import write_json, write_jsonl
from movesight.coaching._core.rules.side_view import _observe

ROOT = floor.ROOT
EVIDENCE = ROOT / "docs/C/evidence/v090"
PLAN = ROOT / "configs/c_directional_calibration_plan.json"
LABELS = EVIDENCE / "floor_labels.json"
SOURCES = EVIDENCE / "floor_sources.json"
PROFILE = ROOT / "configs/experimental_directional_trunk.json"
BASE = ROOT / "configs/experimental_bilateral_shortening.json"


def source_panel():
    items = floor.inventory()
    if {row[1] for row in items.values()} != set(floor_names(range(1, 25))):
        raise ValueError("All 48 source members are required for cross-panel identity checks")
    all_sources = floor.lock_sources(items)
    exposed = {r["person_group"] for r in all_sources.values() if r["subject"] <= 17}
    new = {k: dict(r, panel="transfer") for k, r in all_sources.items() if r["subject"] >= 18}
    accepted = {k:r for k,r in new.items() if r["person_group"] not in exposed}
    excluded = {k:r for k,r in new.items() if r["person_group"] in exposed}
    return accepted, excluded


def directed_count(rows, label):
    members = [r for r in rows if r["reference"]["trunk"] == label]
    hits = [r for r in members if r["checks"][floor.CHECKS[1]]["verdict"] == "fail"]
    return len(hits), {r["person_group"] for r in hits}


def develop(out):
    labels, sources = floor.locked_inputs()
    poses = floor.load_poses(floor.POSES, labels, sources)
    baseline = floor.load_config(BASE)
    grid = floor.read(PLAN)["floor"]["grid"]
    options = []
    for threshold in [None, *grid]:
        cfg = replace(baseline, rules=replace(baseline.rules, pushup_trunk_sag_min_ratio=threshold))
        rows = floor.score_rows(labels, sources, poses, cfg)
        primary = [r for r in rows if r["variant"] == "palms_toes_floor"]
        hits, people = directed_count(primary, "sag")
        false, _ = directed_count(primary, "straight")
        options.append(dict(threshold=threshold, sag_hits=hits, sag_people=sorted(people),
                            straight_false=false, primary=floor.summarize(primary)))
    ref = options[0]
    choices = [v for v in options[1:] if v["straight_false"] <= ref["straight_false"] + 1
               and v["sag_hits"] > ref["sag_hits"]]
    chosen = max(choices, key=lambda v:(len(set(v["sag_people"]) - set(ref["sag_people"])),
                        v["sag_hits"], -v["straight_false"], v["threshold"]), default=ref)
    out.mkdir(parents=True, exist_ok=True)
    write_json(out/"development_grid.json", dict(selected=chosen["threshold"], options=options))
    print([(v["threshold"], v["sag_hits"], v["straight_false"]) for v in options], "selected", chosen["threshold"])


def panel_paths(panel):
    folder = {"development":floor.EVIDENCE,"transfer":EVIDENCE,"later":EVIDENCE/"later"}[panel]
    return folder/"floor_labels.json", folder/"floor_sources.json", folder/"floor_poses.jsonl.gz"


def compare(panel, out, caution=False):
    label_file, source_file, pose_file = panel_paths(panel)
    labels, sources = floor.locked_inputs(label_file,source_file)
    poses = floor.load_poses(pose_file, labels, sources)
    reports, detailed = {}, {}
    profiles = [("baseline", BASE), ("directional", PROFILE)]
    if caution:
        profiles.append(("caution",ROOT/"configs/experimental_floor_caution.json"))
    for variant, path in profiles:
        cfg = floor.load_config(path)
        rows = floor.score_rows(labels, sources, poses, cfg)
        primary = [r for r in rows if r["variant"] == "palms_toes_floor"]
        reports[variant] = dict(config_digest=cfg.digest(), all=floor.summarize(rows), primary=floor.summarize(primary),
            by_person={str(p):floor.summarize([r for r in primary if r["person_group"] == p])
                       for p in sorted({r["person_group"] for r in primary})},
            directed_failures=dict(Counter(r["reference"]["trunk"] for r in primary
                           if r["checks"][floor.CHECKS[1]]["reason"] == "EXPERIMENTAL_PROJECTED_PELVIS_DROP")))
        for row in rows:
            rec = detailed.setdefault((row["clip"], row["rep"]), {k:v for k,v in row.items() if k != "checks"})
            rec[variant] = row["checks"]
    out.mkdir(parents=True, exist_ok=False)
    write_jsonl(out/"repetitions.jsonl", detailed.values())
    write_json(out/"report.json", dict(panel=panel, members=len(sources), unique_clips=len(labels),
                                      pose_sha256=floor.sha256(pose_file), **reports))
    print(panel, reports[profiles[-1][0]]["primary"]["trunk"])


def diagnose(out):
    """Exact per-frame measurements underlying held-out misses, including invalid frames."""
    labels, sources = floor.locked_inputs(LABELS,SOURCES)
    poses = floor.load_poses(EVIDENCE/"floor_poses.jsonl.gz", labels, sources)
    cfg = floor.load_config(PROFILE)
    rows = []
    for key, clip in labels.items():
        context = floor.SetContext(key,"set",1,"pushup","manual","pushup_side_v1",floor.CHECKS,cfg.digest(),"offline")
        for index, r in enumerate(clip["reps"],1):
            meta, samples, rep = floor.rep_inputs(poses[key],clip,r["first"],r["last"],context,cfg,index)
            frames = []
            run_start, longest, previous = None, 0, None
            for i,(pose,motion) in enumerate(samples):
                trunk = _observe(i,pose,motion,floor.CHECKS[1],cfg.rules)
                arm = _observe(i,pose,motion,floor.CHECKS[0],cfg.rules)
                t = pose.meta.t_ms
                if trunk.hip_drop is None or trunk.hip_drop < cfg.rules.pushup_trunk_sag_min_ratio:
                    run_start = None
                else:
                    if run_start is None or t-previous > min(100,cfg.rules.max_gap_ms):
                        run_start = t
                    longest = max(longest,t-run_start)
                previous = t
                frames.append(dict(frame=pose.meta.frame_id,t_ms=t,phase=motion.phase,hip_drop=trunk.hip_drop,
                                   trunk_reason=trunk.reason, elbow_angle=arm.angle,arm_reason=arm.reason))
            rows.append(dict(clip=key,rep=index,subject=sources[key]["person_group"],variant=clip["variant"],
                reference={k:r[k] for k in ("trunk","range")},side=meta["side"],measured_turn=meta["measured_turn_frame"],
                visual_turn=r["bottom"],max_drop=max((f["hip_drop"] for f in frames if f["hip_drop"] is not None),default=None),
                longest_above_threshold_ms=longest,frames=frames))
    write_jsonl(out,rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", choices=("sources", "develop", "capture", "association", "compare","diagnose","examples"))
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--panel", choices=("development", "transfer","later"), default="transfer")
    parser.add_argument("--caution", action="store_true")
    parser.add_argument("--model", type=Path)
    parser.add_argument("--poses", type=Path)
    args = parser.parse_args()
    label_file,source_file,pose_file = panel_paths(args.panel)
    args.poses = args.poses or pose_file
    if args.task == "sources":
        accepted, excluded = source_panel()
        args.out.mkdir(exist_ok=True, parents=True)
        write_json(args.out / SOURCES.name, accepted)
        write_json(args.out / "floor_exclusions.json", excluded)
    elif args.task == "develop":
        develop(args.out)
    elif args.task == "capture":
        floor.capture(args, labels_path=label_file, sources_path=source_file)
    elif args.task == "association":
        floor.association_pages(args, labels_path=label_file, sources_path=source_file)
    elif args.task == "diagnose":
        diagnose(args.out)
    elif args.task == "examples":
        floor.examples(args, labels_path=label_file, sources_path=source_file)
    else:
        compare(args.panel, args.out,args.caution)
