"""Fetch only 30-second leading TRC/CSV intervals from six registered public ZIP members."""

import hashlib
import json
import struct
import zlib
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor

from fetch_c_camera_evidence import EVIDENCE, publish
from fetch_c_optical_transfer import ROOT, ranged, urls_for

CACHE = ROOT / "data/public/c_camera_followup/dual"
MANIFEST = EVIDENCE / "dual_sources.json"
HASHES = EVIDENCE / "dual_prefixes.json"
RECORD = 19720803


def fetch_prefix(job, *, seconds=30, cache=CACHE):
    archive, member, size, info = job
    urls = urls_for(RECORD, archive)
    is_trc = member.endswith(".trc")
    path = cache / member
    if path.exists():
        data = path.read_bytes()
    else:
        start, stop = info["start"], info["end"]
        decoder = zlib.decompressobj(-15)
        kept = []
        pending = b""
        complete = False
        for lo in range(start, stop + 1, 524288):
            block = ranged(urls, lo, min(stop, lo + 524287), size)
            if lo == start:
                sig, _, flags, method, *_, n, extra = struct.unpack_from("<IHHHHHIIIHH", block)
                if sig != 0x04034B50 or flags & 1 or method != 8 or block[30 : 30 + n].decode() != member:
                    raise ValueError("Unexpected member: " + member)
                block = block[30 + n + extra :]
            lines = (pending + decoder.decompress(block)).split(b"\n")
            pending = lines.pop()
            for line in lines:
                first = line.split(b"\t" if is_trc else b",", 1)[0].strip()
                # The TRC data-rate line starts with 120 and is retained as part of the header.
                if first.isdigit() and int(first) >= (120 * seconds + 1 if is_trc else 30 * seconds):
                    complete = True
                    break
                kept.append(line + b"\n")
            if complete:
                break
            if sum(map(len, kept)) > 6_000_000:
                raise ValueError("Source window exceeds its small fixed budget")
        if not complete:
            raise ValueError("Short source prefix: " + member)
        data = b"".join(kept)
        publish(path, data)
    return member, {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def acquire(discover=False):
    lock = json.loads(MANIFEST.read_text(encoding="utf8"))
    jobs = [
        (archive, member, row["bytes"], info)
        for archive, row in lock.items()
        for member, info in row["members"].items()
    ]
    with ThreadPoolExecutor(3) as pool:
        records = dict(pool.map(fetch_prefix, jobs))
    if sum(v["bytes"] for v in records.values()) > 19_000_000:
        raise ValueError("Combined source prefixes exceed the declared limit")
    if discover:
        if HASHES.exists():
            raise FileExistsError(HASHES)
        HASHES.write_text(json.dumps(records, indent=2, sort_keys=True) + "\n", encoding="utf8")
    elif records != json.loads(HASHES.read_text(encoding="utf8")):
        raise ValueError("Source prefixes changed")
    print(sum(v["bytes"] for v in records.values()), flush=True)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--discover", action="store_true", help="Record initial content hashes")
    acquire(p.parse_args().discover)
