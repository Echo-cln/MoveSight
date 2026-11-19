"""Find cached side-view movies outside the 260 reviewed actions and render source-only sheets."""

import argparse
import hashlib
from itertools import pairwise
from pathlib import Path

from prepare_c_floor_unused_windows import render
from study_c_external_floor_panels import EVIDENCE, floor

HOME = EVIDENCE / "floor_uncounted_movies"
PLAN = floor.ROOT / "configs/c_floor_uncounted_movies.json"
MEMBERS = EVIDENCE / "floor_evidence_frame_transfer.json"
INDEX = HOME / "index.json"
REVIEW = HOME / "review.json"


def manifest():
    import av

    files = floor.inventory()
    records = floor.lock_sources(files)
    earlier = floor.read(MEMBERS)["rows"]
    known = {records[r["clip"]]["sha256"] for r in earlier}
    donors = {r["person"] for r in earlier}
    if len(earlier) != 260 or len(known) != 40:
        raise ValueError("Earlier floor cohort changed")
    for r in earlier:
        if r["person"] != "mendeley/" + str(records[r["clip"]]["person_group"]):
            raise ValueError(
                "The earlier subject split disagrees with the 48-file grouping"
            )
    inventory, movies = {}, []
    old_reviews = {}
    for folder in ("v080", "v090"):
        old_reviews.update(
            floor.read(floor.ROOT / f"docs/C/evidence/{folder}/floor_labels.json")[
                "clips"
            ]
        )
    for key, row in sorted(records.items()):
        path = files[key][0]
        digest = floor.sha256(path)
        if digest != row["sha256"]:
            raise ValueError(f"Source movie changed: {key}")
        group = "mendeley/" + str(row["person_group"])
        inventory[key] = {
            "sha256": digest,
            "representative": row["representative"],
            "author_id": row["subject"],
            "group": group,
            "in_earlier_260_by_content": digest in known,
        }
        if key != row["representative"] or digest in known:
            continue
        alias = hashlib.sha256(("floor-uncounted/" + digest).encode()).hexdigest()[:8]
        with av.open(str(path)) as container:
            times = [
                round(float(frame.pts * frame.time_base) * 1000)
                for frame in container.decode(video=0)
            ]
        if len(times) < 3 or any(a >= b for a, b in pairwise(times)):
            raise ValueError("Missing or non-increasing native timestamps: " + key)
        image = next(floor.decoded_frames(path, 0, 0))[2]
        shown = sorted({*range(0, len(times), 2), len(times) - 1})
        prev = old_reviews.get(key, {})
        movies.append(
            {
                "alias": alias,
                "clip": key,
                "sha256": digest,
                "group": group,
                "group_in_earlier_260": group in donors,
                "size": list(image.size),
                "native_t_ms": times,
                "shown": shown,
                "earlier_other_protocol_intervals": [
                    [r["first"], r["last"]] for r in prev.get("reps", [])
                ],
            }
        )
    if len({r["alias"] for r in movies}) != len(movies):
        raise ValueError("Sheet identifier collision")
    return {
        "plan_sha256": floor.sha256(PLAN),
        "membership_sha256": floor.sha256(MEMBERS),
        "inventory": inventory,
        "movies": sorted(movies, key=lambda r: r["alias"]),
    }


def pages(index):
    result = []
    for movie in index["movies"]:
        for start in range(0, len(movie["shown"]), 40):
            result.append(
                {
                    "alias": f"{movie['alias']}_{start // 40 + 1:02d}",
                    "sha256": movie["sha256"],
                    "roi": [0, 0, *movie["size"]],
                    "shown": movie["shown"][start : start + 40],
                }
            )
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--sheets", type=Path)
    args = p.parse_args()
    if args.out.exists():
        raise FileExistsError(args.out)
    index = manifest()
    if args.sheets:
        render(pages(index), args.sheets)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    floor.write_json(args.out, index)
    print(
        len(index["inventory"]),
        "files,",
        len(index["movies"]),
        "distinct additional movies,",
        sum(len(m["shown"]) for m in index["movies"]),
        "shown frames",
    )
