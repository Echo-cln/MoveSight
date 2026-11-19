"""Compare flip-and-restore pose inference on the same people and independent optical frames."""

import argparse
import gzip
import json
from pathlib import Path

import numpy as np
from study_c_frontal_rgb import (
    EVIDENCE,
    IMAGE_SIZE,
    METHODS,
    OPTICAL_IDS,
    SEG_SHA,
    compare,
    load_capture,
)
from study_c_grouped_floor import score
from study_c_side_pushups import ROOT, load_config, sha256, write_json


def fuse(a, b):
    size = np.asarray(IMAGE_SIZE)
    left, right = a[:, :, :2] * size, b[:, :, :2] * size
    chord = np.stack(
        [
            np.linalg.norm(p[:, :2] - p[:, 4:], axis=2).mean(axis=1)
            for p in (left, right)
        ]
    ).mean(axis=0)
    center_distance = np.linalg.norm(left.mean(axis=1) - right.mean(axis=1), axis=1)
    joined = (a + b) / 2.0
    joined[:, :, 3:5] = np.minimum(a[:, :, 3:5], b[:, :, 3:5])
    good = np.isfinite(chord) & (chord > 0) & (center_distance <= 0.15 * chord)
    joined[~good] = np.nan
    return joined, int(good.sum())


def summarize(rows):
    return {
        name: {
            m: score(
                [r["reference"] for r in rows],
                [r[name][m]["verdict"] for r in rows],
                ("pass", "fail"),
            )
            for m in METHODS
        }
        for name in ("original", "mirrored", "fused")
    }


def run(original, mirrored, references, out):
    if out.exists():
        raise FileExistsError(out)
    a, b = load_capture(original), load_capture(mirrored, mirror=True)
    if a.keys() != b.keys() or any(a[k].keys() != b[k].keys() for k in a):
        raise ValueError("The two detector runs must cover identical source frames")
    cfg = load_config(ROOT / "configs/experimental_shoulder_travel.json")
    rows = []
    selected = set()
    with gzip.open(references, "rt", encoding="utf8") as stream:
        if json.loads(next(stream)) != {
            "version": 1,
            "segments": SEG_SHA,
            "joints": list(OPTICAL_IDS),
        }:
            raise ValueError("Unknown optical reference")
        for line in stream:
            r = json.loads(line)
            clip, indices = r["clip"], range(r["first"], r["last"] + 1)
            keys = {(clip, i) for i in indices}
            if keys & selected:
                raise ValueError("Overlapping source intervals")
            selected.update(keys)
            raw, flip = (np.stack([s[clip][i] for i in indices]) for s in (a, b))
            blend, good = fuse(raw, flip)
            row = {k: r[k] for k in ("clip", "person", "rep", "first", "last")}
            row.update(frames=len(indices), registered_center_frames=good)
            for name, points in (
                ("original", raw),
                ("mirrored", flip),
                ("fused", blend),
            ):
                result = compare(r, points, cfg)
                row["reference"] = result["reference"]["verdict"]
                row[name] = {
                    k: result[k] for k in (*METHODS, "association", "valid_frames")
                }
            rows.append(row)
    people = sorted({r["person"] for r in rows})
    write_json(
        out,
        {
            "original_sha": sha256(original),
            "mirrored_sha": sha256(mirrored),
            "reference_sha": sha256(references),
            "counts": summarize(rows),
            "people": {
                p: summarize([r for r in rows if r["person"] == p]) for p in people
            },
            "repetitions": rows,
        },
    )
    print(
        len(rows), {m: s["current_xy"]["confusion"] for m, s in summarize(rows).items()}
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--original", type=Path, default=EVIDENCE / "frontal_poses.jsonl.gz")
    p.add_argument("--mirrored", type=Path, required=True)
    p.add_argument(
        "--references", type=Path, default=EVIDENCE / "frontal_optical.jsonl.gz"
    )
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    run(args.original, args.mirrored, args.references, args.out)
