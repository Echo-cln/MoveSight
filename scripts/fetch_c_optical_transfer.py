"""Fetch just the paired UI-PRMD Kinect and optical files for two new people."""

import json
import struct
import zlib
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.error import URLError
from urllib.parse import quote
from urllib.request import Request, urlopen
from zipfile import ZipFile

from fetch_c_symmetry_floor import CACHE, ROOT

PLAN = ROOT / "configs/c_stance_followup_plan.json"
LOCK = ROOT / "docs/C/evidence/stance_followup/squat_sources.json"
ARCHIVES = {
    "correct": ("Segmented Movements", 206962745),
    "incorrect": ("Incorrect Segmented Movements", 213516724),
}


def ranged(urls, start, end, size, *, split=True):
    if not 0 <= start <= end < size or end - start >= 2_000_000:
        raise ValueError("Invalid research byte range")
    errors = []
    for url in urls:
        try:
            req = Request(
                url, headers={"Range": f"bytes={start}-{end}", "User-Agent": "MoveSight-research"}
            )
            with urlopen(req, timeout=18) as stream:
                if (
                    stream.status != 206
                    or stream.headers.get("Content-Range") != f"bytes {start}-{end}/{size}"
                ):
                    raise OSError("Source did not honor the exact range")
                data = stream.read(end - start + 2)
                if len(data) != end - start + 1:
                    raise OSError("Truncated byte range")
                return data
        except (OSError, URLError) as error:
            errors.append(str(error))
    if split and end - start >= 65536:
        mid = (start + end) // 2
        return ranged(urls[::-1], start, mid, size, split=False) + ranged(
            urls, mid + 1, end, size, split=False
        )
    raise OSError(f"Failed source range {start}-{end}: " + " / ".join(errors))


def urls_for(record, name):
    api = f"https://zenodo.org/api/records/{record}/files/{quote(name)}/content"
    direct = f"https://zenodo.org/records/{record}/files/{quote(name)}?download=1"
    return [api + "?download=1", direct, api, direct.split("?")[0]]


def names(form):
    plan = json.loads(PLAN.read_text(encoding="utf8"))["squat"]
    folder = ARCHIVES[form][0]
    suffix = "_inc" if form == "incorrect" else ""
    return [
        f"{folder}/{sensor}/{kind}/m01_{person}_e{n:02}_{kind.lower()}{suffix}.txt"
        for person in plan["new_people"]
        for n in plan["episodes"][form]
        for sensor, kind in (("Kinect", "Angles"), ("Kinect", "Positions"), ("Vicon", "Positions"))
    ]


def discover(form, selected=None):
    folder, size = ARCHIVES[form]
    urls = urls_for(23104965, folder + ".zip")
    # The release uses a conventional single-disk ZIP and no directory comment.
    tail = ranged(urls, size - 22, size - 1, size)
    sig, disk, central_disk, entries_disk, entries, length, start, comment = struct.unpack("<4s4H2IH", tail)
    if (sig, disk, central_disk, entries_disk, comment, start + length) != (
        b"PK\x05\x06",
        0,
        0,
        entries,
        0,
        size - 22,
    ):
        raise ValueError("Unexpected ZIP directory structure")
    directory = ranged(urls, start, start + length - 1, size)
    with ZipFile(BytesIO(directory + tail)) as archive:
        offsets = sorted([i.header_offset + start for i in archive.infolist()] + [start])
        rows = {}
        for name in names(form) if selected is None else selected:
            info = archive.getinfo(name)
            offset = info.header_offset + start
            end = offsets[offsets.index(offset) + 1] - 1
            if (
                info.compress_type != 8
                or not info.compress_size <= end - offset + 1 <= info.compress_size + 4096
            ):
                raise ValueError("Unexpected ZIP compression or extent: " + name)
            rows[name] = {
                "range": [offset, end],
                "bytes": info.file_size,
                "compressed": info.compress_size,
                "crc32": f"{info.CRC:08x}",
            }
    return rows


def obtain(source, form, name, expected):
    folder, size = ARCHIVES[form]
    path = source / name
    if path.is_file():
        data = path.read_bytes()
    else:
        start, end = expected["range"]
        packet = ranged(urls_for(23104965, folder + ".zip"), start, end, size)
        sig, _, flags, method, *_, n, extra = struct.unpack_from("<IHHHHHIIIHH", packet)
        if sig != 0x04034B50 or flags & 1 or method != 8 or packet[30 : 30 + n].decode("utf8") != name:
            raise ValueError("ZIP header mismatch: " + name)
        offset = 30 + n + extra
        data = zlib.decompress(packet[offset : offset + expected["compressed"]], -15)
    digest = sha256(data).hexdigest()
    if (
        len(data) != expected["bytes"]
        or f"{zlib.crc32(data):08x}" != expected["crc32"]
        or digest != expected.get("sha256", digest)
    ):
        raise ValueError("Source checksum mismatch: " + name)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=path.parent, delete=False) as f:
            f.write(data)
        Path(f.name).replace(path)
    return name, dict(expected, sha256=digest)


def fetch(source, lock):
    frozen = json.loads(lock.read_text(encoding="utf8"))
    for form in ARCHIVES:
        entries = frozen["members"][form]
        if set(entries) != set(names(form)) or sum(v["bytes"] for v in entries.values()) > 6_000_000:
            raise ValueError("Source list differs from the planned participants or budget")
        with ThreadPoolExecutor(max_workers=3) as pool:
            pending = [pool.submit(obtain, source, form, name, entry) for name, entry in entries.items()]
            for job in pending:
                job.result()


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=CACHE / "stance_transfer")
    args = parser.parse_args()
    fetch(args.cache, LOCK)
