"""Make blinded contact sheets from previously unlabelled intervals of cached floor tracks."""

import argparse
import hashlib
import itertools
from collections import defaultdict
from pathlib import Path

from study_c_upper_arm import clips, floor

ROOT = floor.ROOT
EVIDENCE = ROOT / "docs/C/evidence/effectiveness"
PLAN = ROOT / "configs/c_floor_unseen_windows.json"
VIDEOS = ROOT / "data/public/c_symmetry_floor/floor"


def inventory():
    records = {}
    labelled = defaultdict(set)
    for panel, clip_id, person, clip, frames, reps, offset in clips():
        if panel == "mmfit":
            continue
        if offset != 0:
            raise ValueError("Expected native movie frame indices")
        labelled[clip_id].update((r["first"], r["last"]) for r in reps)
        if clip_id in records:
            prev_clip, prev_person, prev_frames = records[clip_id]
            if prev_person != person or any(
                prev_clip[k] != clip[k] for k in ("source_sha256", "roi", "head_side")
            ):
                raise ValueError("Repetition panels disagree on movie or person")
            if len(prev_frames) >= len(frames):
                continue
        records[clip_id] = clip, person, frames
    return records, labelled


def unused_gap(times, old):
    intervals = sorted(old)
    gaps = [
        (a[1] + 1, b[0] - 1)
        for a, b in itertools.pairwise(intervals)
        if b[0] > a[1] + 1
    ]
    if not gaps:
        return None
    left, right = max(gaps, key=lambda g: (times[g[1]] - times[g[0]], -g[0]))
    if times[right] - times[left] < 2500:
        return None
    midpoint = (times[left] + times[right]) / 2
    start = max(times[left] + 200, midpoint - 2700)
    stop = min(times[right] - 200, midpoint + 2700)
    inside = [i for i in range(left, right + 1) if start <= times[i] <= stop]
    shown = sorted({*inside[::3], inside[-1]})
    return [left, right], shown


def manifest():
    records, labelled = inventory()
    result = []
    for clip_id, (clip, person, frames) in records.items():
        times = [f[1] for f in frames]
        if [f[0] for f in frames] != list(range(len(frames))):
            raise ValueError("Cached track changed its native index")
        gap = unused_gap(times, labelled[clip_id])
        if gap:
            digest = clip["source_sha256"]
            alias = hashlib.sha256(
                ("C-floor-gap-study-v1/" + digest).encode()
            ).hexdigest()[:7]
            bounds, shown = gap
            result.append(
                {
                    "alias": alias,
                    "clip": clip_id,
                    "group": f"mendeley/{person}",
                    "sha256": digest,
                    "gap": bounds,
                    "shown": shown,
                    "shown_ms": [times[i] for i in shown],
                    "roi": clip["roi"],
                }
            )
    if len({r["alias"] for r in result}) != len(result):
        raise ValueError("Duplicate review alias")
    return sorted(result, key=lambda r: r["alias"])


def render(rows, directory):
    from PIL import Image, ImageDraw, ImageOps

    directory.mkdir(parents=True, exist_ok=False)
    wanted = {r["sha256"] for r in rows}
    paths = {}
    for path in VIDEOS.rglob("*.mp4"):
        digest = floor.sha256(path)
        if digest in wanted:
            paths[digest] = path
    if paths.keys() != wanted:
        raise ValueError("Missing original movie")
    for row in rows:
        shown = row["shown"]
        images = {
            i: im.crop(tuple(row["roi"]))
            for i, _, im in floor.decoded_frames(
                paths[row["sha256"]], shown[0], shown[-1]
            )
            if i in shown
        }
        if set(images) != set(shown):
            raise ValueError("Unmatched original frames")
        width, height, cols = 265, 153, 5
        sheet = Image.new(
            "RGB",
            (width * cols, (height + 18) * ((len(shown) + cols - 1) // cols)),
            "white",
        )
        draw = ImageDraw.Draw(sheet)
        for j, idx in enumerate(shown):
            x, y = j % cols * width, j // cols * (height + 18)
            photo = ImageOps.contain(images[idx], (width - 2, height))
            sheet.paste(photo, (x + (width - photo.width) // 2, y))
            draw.text((x + 5, y + height), f"{row['alias']}  {idx}", fill="black")
        sheet.save(directory / (row["alias"] + ".jpg"), quality=88)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--sheets", type=Path)
    args = parser.parse_args()
    if args.out.exists():
        raise FileExistsError(args.out)
    selected = manifest()
    if args.sheets:
        render(selected, args.sheets)
    floor.write_json(args.out, {"plan_sha256": floor.sha256(PLAN), "rows": selected})
    print(
        len(selected), "recordings from", len({r["group"] for r in selected}), "groups"
    )
