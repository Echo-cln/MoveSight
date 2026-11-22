"""Recover native UCF members from the published hip-reference groups and score new intervals."""

import argparse
import itertools
import re
import zlib
from collections import defaultdict
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from capture_c_floor_contours import all_segments
from capture_c_floor_relative_depth import (
    external_identity,
    external_inputs,
    load_depths,
)
from fetch_c_camera_evidence import publish
from fetch_c_external_motion import EVIDENCE, CachedRanges, ledger
from fetch_c_external_motion import PLAN as ARCHIVE
from report_c_effectiveness import summarize
from study_c_external_floor_panels import LABEL, floor
from study_c_floor_causal_posture import FROZEN
from study_c_floor_relative_depth import fit, predict, predictors

PLAN = floor.ROOT / "configs/c_ucf_hip_reference_groups.json"
OLD = EVIDENCE / "ucf_motion_remaining_sources.json"
SOURCE = EVIDENCE / "ucf_hip_group_sources.json"
REVIEW = EVIDENCE / "ucf_hip_group_review.json"
POSES = EVIDENCE / "ucf_hip_group_poses.jsonl.gz"
DEPTHS = EVIDENCE / "ucf_hip_group_depths.jsonl.gz"
PUBLIC = EVIDENCE / "ucf_hip_group_public.json"


def fetch(cache, out):
    archive = floor.read(ARCHIVE)
    plan = floor.read(PLAN)
    old = floor.read(OLD)
    cap = old["unique_source_bytes"] + plan["additional_block_bytes"]
    remote = CachedRanges(
        [archive["ucf_archive"]],
        archive["ucf_archive_bytes"],
        cache / "ranges" / "UCF101",
        cap,
    )
    chosen = {}
    with ZipFile(remote) as z:
        for inf in z.infolist():
            m = re.search(
                r"(?:^|/)PushUps/v_PushUps_g(\d{2})_c(\d{2})\.avi$", inf.filename
            )
            if m and int(m[1]) in plan["groups"]:
                chosen[(int(m[1]), int(m[2]))] = inf
        rows = {}
        for (g, c), v in sorted(chosen.items()):
            alias = f"g{g:02}c{c:02}"
            path = cache / (f"g{g:02}.avi" if c == 1 else alias + ".avi")
            if not path.exists():
                try:
                    data = z.read(v)
                except ValueError as exc:
                    if str(exc) != "Registered source budget exhausted":
                        raise
                    break
                publish(path, data)
            data = path.read_bytes()
            if len(data) != v.file_size or zlib.crc32(data) & 0xFFFFFFFF != v.CRC:
                raise ValueError("Original AVI differs from the archive directory")
            rows[alias] = {
                "file": path.name,
                "member": v.filename,
                "sha256": floor.sha256(path),
                "crc32": v.CRC,
                "bytes": len(data),
                "group": f"g{g:02}",
                "prior_c01": c == 1,
            }
    blocks = ledger(cache / "ranges")
    if any(blocks.get(k) != v for k, v in old["blocks"].items()):
        raise ValueError("Previously archived ranges changed")
    extra = {k: v for k, v in blocks.items() if k not in old["blocks"]}
    used = sum(v["bytes"] for v in extra.values())
    floor.write_json(
        out,
        {
            "plan_sha256": floor.sha256(PLAN),
            "prior_ledger_sha256": floor.sha256(OLD),
            "members": rows,
            "registered_members": len(chosen),
            "additional_blocks": extra,
            "additional_unique_source_bytes": used,
        },
    )
    print(len(rows), len(chosen), used, flush=True)


def review_images(cache, source):
    from PIL import Image, ImageDraw

    recordings = {}
    for k, r in floor.read(source)["members"].items():
        path = cache / r["file"]
        if floor.sha256(path) != r["sha256"]:
            raise ValueError("Source changed")
        frames = list(floor.decoded_frames(path))
        if any(b[1] <= a[1] for a, b in itertools.pairwise(frames)):
            raise ValueError("Nonmonotonic source PTS")
        page = Image.new(
            "RGB", (5 * 186, ((len(frames) + 4) // 5 + 4) // 5 * 132), "white"
        )
        draw = ImageDraw.Draw(page)
        for j, i in enumerate(range(0, len(frames), 5)):
            f = frames[i][2].copy()
            f.thumbnail((183, 108))
            x = j % 5 * 186
            y = j // 5 * 132
            page.paste(f, (x + (186 - f.width) // 2, y))
            draw.text((x + 2, y + 108), f"{k} f{i}", fill="black")
        page.save(cache / (k + "_form.jpg"), quality=91)
        recordings[k] = np.stack(
            [
                np.array(f[2].convert("L").resize((48, 36)), dtype=np.float32)
                for f in frames
            ]
        )
    runs = []
    for k, x in recordings.items():
        for old, y in recordings.items():
            if old >= k or old[:3] != k[:3]:
                continue
            distance = np.array([np.abs(y - frame).mean(axis=(1, 2)) for frame in x])
            for offset in range(-len(y) + 1, len(x)):
                a = max(0, offset)
                b = max(0, -offset)
                n = min(len(x) - a, len(y) - b)
                similar = distance[np.arange(a, a + n), np.arange(b, b + n)] <= 2.5
                edges = np.diff(np.r_[0, similar.astype(int), 0])
                for start, end in zip(
                    np.flatnonzero(edges == 1), np.flatnonzero(edges == -1), strict=True
                ):
                    if end - start < 6:
                        continue
                    run = x[a + start : a + end]
                    if np.abs(run[1:] - run[0]).mean(axis=(1, 2)).max() < 3:
                        continue
                    runs.append(
                        {
                            "clip": k,
                            "interval": [int(a + start), int(a + end - 1)],
                            "earlier": old,
                            "earlier_interval": [int(b + start), int(b + end - 1)],
                        }
                    )
    floor.write_json(
        cache / "hip_group_visual_overlap.json",
        {
            "source_sha256": floor.sha256(source),
            "frames": {k: len(v) for k, v in recordings.items()},
            "runs": runs,
        },
    )


def fit_mendeley():
    fields = ("person", "label", "held_18", "duration_seconds")
    old = {
        (r["clip"], *r["frames"]): {k: r[k] for k in fields}
        for r in floor.read(FROZEN)["floor"]["rows"]
    }
    training = predictors(
        all_segments(), load_depths(EVIDENCE / "floor_relative_depths.jsonl.gz"), old
    )
    return fit(training, "xyz")


def score(out):
    public = floor.read(PUBLIC)
    if public["poses_sha256"] != floor.sha256(POSES) or public[
        "review_sha256"
    ] != floor.sha256(REVIEW):
        raise ValueError("Quality baseline does not match the fixed review")
    fitted = fit_mendeley()
    refs = {
        (r["group"], *r["frames"]): {
            "person": r["group"][:3],
            "label": r["trunk"]["subtype"],
            "held_18": r["trunk"]["decision"],
            "duration_seconds": r["duration_seconds"],
        }
        for r in public["rows"]
    }
    sources = (
        (panel, k, clip, frames, k[:3])
        for panel, k, clip, frames, _ in external_inputs(REVIEW, POSES)
    )
    zz = load_depths(DEPTHS, external_identity(REVIEW, POSES))
    inputs = predictors(sources, zz, refs)
    review = floor.read(REVIEW)
    flags = {
        (k, r["first"], r["last"]): r["overlap"]
        for k, c in review["clips"].items()
        for r in c["reps"]
    }
    public_rows = {(r["group"], *r["frames"]): r for r in public["rows"]}
    rows = []
    for r in inputs:
        key = (r["clip"], *r["frames"])
        prob = predict(r, "xyz", fitted)
        rows.append(
            {
                "clip": r["clip"],
                "group": r["person"],
                "frames": r["frames"],
                "overlap": flags.pop(key),
                "trunk_label": r["label"],
                "trunk_truth": LABEL[r["label"]],
                "trunk_public": r["held_18"],
                "trunk_candidate": prob["decisions"]["add/0.80"],
                "probabilities": prob["probabilities"],
                "range_truth": public_rows[key]["range"]["truth"],
                "range_public": public_rows[key]["range"]["decision"],
                "duration_seconds": r["duration_seconds"],
            }
        )
    if flags:
        raise ValueError("Registered interval omitted")
    groups = defaultdict(list)
    for r in rows:
        if not r["overlap"]:
            groups[r["group"]].append(r)
            groups["all_new_intervals"].append(r)
    tables = {}
    for k, v in groups.items():
        tables[k] = {
            method: summarize(
                [(r[ref], r[method], r["duration_seconds"], r["group"]) for r in v]
            )
            for method, ref in (
                ("trunk_public", "trunk_truth"),
                ("trunk_candidate", "trunk_truth"),
                ("range_public", "range_truth"),
            )
        }
    floor.write_json(
        out,
        {
            "plan_sha256": floor.sha256(PLAN),
            "source_sha256": floor.sha256(SOURCE),
            "review_sha256": floor.sha256(REVIEW),
            "public_sha256": floor.sha256(PUBLIC),
            "depths_sha256": floor.sha256(DEPTHS),
            "training_people": fitted[2],
            "rows": rows,
            "tables": tables,
        },
    )
    print(
        "new intervals",
        [(k, v["trunk_candidate"]["confusion"]) for k, v in tables.items()],
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("task", choices=("fetch", "review-images", "score"))
    p.add_argument("--cache", type=Path)
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    if a.out and a.out.exists():
        raise FileExistsError(a.out)
    if a.task == "fetch":
        if not a.cache or not a.out:
            p.error("fetch requires --cache and --out")
        fetch(a.cache, a.out)
    elif a.task == "review-images":
        if not a.cache:
            p.error("review-images requires --cache")
        review_images(a.cache, SOURCE)
    else:
        if not a.out:
            p.error("score requires --out")
        score(a.out)
