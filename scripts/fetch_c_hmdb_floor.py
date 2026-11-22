"""Fetch the registered HMDB source representatives and build original-frame review sheets."""

import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path, PurePosixPath
from urllib.parse import quote
from urllib.request import Request, urlopen

from fetch_c_camera_evidence import publish
from study_c_side_pushups import ROOT, decoded_frames, read, sha256, write_json

PLAN = ROOT / "configs/c_hmdb_floor_confirmation.json"


def fetch(cache, out):
    plan = read(PLAN)
    base = "https://huggingface.co/"
    repo, rev = plan["mirror"], plan["revision"]
    api = (
        base
        + "api/datasets/"
        + repo
        + "/tree/"
        + rev
        + "/"
        + plan["directory"]
        + "?limit=200"
    )
    with urlopen(
        Request(api, headers={"Accept-Encoding": "identity"}), timeout=20
    ) as f:
        payload = f.read(250001)
    if len(payload) > 250000:
        raise ValueError("Unexpectedly large clip index")
    publish(cache / "index.json", payload)
    groups = defaultdict(list)
    for record in json.loads(payload):
        name = PurePosixPath(record["path"])
        source, sep, _ = name.stem.rpartition("_pushup_")
        if (
            not sep
            or name.suffix != ".avi"
            or name.parent.as_posix() != plan["directory"]
        ):
            raise ValueError("Unexpected HMDB member")
        groups[source].append(record)
    if len(groups) != 29 or sum(map(len, groups.values())) != 103:
        raise ValueError("Movie roster changed")
    results = {}
    used = len(payload)
    for j, (source, entries) in enumerate(sorted(groups.items()), 1):
        entries = sorted(entries, key=lambda r: r["path"])
        chosen = entries[len(entries) // 2]
        alias = f"h{j:02}"
        path = cache / (alias + ".avi")
        size = chosen["size"]
        if not 0 < size <= 4_000_000 or used + size > plan["budget"]:
            raise ValueError("Unexpected member size or source budget")
        if not path.exists():
            url = (
                base
                + "datasets/"
                + repo
                + "/resolve/"
                + rev
                + "/"
                + quote(chosen["path"])
            )
            with urlopen(
                Request(url, headers={"Accept-Encoding": "identity"}), timeout=20
            ) as f:
                data = f.read(size + 1)
            if len(data) != size:
                raise ValueError("Incomplete video")
            publish(path, data)
        data = path.read_bytes()
        digest = sha256(path)
        if "lfs" in chosen:
            if digest != chosen["lfs"]["oid"]:
                raise ValueError("LFS checksum mismatch")
        elif (
            hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()
            != chosen["oid"]
        ):
            raise ValueError("Git blob checksum mismatch")
        used += len(data)
        results[alias] = dict(
            member=chosen["path"],
            sha256=digest,
            bytes=size,
            source_prefix=source,
            other_members=len(entries) - 1,
        )
        print(alias, size, flush=True)
    write_json(
        out,
        dict(
            plan_sha256=sha256(PLAN),
            members=results,
            index_sha256=sha256(cache / "index.json"),
            index_bytes=len(payload),
            source_bytes_including_index=used,
        ),
    )


def sheets(cache, manifest):
    from PIL import Image, ImageDraw

    dest = cache / "sheets"
    dest.mkdir(exist_ok=True)
    entries = list(read(manifest)["members"].items())
    for offset in range(0, len(entries), 6):
        chunk = entries[offset : offset + 6]
        panel = Image.new("RGB", (5 * 196, len(chunk) * 161), "white")
        for row, (alias, r) in enumerate(chunk):
            path = cache / (alias + ".avi")
            if sha256(path) != r["sha256"]:
                raise ValueError("Reviewed video changed")
            seq = list(decoded_frames(path))
            indices = [round((len(seq) - 1) * p / 4) for p in range(5)]

            def put(canvas, x, y, n, w, h):
                im = seq[n][2].copy()
                im.thumbnail((w, h))
                canvas.paste(im, (x, y))
                ImageDraw.Draw(canvas).text(
                    (x + 4, y + h), f"{alias} | {n}", fill="black"
                )

            for col, n in enumerate(indices):
                put(panel, col * 196, row * 161, n, 196, 144)
            steps = sorted(set(range(0, len(seq), 3)) | {len(seq) - 1})
            for a in range(0, len(steps), 36):
                part = steps[a : a + 36]
                img = Image.new("RGB", (6 * 177, ((len(part) + 5) // 6) * 149), "white")
                for j, n in enumerate(part):
                    put(img, j % 6 * 177, j // 6 * 149, n, 177, 132)
                img.save(dest / f"{alias}_{a}.jpg", quality=91)
        panel.save(dest / f"central_{offset}.jpg", quality=91)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("task", choices=("fetch", "sheets"))
    p.add_argument("--cache", type=Path, required=True)
    p.add_argument("--manifest", type=Path, required=True)
    args = p.parse_args()
    if args.task == "fetch":
        if args.manifest.exists():
            raise FileExistsError(args.manifest)
        fetch(args.cache, args.manifest)
    else:
        sheets(args.cache, args.manifest)
