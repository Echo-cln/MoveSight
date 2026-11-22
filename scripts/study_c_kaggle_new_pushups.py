"""Fetch the registered public push-up sample and prepare blind native-frame contact sheets."""

import argparse
import hashlib
import json
import re
from itertools import zip_longest
from pathlib import Path
from urllib.parse import quote
from urllib.request import urlopen

from study_c_external_floor_panels import EVIDENCE, floor

PLAN = floor.ROOT / "configs/c_kaggle_new_pushups.json"
PILOT = floor.ROOT / "docs/C/evidence/external_pilot/pushup_screen.json"
SOURCE = EVIDENCE / "kaggle_new_sources.json"
BASE = "https://api.kaggle.com/v1/datasets/"
DATASET = "mohamadashrafsalama/pushup"
INDEX = BASE + "list/" + DATASET + "?pageSize=200&datasetVersionNumber=1"


def read_bounded(url, limit):
    with urlopen(url, timeout=35) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Public response exceeds byte limit")
    return data


def select(files, old, budget):
    groups = [[] for _ in range(3)]
    for f in files:
        name = f["name"]
        if name in old or not name.lower().endswith(".mp4"):
            continue
        match = re.fullmatch(
            r"(Wrong|Correct) sequence/(Copy of push up )?(\d+)\.mp4", name
        )
        if not match:
            raise ValueError(f"Unregistered filename group: {name}")
        group = 2 if match[1] == "Correct" else 0 if match[2] else 1
        groups[group].append((int(match[3]), name, f["totalBytes"]))
    samples = []
    for group, target in zip(groups, (12, 8, 4), strict=True):
        group.sort()
        n = min(target, len(group))
        samples.append([group[((2 * i + 1) * len(group)) // (2 * n)] for i in range(n)])
    selected, skipped = [], []
    for triplet in zip_longest(*samples):
        for entry in triplet:
            if entry is None:
                continue
            _, name, size = entry
            if size > budget:
                skipped.append(name)
            else:
                budget -= size
                selected.append((name, size))
    return selected, skipped


def fetch(cache, out):
    cache.mkdir(exist_ok=True, parents=True)
    index = cache / "index.json"
    if not index.exists():
        index.write_bytes(read_bounded(INDEX, 150000))
    idx = json.loads(index.read_bytes())
    if idx["hasNextPageToken"]:
        raise ValueError("Incomplete public source index")
    pilot = floor.read(PILOT)["clips"]
    hashes = {r["sha256"] for r in pilot}
    budget = floor.read(PLAN)["budget_bytes"]
    picked, skipped = select(
        idx["datasetFiles"], {r["member"] for r in pilot}, budget - index.stat().st_size
    )
    found = {}
    for member, size in picked:
        key = hashlib.sha256(member.encode()).hexdigest()[:9]
        path = cache / (key + ".mp4")
        if not path.exists():
            data = read_bounded(
                BASE
                + "download/"
                + DATASET
                + "/"
                + quote(member, safe="")
                + "?datasetVersionNumber=1",
                size,
            )
            if len(data) != size or b"ftyp" not in data[:32]:
                raise ValueError("Unexpected source video")
            path.write_bytes(data)
        if path.stat().st_size != size:
            raise ValueError("Truncated cached video")
        sha = floor.sha256(path)
        found[key] = {
            "member": member,
            "file": path.name,
            "bytes": size,
            "sha256": sha,
            "duplicate_sha": sha in hashes,
        }
        hashes.add(sha)
    source_bytes = index.stat().st_size + sum(v["bytes"] for v in found.values())
    if source_bytes > budget:
        raise ValueError("Registered source budget exceeded")
    floor.write_json(
        out,
        {
            "plan_sha256": floor.sha256(PLAN),
            "pilot_sha256": floor.sha256(PILOT),
            "index_sha256": floor.sha256(index),
            "index_bytes": index.stat().st_size,
            "index": INDEX,
            "clips": found,
            "skipped_for_budget": skipped,
            "source_bytes": source_bytes,
        },
    )
    print(len(found), source_bytes)


def sheets(cache, source):
    from av import open as open_video
    from PIL import Image, ImageDraw

    docs = []
    for key, row in sorted(floor.read(source)["clips"].items()):
        path = cache / row["file"]
        if floor.sha256(path) != row["sha256"]:
            raise ValueError("Source digest changed")
        with open_video(str(path)) as stream:
            frames = [f.to_image() for f in stream.decode(video=0)]
        n = len(frames)
        page = Image.new("RGB", (5 * 193, ((n + 4) // 5 + 4) // 5 * 130), "white")
        draw = ImageDraw.Draw(page)
        for j, i in enumerate(range(0, n, 5)):
            f = frames[i].copy()
            f.thumbnail((190, 107))
            x = j % 5 * 193
            y = j // 5 * 130
            page.paste(f, (x + (190 - f.width) // 2, y))
            draw.text((x + 2, y + 108), f"{key} f{i}", fill="black")
        page.save(cache / (key + "_form.jpg"), quality=90)
        thumbs = []
        for i in [0, n // 6, n // 3, n // 2, 2 * n // 3, 5 * n // 6, n - 1]:
            f = frames[i].copy()
            f.thumbnail((141, 88))
            thumbs.append((i, f))
        docs.append((key, thumbs, n))
    for s in range(0, len(docs), 6):
        rows = docs[s : s + 6]
        page = Image.new("RGB", (7 * 145, len(rows) * 107), "white")
        draw = ImageDraw.Draw(page)
        for j, (k, images, n) in enumerate(rows):
            for h, (i, f) in enumerate(images):
                x = h * 145
                y = j * 107
                page.paste(f, (x + (140 - f.width) // 2, y))
                draw.text((x + 2, y + 88), f"{k} {i}/{n}", fill="black")
        page.save(cache / f"overview_{s // 6}.jpg", quality=92)


def evaluate(out):
    from capture_c_floor_relative_depth import (
        external_identity,
        external_inputs,
        load_depths,
    )
    from report_c_effectiveness import summarize
    from study_c_floor_relative_depth import predict, predictors
    from study_c_floor_sustained_hip_offset import extract
    from study_c_ucf_hip_groups import fit_mendeley
    from study_c_upper_arm import CONFIG

    review, poses, depths, public, baseline = (
        EVIDENCE / f
        for f in (
            "kaggle_new_review.json",
            "kaggle_new_poses.jsonl.gz",
            "kaggle_new_depths.jsonl.gz",
            "kaggle_new_public.json",
            "floor_sustained_hip_offset.json",
        )
    )
    scores = floor.read(public)
    if scores["poses_sha256"] != floor.sha256(poses) or scores[
        "review_sha256"
    ] != floor.sha256(review):
        raise ValueError("Public and research predictions use different sources")
    clips = floor.read(review)["clips"]
    actual = {(r["group"], *r["frames"]): r for r in scores["rows"]}
    tracks = list(external_inputs(review, poses))
    zz = load_depths(depths, external_identity(review, poses))
    refs = {
        key: {
            "person": r["group"],
            "label": r["trunk"]["subtype"],
            "held_18": r["trunk"]["decision"],
            "duration_seconds": r["duration_seconds"],
        }
        for key, r in actual.items()
    }
    inputs = predictors(tracks, zz, refs)
    fitted = fit_mendeley()
    limits = floor.read(baseline)["folds"]["all_training_people"]["depth"]
    rules = floor.load_config(CONFIG).rules
    peaks = {
        (k, frames[0][0], frames[-1][0]): extract(k, c, frames, zz, rules)["peaks"][
            "depth"
        ]
        for _, k, c, frames, _ in tracks
    }
    rows = []
    for r in inputs:
        key = (r["clip"], *r["frames"])
        p = actual[key]
        v = peaks[key]
        cue = [
            s
            for s, t in v.items()
            if t is not None and t["value"] > limits[s]["threshold"]
        ]
        predicted = predict(r, "xyz", fitted)
        single = predicted["decisions"]["add/0.80"]
        rows.append(
            {
                "clip": r["clip"],
                "scene": clips[r["clip"]]["scene"],
                "prior_pilot_scene": clips[r["clip"]]["prior_pilot_scene"],
                "frames": r["frames"],
                "range_truth": p["range"]["truth"],
                "range_public": p["range"]["decision"],
                "trunk_truth": p["trunk"]["truth"],
                "trunk_subtype": r["label"],
                "trunk_public": r["held_18"],
                "trunk_single": single,
                "probabilities": predicted["probabilities"],
                "trunk_sustained": "fail" if cue else single,
                "sustained_cues": cue,
                "peaks": v,
                "duration_seconds": r["duration_seconds"],
            }
        )
    if len(rows) != len(actual):
        raise ValueError("Missing registered Kaggle intervals")
    tables = {}
    for group, selected in (
        ("all", rows),
        ("new_scenes", [r for r in rows if not r["prior_pilot_scene"]]),
        ("possible_prior_scene", [r for r in rows if r["prior_pilot_scene"]]),
    ):
        tables[group] = {
            k: summarize(
                [
                    (
                        r[k.split("_")[0] + "_truth"],
                        r[k],
                        r["duration_seconds"],
                        r["scene"],
                    )
                    for r in selected
                ]
            )
            for k in ("range_public", "trunk_public", "trunk_single", "trunk_sustained")
        }
    floor.write_json(
        out,
        {
            "plan_sha256": floor.sha256(PLAN),
            "review_sha256": floor.sha256(review),
            "source_sha256": floor.sha256(SOURCE),
            "depths_sha256": floor.sha256(depths),
            "public_sha256": floor.sha256(public),
            "sustained_fit_sha256": floor.sha256(baseline),
            "training_people": fitted[2],
            "rows": rows,
            "tables": tables,
        },
    )
    print(
        [
            (
                r["clip"],
                r["range_truth"],
                r["range_public"],
                r["trunk_subtype"],
                r["trunk_sustained"],
            )
            for r in rows
        ]
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("task", choices=("fetch", "review-images", "evaluate"))
    p.add_argument("--cache", type=Path)
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    if a.out is None:
        a.out = EVIDENCE / "kaggle_new_scores.json" if a.task == "evaluate" else SOURCE
    if a.task != "evaluate" and a.cache is None:
        p.error("fetch and review-images require --cache")
    if a.task == "fetch":
        if a.out.exists():
            raise FileExistsError(a.out)
        fetch(a.cache, a.out)
    elif a.task == "evaluate":
        if a.out.exists():
            raise FileExistsError(a.out)
        evaluate(a.out)
    else:
        sheets(a.cache, a.out)
