"""Read complete, verified ZIP members from the public SUMediPose Dataverse record."""

import io
import struct
import time
import zipfile
import zlib
from collections import defaultdict
from itertools import pairwise
from pathlib import Path
from threading import Lock
from urllib.request import Request, urlopen

from confirm_c_sumedipose_pilot import FILE_ID as PILOT_ID
from fetch_c_camera_evidence import publish
from study_c_side_pushups import ROOT, read, sha256

PLAN = ROOT / "configs/c_sumedipose_frontal_confirmation.json"
PILOT = ROOT / "docs/C/evidence/effectiveness/sumedipose_pilot.json"
CATALOG = PILOT.with_name("sumedipose_public_files.json")
CATALOG_SHA = "ab4805cc8d5b88a60fd5bf9b2800cd6d9c9f568e0373be39349d209d03f64ade"


class Source:
    def __init__(self, cache, prior, catalog, fetch):
        self.cache, self.fetch, self.plan = cache, fetch, read(PLAN)
        metadata, checksum = read(catalog), sha256(catalog)
        if (
            checksum == CATALOG_SHA
            and metadata["metadata_source_sha256"] == self.plan["catalog_sha256"]
        ):
            self.catalog = {
                (folder, name): {"id": ident, "filesize": n}
                for folder, name, ident, n, _ in metadata["files"]
            }
        elif checksum == self.plan["catalog_sha256"]:
            entries = metadata["data"]["latestVersion"]["files"]
            self.catalog = {
                (r.get("directoryLabel", ""), r["label"]): r["dataFile"]
                for r in entries
                if not r["restricted"]
            }
        else:
            raise ValueError("Catalog differs from registered SUMediPose release")
        self.sizes = {v["id"]: v["filesize"] for v in self.catalog.values()}
        self.intervals = defaultdict(list)
        self.cache.mkdir(parents=True, exist_ok=True)
        for receipt in read(PILOT)["source_intervals"]:
            a, b = receipt["range_inclusive"]
            file = prior / f"{PILOT_ID}.{a}.{b + 1}.bin"
            if sha256(file) != receipt["sha256"]:
                raise ValueError("Original pilot cache changed")
            self.intervals[PILOT_ID].append((a, b + 1, file))
        if (
            sum(b - a for a, b, _ in self.intervals[PILOT_ID])
            != self.plan["pilot_reuse_bytes"]
        ):
            raise ValueError("Pilot accounting changed")
        self.used = 0
        for f in sorted(self.cache.glob("*.*.*.bin")):
            i, a, b = map(int, f.name.split(".")[:3])
            if not 0 <= a < b <= self.sizes[i] or b - a != f.stat().st_size:
                raise ValueError("Damaged range " + f.name)
            self.used += b - a
            self.intervals[i].append((a, b, f))
        for parts in self.intervals.values():
            parts.sort()
            if any(lo < hi for (_, hi, _), (lo, _, _) in pairwise(parts)):
                raise ValueError("Overlapping cache records")
        self.limit = self.plan["new_public_data_allowance_bytes"]
        self.reserved = 0
        self.lock = Lock()

    def include(self, receipts, folder):
        """Make an earlier, already-accounted acquisition stage available without network I/O."""
        for row in receipts:
            f = folder / row["file"]
            i, a, b = map(int, f.name.split(".")[:3])
            if (
                f.stat().st_size != b - a
                or row["bytes"] != b - a
                or sha256(f) != row["sha256"]
            ):
                raise ValueError("Earlier source interval changed")
            if b - a != sum(y - x for x, y, p, _ in self.pieces(i, a, b) if p is None):
                raise ValueError("Duplicate interval in stage receipts")
            self.intervals[i].append((a, b, f))
            self.used += b - a

    def pieces(self, i, start, stop):
        if not 0 <= start < stop <= self.sizes[i]:
            raise ValueError("Outside registered object")
        cursor = start
        for a, b, path in sorted(self.intervals[i]):
            if a >= stop:
                break
            if b <= cursor:
                continue
            if cursor < a:
                yield cursor, a, None, 0
            left, right = max(a, cursor), min(b, stop)
            yield left, right, path, left - a
            cursor = right
        if cursor < stop:
            yield cursor, stop, None, 0

    def obtain(self, i, a, b):
        count = b - a
        last = None
        for attempt in range(4):
            url = f"https://dataverse.harvard.edu/api/access/datafile/{i}?movesight_range={a}-{b - 1}"
            if attempt:
                url += f"&retry={attempt}"
            req = Request(
                url,
                headers={
                    "Range": f"bytes={a}-{b - 1}",
                    "Accept-Encoding": "identity",
                    "User-Agent": "MoveSight-C-research",
                },
            )
            try:
                with urlopen(req, timeout=35) as res:
                    if (
                        res.status != 206
                        or res.headers.get("Content-Range")
                        != f"bytes {a}-{b - 1}/{self.sizes[i]}"
                    ):
                        raise OSError("Unbounded or wrong source response")
                    data = res.read(count + 1)
                if len(data) != count:
                    raise OSError("Incomplete source response")
                return data
            except OSError as e:
                last = e
                if attempt < 3:
                    time.sleep(0.5 * (attempt + 1))
        raise OSError(
            f"Could not read archive {i}, bytes {a} through {b - 1}"
        ) from last

    def take(self, i, a, b):
        # Concurrent callers request disjoint ZIP members; reserve before starting a transfer.
        with self.lock:
            pieces = list(self.pieces(i, a, b))
            new = sum(right - left for left, right, f, _ in pieces if f is None)
            if new and (not self.fetch or self.used + self.reserved + new > self.limit):
                raise ValueError(
                    f"Missing {new} bytes in archive {i} or acquisition budget exhausted"
                )
            self.reserved += new
        output = []
        pending = new
        try:
            for left, right, f, offset in pieces:
                if f is None:
                    data = self.obtain(i, left, right)
                    f = self.cache / f"{i}.{left}.{right}.bin"
                    publish(f, data)
                    with self.lock:
                        self.intervals[i].append((left, right, f))
                        self.used += right - left
                        self.reserved -= right - left
                        pending -= right - left
                else:
                    with f.open("rb") as stream:
                        stream.seek(offset)
                        data = stream.read(right - left)
                if len(data) != right - left:
                    raise ValueError("Short local range")
                output.append(data)
        finally:
            with self.lock:
                self.reserved -= pending
        return b"".join(output)

    def receipts(self):
        return [
            {"file": f.name, "bytes": f.stat().st_size, "sha256": sha256(f)}
            for f in sorted(self.cache.glob("*.*.*.bin"))
        ]


class Members:
    def __init__(self, source, folder, archive):
        self.source, self.metadata = source, source.catalog[folder, archive]
        self.ident, n = self.metadata["id"], self.metadata["filesize"]
        tail = source.take(self.ident, n - 22, n)
        sig, disk, d0, count0, count, size, at, comment = struct.unpack(
            "<4s4H2IH", tail
        )
        if (sig, disk, d0, count0, at + size, comment) != (
            b"PK\x05\x06",
            0,
            0,
            count,
            n - 22,
            0,
        ):
            raise ValueError("Unsupported ZIP end record")
        table = source.take(self.ident, at, at + size)
        with zipfile.ZipFile(io.BytesIO(table + tail)) as z:
            ordered = sorted(z.infolist(), key=lambda v: v.header_offset)
        ends = [at + x.header_offset for x in ordered[1:]] + [at]
        self.members = {
            x.filename: (at + x.header_offset, end, x)
            for x, end in zip(ordered, ends, strict=True)
        }
        if len(self.members) != count:
            raise ValueError("Duplicate source member")

    def read(self, name):
        lo, hi, info = self.members[name]
        if hi - lo - info.compress_size > 65536 or hi <= lo + info.compress_size:
            raise ValueError("Unexpected local member extents")
        raw = self.source.take(self.ident, lo, hi)
        sig, _, flags, method, _, _, crc, packed, size, n, extra = struct.unpack_from(
            "<IHHHHHIIIHH", raw
        )
        if (
            sig != 0x04034B50
            or flags & 1
            or not (
                flags & 8
                or (crc, packed, size) == (info.CRC, info.compress_size, info.file_size)
            )
            or raw[30 : 30 + n].decode() != name
        ):
            raise ValueError("Mismatched ZIP local member")
        payload = raw[30 + n + extra : 30 + n + extra + info.compress_size]
        if method not in (0, 8) or method != info.compress_type:
            raise ValueError("Unknown compression")
        data = zlib.decompress(payload, -15) if method == 8 else payload
        if len(data) != info.file_size or zlib.crc32(data) != info.CRC:
            raise ValueError("Source member failed CRC or size")
        return data


def arguments(parser):
    parser.add_argument(
        "--cache", type=Path, default=ROOT / "outputs/c_sumedipose_200m/ranges"
    )
    parser.add_argument(
        "--pilot", type=Path, default=ROOT / "outputs/c_external_200m/sumedipose"
    )
    parser.add_argument(
        "--catalog",
        type=Path,
        default=CATALOG,
    )
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--out", type=Path, required=True)
