"""Acquire and replay the small post-freeze confirmation sample for the floor posture model."""

import argparse
import hashlib
import json
from pathlib import Path
from urllib.parse import quote

from study_c_kaggle_new_pushups import (
    BASE,
    DATASET,
    EVIDENCE,
    PILOT,
    SOURCE,
    floor,
    read_bounded,
    sheets,
)

PLAN = floor.ROOT / "configs/c_floor_chain_new_movies.json"
SOURCES = EVIDENCE / "chain_new_sources.json"
REVIEW = EVIDENCE / "chain_new_review.json"
POSES = EVIDENCE / "chain_new_poses.jsonl.gz"
DEPTHS = EVIDENCE / "chain_new_depths.jsonl.gz"


def fetch(cache, index, out):
    old = floor.read(SOURCE)
    if floor.sha256(index) != old["index_sha256"]:
        raise ValueError("Local member listing changed")
    pilot = floor.read(PILOT)["clips"]
    prior = [*old["clips"].values(), *pilot]
    names, seen = {r["member"] for r in prior}, {r["sha256"] for r in prior}
    groups = [[], [], []]
    for f in json.loads(index.read_bytes())["datasetFiles"]:
        name, size = f["name"], f["totalBytes"]
        if name in names or not name.endswith(".mp4") or size < 50000:
            continue
        group = 2 if name.startswith("Correct sequence/") else int("Copy of" in name)
        groups[group].append((size, name))
    selected = [min(v) for v in groups]
    budget = sum(size for size, _ in selected)
    if budget > floor.read(PLAN)["maximum_new_source_bytes"]:
        raise ValueError("Exceeds remaining approved source allowance")
    cache.mkdir(exist_ok=True, parents=True)
    clips = {}
    # Stable aliases conceal folder-based coarse descriptions during visual review.
    for size, name in selected:
        alias = hashlib.sha256(name.encode()).hexdigest()[:9]
        path = cache / (alias + ".mp4")
        if not path.exists():
            raw = read_bounded(
                BASE
                + "download/"
                + DATASET
                + "/"
                + quote(name, safe="")
                + "?datasetVersionNumber=1",
                size,
            )
            if len(raw) != size or b"ftyp" not in raw[:32]:
                raise ValueError("Unexpected public source movie")
            path.write_bytes(raw)
        h = floor.sha256(path)
        if path.stat().st_size != size:
            raise ValueError("Incomplete local source")
        clips[alias] = {
            "member": name,
            "bytes": size,
            "file": path.name,
            "sha256": h,
            "duplicate_sha": h in seen,
        }
        seen.add(h)
    floor.write_json(
        out,
        {
            "plan_sha256": floor.sha256(PLAN),
            "index_sha256": floor.sha256(index),
            "previous_sha256": floor.sha256(SOURCE),
            "clips": clips,
            "source_bytes": budget,
        },
    )
    print("New source bytes", budget)


def replay(out):
    from capture_c_ear_heel_chain import load
    from capture_c_floor_relative_depth import (
        external_identity,
        external_inputs,
        load_depths,
    )
    from replay_c_chain_floor_trunk import ITEM, PROFILE, compact, enriched_inputs
    from replay_c_grouped_range import public_final
    from report_c_effectiveness import summarize
    from study_c_external_floor_panels import LABEL

    cfg = floor.load_config(PROFILE)
    sources, review = floor.read(SOURCES), floor.read(REVIEW)
    if review["source_sha256"] != floor.sha256(SOURCES) or set(review["clips"]) != set(
        sources["clips"]
    ):
        raise ValueError("Review and public members differ")
    rows = []
    extra = load("kaggle_confirmation")
    depths = load_depths(DEPTHS, external_identity(REVIEW, POSES))
    for _, key, clip, frames, _ in external_inputs(REVIEW, POSES, with_closing=True):
        ctx, pairs, close = enriched_inputs(key, frames, clip, cfg, extra, depths)
        trunk = public_final(ctx, pairs, close, cfg, ITEM)
        reach = public_final(ctx, pairs, close, cfg, "pushup_range")
        (ref,) = clip["reps"]
        if (ref["first"], ref["last"]) != (frames[0][0], frames[-2][0]):
            raise ValueError("Video and replay intervals differ")
        rows.append(
            {
                "clip": key,
                "frames": [ref["first"], ref["last"]],
                "person": clip["scene"],
                "previously_seen_scene": clip["previously_seen_scene"],
                "trunk_label": ref["trunk"],
                "range_label": ref["range"],
                "trunk": compact(trunk),
                "reach": compact(reach),
                "seconds": (close.end_ms - close.start_ms) / 1000,
            }
        )
    tables = {
        group: {
            "trunk": summarize(
                [
                    (
                        LABEL[r["trunk_label"]],
                        r["trunk"]["verdict"],
                        r["seconds"],
                        r["person"],
                    )
                    for r in subset
                ]
            ),
            "range": summarize(
                [
                    (
                        "fail" if r["range_label"] == "shallow" else r["range_label"],
                        r["reach"]["verdict"],
                        r["seconds"],
                        r["person"],
                    )
                    for r in subset
                ]
            ),
        }
        for group, subset in (
            ("all", rows),
            ("distinct_scenes", [r for r in rows if not r["previously_seen_scene"]]),
        )
    }
    floor.write_json(
        out,
        {
            "plan_sha256": floor.sha256(PLAN),
            "review_sha256": floor.sha256(REVIEW),
            "config_hash": cfg.digest(),
            "source_count": len(sources["clips"]),
            "rows": rows,
            "tables": tables,
        },
    )
    print(len(rows), "eligible native repetitions")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="task", required=True)
    f = sub.add_parser("fetch")
    f.add_argument("--index", required=True, type=Path)
    f.add_argument("--cache", required=True, type=Path)
    f.add_argument("--out", required=True, type=Path)
    s = sub.add_parser("sheets")
    s.add_argument("--cache", required=True, type=Path)
    q = sub.add_parser("replay")
    q.add_argument("--out", required=True, type=Path)
    a = p.parse_args()
    if getattr(a, "out", None) and a.out.exists():
        raise FileExistsError(a.out)
    if a.task == "fetch":
        fetch(a.cache, a.index, a.out)
    elif a.task == "sheets":
        sheets(a.cache, SOURCES)
    else:
        replay(a.out)
