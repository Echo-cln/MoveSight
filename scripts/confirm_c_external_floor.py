"""Replay blinded external floor repetitions through the released C range and trunk rules."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import study_c_side_pushups as floor
from fetch_c_external_motion import EVIDENCE
from report_c_effectiveness import summarize


def panel(review):
    raw = floor.read(review)["clips"]
    clips = {k: r for k, r in raw.items() if r["reps"]}
    return clips, {k: {"representative": k, "sha256": r["source_sha256"]} for k, r in clips.items()}


def capture(args):
    clips, sources = panel(args.review)
    with TemporaryDirectory() as tmp:
        labels, manifest = Path(tmp)/"review.json", Path(tmp)/"sources.json"
        floor.write_json(labels, {"clips": clips})
        floor.write_json(manifest, sources)
        paths = {k: args.cache / v.get("file", k + ".avi") for k, v in clips.items()}
        floor.capture(args, labels_path=labels, sources_path=manifest, clip_paths=paths)


def score(args):
    from replay_c_grouped_range import public_final

    clips, sources = panel(args.review)
    poses = floor.load_poses(args.poses, clips, sources)
    profiles = {
        "range": "experimental_grouped_floor_range.json",
        "trunk": "experimental_phase_floor_trunk.json",
    }
    configs = {k: floor.load_config(floor.ROOT/"configs"/f) for k, f in profiles.items()}
    records = []
    for group, clip in clips.items():
        for ref in clip["reps"]:
            a, b = ref["first"], ref["last"]
            window = poses[group]
            record = dict(group=group, frames=[a,b], visual_bottom=ref["bottom"],
                          duration_seconds=(window[b+1][1] - window[a][1])/1000)
            for check, item in zip(floor.CHECKS, ("range","trunk"), strict=True):
                cfg = configs[item]
                ctx = floor.SetContext(group,"set",1,"pushup","manual","pushup_side_v1",
                                       floor.CHECKS,cfg.digest(),"offline")
                detail, pairs, close = floor.rep_inputs(window,clip,a,b,ctx,cfg,1)
                result = public_final(ctx, pairs, close, cfg, check)
                subtype = ref[item]
                truth = {"straight":"pass","sag":"fail","pike":"fail","shallow":"fail"}.get(subtype,subtype)
                record[item] = dict(subtype=subtype, truth=truth, decision=result.verdict,
                                    reason=result.reason_code, phase_turn=detail["measured_turn_frame"],
                                    associated_frames=detail["associated_frames"])
            records.append(record)
    tables = {k: summarize([(r[k]["truth"],r[k]["decision"],r["duration_seconds"],r["group"])
                            for r in records]) for k in profiles}
    for k,v in tables.items():
        print(k,v["confusion"],v["macro_f1"])
    floor.write_json(args.out, dict(review_sha256=floor.sha256(args.review), poses_sha256=floor.sha256(args.poses),
                                    config_digests={k:v.digest() for k,v in configs.items()},rows=records,tables=tables))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("task", choices=("capture","score"))
    p.add_argument("--review", type=Path, default=EVIDENCE/"ucf_blind_review.json")
    p.add_argument("--cache", type=Path)
    p.add_argument("--model", type=Path)
    p.add_argument("--poses", type=Path)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    if args.out.exists():
        raise FileExistsError(args.out)
    (capture if args.task == "capture" else score)(args)
