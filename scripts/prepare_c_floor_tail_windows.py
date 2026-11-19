"""Select native, previously untracked floor-video tails and render prediction-blind sheets."""

import argparse
import itertools
from hashlib import sha256
from pathlib import Path

from prepare_c_floor_unused_windows import EVIDENCE, floor, inventory, render

PLAN = floor.ROOT / "configs/c_floor_tail_range_confirmation.json"
INDEX = EVIDENCE / "floor_tail_index.json"
REVIEW = EVIDENCE / "floor_tail_review.json"


def windows(times, prior_end):
    if prior_end + 2 >= len(times):
        return []
    left = times[prior_end + 1] + 200
    right = min(times[-1] - 200, times[-2])
    duration = right - left
    if duration < 2500:
        return []
    centers = (0.25, 0.75) if duration >= 12000 else (0.5,)
    result = []
    for fraction in centers:
        center = left + duration * fraction
        inside = [
            i
            for i in range(prior_end + 1, len(times) - 1)
            if max(left, center - 3000) <= times[i] <= min(right, center + 3000)
        ]
        result.append(sorted({*inside[::2], inside[-1]}))
    return result


def manifest():
    import av

    records, _ = inventory()
    files = floor.inventory()
    rows, counts, seen = [], [], set()
    for code, (clip, person, frames) in sorted(records.items()):
        path = files[code][0]
        digest = clip["source_sha256"]
        if digest in seen or floor.sha256(path) != digest:
            raise ValueError(
                "Floor inventory contains an unverified or duplicate original"
            )
        seen.add(digest)
        with av.open(str(path)) as container:
            times = [
                round(float(f.pts * f.time_base) * 1000)
                for f in container.decode(video=0)
            ]
        if list(enumerate(times[: len(frames)])) != [(i, t) for i, t, *_ in frames]:
            raise ValueError("Cached frame and native presentation time disagree")
        if any(b <= a for a, b in itertools.pairwise(times)):
            raise ValueError("Non-increasing native presentation time")
        end = len(frames) - 1
        selected = windows(times, end)
        counts.append(
            {
                "clip": code,
                "sha256": digest,
                "group": f"mendeley/{person}",
                "prior_last": end,
                "source_frames": len(times),
                "windows": len(selected),
            }
        )
        for j, shown in enumerate(selected):
            alias = sha256(f"C-floor-tail-20261119/{digest}/{j}".encode()).hexdigest()[
                :8
            ]
            rows.append(
                {
                    "alias": alias,
                    "clip": code,
                    "group": f"mendeley/{person}",
                    "sha256": digest,
                    "roi": clip["roi"],
                    "head_side": clip["head_side"],
                    "prior_last": end,
                    "shown": shown,
                    "shown_ms": [times[i] for i in shown],
                }
            )
    if len({r["alias"] for r in rows}) != len(rows):
        raise ValueError("Duplicate blinded ID")
    return {
        "plan_sha256": floor.sha256(PLAN),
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
    locked = manifest()
    if args.sheets:
        render(locked["rows"], args.sheets)
    floor.write_json(args.out, locked)
    print(
        len(locked["rows"]), "blind windows;", len(locked["inventory"]), "unique movies"
    )
