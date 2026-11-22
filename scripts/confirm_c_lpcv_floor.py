"""Review and replay all push-up clips of the independently released LPCV supplement."""

import argparse
import hashlib
import itertools
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path, PurePosixPath
from urllib.request import Request, urlopen

from fetch_c_camera_evidence import publish
from study_c_external_floor_panels import EVIDENCE, floor

PLAN = floor.ROOT / "configs/c_lpcv_supplement_pushups.json"


def bounded(url, limit):
    with urlopen(
        Request(url, headers={"Accept-Encoding": "identity"}), timeout=30
    ) as res:
        data = res.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Unexpected upstream size")
    return data


def fetch(cache, out):
    cfg = floor.read(PLAN)
    repo, rev, directory = (cfg[k] for k in ("repository", "revision", "directory"))
    uri = "https://huggingface.co/"
    budget = cfg["max_bytes_including_member_index"]
    index = bounded(f"{uri}api/datasets/{repo}/tree/{rev}/{directory}", 65000)
    members = json.loads(index)
    if len(members) != 15 or any(
        v["type"] != "file"
        or PurePosixPath(v["path"]).parent.as_posix() != directory
        or not v["path"].endswith(".mp4")
        for v in members
    ):
        raise ValueError("Unexpected supplemental movie roster")
    total = len(index) + sum(v["size"] for v in members)
    if total > budget:
        raise ValueError("Roster exceeds remaining source budget")
    publish(cache / "index.json", index)

    def movie(v):
        name = PurePosixPath(v["path"]).name
        dest = cache / name
        data = (
            dest.read_bytes()
            if dest.exists()
            else bounded(f"{uri}datasets/{repo}/resolve/{rev}/" + v["path"], v["size"])
        )
        digest = hashlib.sha256(data).hexdigest()
        if len(data) != v["size"] or (
            digest != v["lfs"]["oid"]
            if "lfs" in v
            else hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()
            != v["oid"]
        ):
            raise ValueError("Movie differs from registered release")
        publish(dest, data)
        return name, {
            "file": name,
            "sha256": digest,
            "bytes": len(data),
            "member": v["path"],
        }

    with ThreadPoolExecutor(4) as pool:
        files = dict(pool.map(movie, sorted(members, key=lambda v: v["path"])))
    floor.write_json(
        out,
        {
            "plan_sha256": floor.sha256(PLAN),
            "index_sha256": hashlib.sha256(index).hexdigest(),
            "additional_source_bytes": total,
            "members": files,
        },
    )
    print(len(files), total)


def sheets(cache, source):
    import av
    import numpy as np
    from PIL import Image, ImageDraw

    result = {}
    originals = floor.read(source)["members"]
    per_page = 5
    for begin in range(0, len(originals), per_page):
        canvas = Image.new("RGB", (5 * 204, per_page * 141), "white")
        draw = ImageDraw.Draw(canvas)
        for row, name in enumerate(list(originals)[begin : begin + per_page]):
            p = cache / name
            if floor.sha256(p) != originals[name]["sha256"]:
                raise ValueError("Review file differs")
            with av.open(str(p)) as container:
                stream = container.streams.video[0]
                frames = [(f.pts, f.to_image()) for f in container.decode(stream)]
                rate = stream.average_rate
                time_base = stream.time_base
            stamps = [
                round(1000 * t * time_base) if t is not None else None
                for t, _ in frames
            ]
            increasing = all(
                a is not None and b is not None and a < b
                for a, b in itertools.pairwise(stamps)
            )
            info = {
                "frames": len(frames),
                "dimensions": frames[0][1].size,
                "rate": str(rate),
                "time_base": str(time_base),
                "strict_pts": increasing,
                "start_end_ms": [stamps[0], stamps[-1]],
            }
            result[name] = info
            for c, i in enumerate(
                np.rint(np.linspace(0, len(frames) - 1, 5)).astype(int)
            ):
                im = frames[i][1].copy()
                im.thumbnail((200, 116))
                x, y = c * 204, row * 141
                canvas.paste(im, (x + (200 - im.width) // 2, y))
                draw.text(
                    (x + 2, y + 118),
                    f"{name[:4]}  f{i}/{len(frames) - 1}",
                    fill="black",
                )
        canvas.save(cache / f"review_{begin // per_page + 1}.jpg", quality=93)
    floor.write_json(cache / "clocks.json", result)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("task", choices=("fetch", "sheets"))
    p.add_argument("--cache", type=Path, required=True)
    p.add_argument("--source", type=Path, default=EVIDENCE / "lpcv_sources.json")
    args = p.parse_args()
    if args.task == "fetch":
        if args.source.exists():
            raise FileExistsError(args.source)
        fetch(args.cache, args.source)
    else:
        sheets(args.cache, args.source)
