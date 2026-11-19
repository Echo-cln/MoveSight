"""Fetch only the registered REHAB24 camera members or the two QEVD coaching recordings."""

import hashlib
import json
import os
import struct
import zlib
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

from fetch_c_optical_transfer import ROOT, ranged, urls_for

DIRECTORY = ROOT / "data/public/c_camera_followup"
EVIDENCE = ROOT / "docs/C/evidence/camera_followup"
LOCK = EVIDENCE / "sources.json"


def publish(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as out:
        out.write(payload)
    try:
        os.link(out.name, path)
    except FileExistsError:
        if path.read_bytes() != payload:
            raise ValueError("Conflicting cached bytes: " + path.name) from None
    finally:
        Path(out.name).unlink()


def read_member(name, row, source):
    start, end = row["start"], row["end"]
    urls = urls_for(source["record"], source["file"])
    step = 900_000
    chunks = range(start, end + 1, step)

    # Interrupted transfers reuse only the checked range blocks of this member.
    def block(lo):
        hi = min(end, lo + step - 1)
        path = DIRECTORY / "ranges" / f"{lo}-{hi}.bin"
        if not path.exists():
            publish(path, ranged(urls, lo, hi, source["archive_bytes"]))
        data = path.read_bytes()
        if len(data) != hi - lo + 1:
            raise ValueError("Incomplete cached range")
        return data

    with ThreadPoolExecutor(5) as pool:
        packet = b"".join(pool.map(block, chunks))
    sig, _, flags, method, *_, n, extra = struct.unpack_from("<IHHHHHIIIHH", packet)
    if sig != 0x04034B50 or flags & 1 or method != 8 or packet[30 : 30 + n].decode() != name:
        raise ValueError("Unexpected ZIP local header")
    offset = 30 + n + extra
    return zlib.decompress(packet[offset : offset + row["packed"]], -15)


def fetch(kind):
    source = json.loads(LOCK.read_text(encoding="utf8"))[kind]
    if kind == "camera":
        meta = json.loads((ROOT / "configs/c_rehab24_data_lock.json").read_text(encoding="utf8"))[
            "metadata"
        ]
        row = next(item for item in meta if item["path"] == "Segmentation.csv")
        segments = ROOT / "data/public/rehab24" / row["path"]
        if segments.exists():
            data = segments.read_bytes()
        else:
            with urlopen(row["url"], timeout=30) as stream:
                data = stream.read(row["bytes"] + 1)
        if len(data) != row["bytes"] or hashlib.sha256(data).hexdigest() != row["sha256"]:
            raise ValueError("Unexpected source segmentation")
        if not segments.exists():
            publish(segments, data)
    rows = source["members"] if kind == "camera" else source["recordings"]
    for name, row in rows.items():
        filename = Path(name).name if kind == "camera" else name + ".mp4"
        path = DIRECTORY / kind / filename
        if path.is_file():
            data = path.read_bytes()
        elif kind == "camera":
            data = read_member(name, row, source)
        else:
            url = f"https://huggingface.co/datasets/{source['repo']}/resolve/{source['revision']}/{row['path']}"
            with urlopen(url, timeout=30) as stream:
                data = stream.read(row["bytes"] + 1)
        digest = hashlib.sha256(data).hexdigest()
        if (
            len(data) != row["bytes"]
            or ("crc32" in row and f"{zlib.crc32(data):08x}" != row["crc32"])
            or digest != row["sha256"]
        ):
            raise ValueError("Public media mismatch: " + name)
        if not path.is_file():
            publish(path, data)
        print(name, len(data), digest, flush=True)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=("camera", "coach"))
    fetch(parser.parse_args().kind)
