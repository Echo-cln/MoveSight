"""Replay frozen research rules on previously uncounted, visually screened source movies."""

import argparse
from pathlib import Path

from prepare_c_uncounted_floor import HOME, INDEX, MEMBERS, PLAN, REVIEW, floor
from study_c_floor_tail_confirmation import capture, score_poses

POSES = HOME / "poses.jsonl.gz"
SCORES = HOME / "results.json"


def panel():
    index, review = floor.read(INDEX), floor.read(REVIEW)
    if (
        index["membership_sha256"] != floor.sha256(MEMBERS)
        or review["index_sha256"] != floor.sha256(INDEX)
        or review["plan_sha256"] != index["plan_sha256"]
        or index["plan_sha256"] != floor.sha256(PLAN)
    ):
        raise ValueError("Selection, prior cohort or frozen source review changed")
    clips, sources, persons = {}, {}, {}
    for movie, record in zip(index["movies"], review["movies"], strict=True):
        shown = set(movie["shown"])
        key = movie["clip"]
        if record["alias"] != movie["alias"]:
            raise ValueError("Unidentified movie review")
        accounted = set()
        for excluded in record["excluded"]:
            a, b = excluded["first"], excluded["last"]
            evidence = set(excluded["evidence"])
            if not (0 <= a <= b < len(movie["native_t_ms"])) or not (
                evidence
                and evidence <= shown
                and all(a <= n <= b for n in evidence)
                and excluded["reason"]
            ):
                raise ValueError("Invalid exclusion or source evidence")
            accounted.update(range(a, b + 1))
        previous = -1
        for i, rep in enumerate(record["reps"], start=1):
            a, m, b = rep["first"], rep["bottom"], rep["last"]
            fields = rep["range_frames"] + rep["trunk_frames"]
            if (
                rep["alias"] != f"{movie['alias']}-{i}"
                or not previous <= a < m < b
                or not set([a, m, b] + fields) <= shown
                or not rep["reason"]
                or not rep["range_frames"]
                or not rep["trunk_frames"]
                or not all(a <= f <= b for f in fields)
                or rep["range"] not in ("pass", "shallow", "unknown")
                or rep["trunk"] not in ("straight", "sag", "pike", "unknown")
                or any(a <= x["last"] and b >= x["first"] for x in record["excluded"])
            ):
                raise ValueError("Overlapping or unsupported visual review")
            accounted.update(range(a, b + 1))
            previous = b
        if accounted != set(range(len(movie["native_t_ms"]))):
            raise ValueError("Source timeline not fully accounted for")
        if record["reps"]:
            if (
                not record["support_evidence"]
                or not set(record["support_evidence"]) <= shown
            ):
                raise ValueError("Missing support evidence")
            clips[key] = {
                "source_sha256": movie["sha256"],
                "roi": record["roi"],
                "head_side": record["head_side"],
                "variant": "palms_toes_floor",
                "reps": record["reps"],
            }
            sources[key] = {"representative": key, "sha256": movie["sha256"]}
            persons[key] = movie["group"]
    return clips, sources, persons


def extraction_panel():
    # The streaming extractor needs only the last endpoint and includes all preceding frames.
    clips, sources, persons = panel()
    return (
        {k: {**c, "reps": c["reps"][-1:]} for k, c in clips.items()},
        sources,
        persons,
    )


def loaded(poses_file):
    clips, _, persons = panel()
    extraction, sources, _ = extraction_panel()
    tracks = floor.load_poses(poses_file, extraction, sources)
    for m in floor.read(INDEX)["movies"]:
        if m["clip"] in tracks:
            t = tracks[m["clip"]]
            if [f[1] for f in t] != m["native_t_ms"][: len(t)] or any(
                list(f[2:4]) != m["size"] for f in t
            ):
                raise ValueError("Tracking crop or clock differs from source")
    return clips, tracks, persons


def study(poses_file, out):
    from study_c_floor_sustained_trunk import BASE, OLD_FEATURES

    clips, tracks, persons = loaded(poses_file)
    batch = score_poses(clips, persons, tracks, "uncounted")
    batch["range"] = {k: batch["range"][k] for k in ("prior", "public_full_fit")}
    batch["trunk"] = {k: batch["trunk"][k] for k in ("held_18", "public_18")}
    for r in batch["rows"]:
        del r["previously_rejected_only"], r["public_strict"], r["trunk"]["held_17"]
    floor.write_json(
        out,
        {
            "hashes": {
                p.name: floor.sha256(p)
                for p in (PLAN, INDEX, REVIEW, poses_file, BASE, OLD_FEATURES)
            },
            "native_frames": {k: len(v) for k, v in tracks.items()},
            **batch,
        },
    )
    for name in ("range", "trunk"):
        print(name, {k: v["confusion"] for k, v in batch[name].items()})


def equal_height(poses_file, scores_file, out):
    from study_c_floor_equal_height import (
        CONFIG,
        earlier_rows,
        predict,
        sample,
        save_study,
    )

    clips, tracks, persons = loaded(poses_file)
    results = floor.read(scores_file)
    for p in (poses_file, PLAN, REVIEW, INDEX):
        if results["hashes"][p.name] != floor.sha256(p):
            raise ValueError(
                "Frozen baseline scores differ from this capture or review"
            )
    baseline = {(r["clip"], *r["frames"]): r for r in results["rows"]}
    if len(baseline) != len(results["rows"]):
        raise ValueError("Repeated baseline interval")
    rules = floor.load_config(CONFIG).rules
    queries = []
    for k, clip in sorted(clips.items()):
        for rep in clip["reps"]:
            a, b = rep["first"], rep["last"]
            r = baseline.pop((k, a, b))
            if persons[k] != r["person"] or rep["trunk"] != r["trunk"]["subtype"]:
                raise ValueError("Baseline subject or visual label changed")
            queries.append(
                sample(
                    "uncounted",
                    k,
                    clip,
                    tracks[k][a : b + 1],
                    persons[k],
                    rep["trunk"],
                    r["trunk"]["held_18"],
                    r["duration_seconds"],
                    rules,
                )
            )
    if baseline:
        raise ValueError("Extra baseline interval")
    donors = earlier_rows()
    if set(clips) & {r["clip"] for r in donors}:
        raise ValueError("New movie entered the earlier donor set")
    folds = predict(donors, queries)
    save_study(
        out,
        queries,
        folds,
        {
            "training_scope": "Fitted only on other participants from the earlier 260. Every new movie is excluded.",
            "inputs": {
                p.name: floor.sha256(p)
                for p in (PLAN, REVIEW, INDEX, poses_file, scores_file)
            },
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    take = actions.add_parser("capture")
    take.add_argument("--model", type=Path, required=True)
    for name in ("study", "equal-height"):
        sub = actions.add_parser(name)
        sub.add_argument("--poses", type=Path, default=POSES)
        sub.add_argument("--out", type=Path, required=True)
        if name == "equal-height":
            sub.add_argument("--scores", type=Path, default=SCORES)
    take.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        raise FileExistsError(args.out)
    if args.action == "capture":
        capture(args, extraction_panel)
    elif args.action == "study":
        study(args.poses, args.out)
    else:
        equal_height(args.poses, args.scores, args.out)
