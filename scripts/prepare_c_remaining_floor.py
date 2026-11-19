"""Index every still-unscored usable interval in the cached floor recordings."""

import argparse
from hashlib import sha256
from itertools import groupby, pairwise
from pathlib import Path

from prepare_c_floor_tail_windows import INDEX as TAIL_INDEX
from prepare_c_floor_unused_windows import EVIDENCE, floor, inventory, render

HOME = EVIDENCE / "floor_remaining"
INDEX = HOME / "index.json"
REVIEW = HOME / "review.json"
PLAN = floor.ROOT / "configs/c_floor_remaining_intervals.json"
GAP_INDEX = EVIDENCE / "floor_unused_index.json"
PRIOR = EVIDENCE / "floor_forearm_bound.json"


def remaining(times, taken):
    used = {idx for a, b in taken for idx in range(a, b + 1)}
    windows = []
    for unused, indices in groupby(range(len(times)), key=lambda i: i not in used):
        if not unused:
            continue
        run = list(indices)
        lo, hi = times[run[0]] + 200, times[run[-1]] - 200
        inside = [i for i in run if lo <= times[i] <= hi and i + 1 < len(times)]
        if len(inside) < 2 or times[inside[-1]] - times[inside[0]] < 2500:
            continue
        windows.append(sorted({*inside[::2], inside[-1]}))
    return windows


def manifest():
    import av

    records, taken = inventory()
    tail, gaps = floor.read(TAIL_INDEX), floor.read(GAP_INDEX)
    files = floor.inventory()
    for w in tail["rows"] + gaps["rows"]:
        taken[w["clip"]].add((w["shown"][0], w["shown"][-1]))
    rows, counts = [], {}
    for item in tail["inventory"]:
        key = item["clip"]
        path = files[key][0]
        clip, person, history = records[key]
        if (
            floor.sha256(path) != clip["source_sha256"]
            or clip["source_sha256"] != item["sha256"]
        ):
            raise ValueError("Original movie changed")
        with av.open(str(path)) as container:
            times = [
                round(float(f.pts * f.time_base) * 1000)
                for f in container.decode(video=0)
            ]
        if len(times) != item["source_frames"] or any(
            y <= x for x, y in pairwise(times)
        ):
            raise ValueError("Source frame count or native clock changed")
        if times[: len(history)] != [f[1] for f in history]:
            raise ValueError("Original pose clock changed")
        windows = remaining(times, taken[key])
        counts[key] = {
            "source_frames": len(times),
            "sha256": item["sha256"],
            "group": item["group"],
            "excluded_intervals": sorted(taken[key]),
            "eligible_windows": len(windows),
        }
        for shown in windows:
            alias = sha256(
                f"C-floor-remaining/{item['sha256']}/{shown[0]}/{shown[-1]}".encode()
            ).hexdigest()[:8]
            rows.append(
                {
                    "alias": alias,
                    "clip": key,
                    "group": f"mendeley/{person}",
                    "sha256": item["sha256"],
                    "roi": clip["roi"],
                    "head_side": clip["head_side"],
                    "shown": shown,
                    "shown_ms": [times[i] for i in shown],
                }
            )
    if len({r["alias"] for r in rows}) != len(rows):
        raise ValueError("Duplicate review ID")
    return {
        "inputs": {
            p.name: floor.sha256(p) for p in (PLAN, GAP_INDEX, TAIL_INDEX, PRIOR)
        },
        "inventory": counts,
        "rows": sorted(rows, key=lambda r: r["alias"]),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--sheets", type=Path)
    args = parser.parse_args()
    if args.out.exists():
        raise FileExistsError(args.out)
    index = manifest()
    if args.sheets:
        render(index["rows"], args.sheets)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    floor.write_json(args.out, index)
    print(
        len(index["rows"]),
        "intervals from",
        len({r["group"] for r in index["rows"]}),
        "people",
    )
