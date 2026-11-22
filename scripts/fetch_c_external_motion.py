"""Read only the registered UCF101 and Capital archive ranges into a bounded local cache."""

import argparse
import io
import re
import struct
import zlib
from pathlib import Path
from urllib.request import Request, urlopen
from zipfile import ZipFile

from fetch_c_camera_evidence import publish
from fetch_c_optical_transfer import urls_for
from study_c_side_camera_squat import EVIDENCE, OLD
from study_c_side_pushups import ROOT, read, sha256, write_json

PLAN = ROOT / "configs/c_external_motion_confirmation.json"
EXTENSION = ROOT / "configs/c_capital_late_windows.json"
OPTICAL = "02_markerbased_data.zip"
PHONE = "03_markerless_data.zip"
CHUNK = 512 * 1024


class CachedRanges(io.RawIOBase):
    """Seekable public archive. A fixed grid accounts for a transferred interval exactly once."""

    def __init__(self, paths, size, cache, cap):
        self.urls, self.size, self.path, self.cap = paths, size, cache, cap
        cache.mkdir(parents=True, exist_ok=True)
        self.position = 0
        self.reused = 0
        self.added = 0
        self.data = None
        self.block_number = None

    def seekable(self):
        return True

    def readable(self):
        return True

    def tell(self):
        return self.position

    def seek(self, offset, whence=0):
        origins = (0, self.position, self.size)
        if whence not in (0, 1, 2):
            raise ValueError("Unknown seek origin")
        pos = offset + origins[whence]
        if pos < 0 or pos > self.size:
            raise OSError("Seek outside the registered archive")
        self.position = pos
        return pos

    def block(self, index):
        if index == self.block_number:
            return self.data
        lo = index * CHUNK
        hi = min(self.size, lo + CHUNK) - 1
        key = self.path / f"{lo}-{hi}.bin"
        count = hi - lo + 1
        if not key.exists():
            used = sum(p.stat().st_size for p in self.path.parent.glob("*/*.bin"))
            if used + count > self.cap:
                raise ValueError("Registered source budget exhausted")
            failures = []
            for base in self.urls:
                url = (
                    base + ("&" if "?" in base else "?") + f"movesight_range={lo}-{hi}"
                )
                try:
                    req = Request(
                        url,
                        headers={
                            "Range": f"bytes={lo}-{hi}",
                            "User-Agent": "MoveSight-C-research",
                            "Accept-Encoding": "identity",
                        },
                    )
                    with urlopen(req, timeout=22) as response:
                        if (
                            response.status != 206
                            or response.headers.get("Content-Range")
                            != f"bytes {lo}-{hi}/{self.size}"
                        ):
                            raise OSError("Archive host did not honor the bounded read")
                        buf = response.read(count + 1)
                        if len(buf) != count:
                            raise OSError("Incomplete range")
                    publish(key, buf)
                    self.added += count
                    break
                except OSError as e:
                    failures.append(str(e))
            else:
                raise OSError(f"Range {lo}-{hi} failed: " + " | ".join(failures))
        else:
            self.reused += count
        data = key.read_bytes()
        if len(data) != count:
            raise ValueError("Truncated cache")
        self.block_number, self.data = index, data
        return data

    def read(self, n=-1):
        end = self.size if n < 0 else min(self.size, self.position + n)
        if end - self.position > 16_000_000:
            raise ValueError("Request exceeds a single bounded read")
        result = []
        while self.position < end:
            block = self.block(self.position // CHUNK)
            offset = self.position % CHUNK
            n = min(end - self.position, len(block) - offset)
            result.append(block[offset : offset + n])
            self.position += n
        return b"".join(result)


def ledger(cache):
    return {
        p.parent.name + "/" + p.name: {"bytes": p.stat().st_size, "sha256": sha256(p)}
        for p in sorted(cache.glob("*/*.bin"))
    }


def ucf(cache, out, groups):
    plan = read(PLAN)
    remote = CachedRanges(
        [plan["ucf_archive"]],
        plan["ucf_archive_bytes"],
        cache / "ranges" / "UCF101",
        plan["ucf_max_bytes"],
    )
    rows = []
    with ZipFile(remote) as z:
        selected = {}
        for info in z.infolist():
            m = re.search(r"(?:^|/)PushUps/v_PushUps_g(\d{2})_c01\.avi$", info.filename)
            if m:
                g = int(m[1])
                if g in selected:
                    raise ValueError("Duplicate group representative")
                selected[g] = info
        if set(selected) != set(range(1, 26)):
            raise ValueError("Archive membership differs from UCF101")
        for g in groups:
            info = selected[g]
            if not 100 <= info.file_size <= 8_000_000:
                raise ValueError("Unexpected clip size")
            path = cache / f"g{g:02d}.avi"
            if not path.exists():
                publish(path, z.read(info))
            data = path.read_bytes()
            if len(data) != info.file_size or zlib.crc32(data) & 0xFFFFFFFF != info.CRC:
                raise ValueError("UCF clip CRC mismatch")
            rows.append(
                {
                    "group": g,
                    "member": info.filename,
                    "bytes": len(data),
                    "sha256": sha256(path),
                    "crc32": f"{info.CRC:08x}",
                }
            )
            print("UCF", g, len(data), flush=True)
    blocks = ledger(cache / "ranges")
    write_json(
        out,
        {
            "source": plan["ucf_source"],
            "archive": plan["ucf_archive"],
            "plan_sha256": sha256(PLAN),
            "members": rows,
            "blocks": blocks,
            "unique_source_bytes": sum(x["bytes"] for x in blocks.values()),
        },
    )


def capital_entries(directory, archive):
    old = read(EVIDENCE / "capital_four.json")["range_ledger"]
    entries = sorted(
        [v for v in old.values() if v["archive"] == archive], key=lambda r: r["first"]
    )
    toc, end = entries[-2:]
    if end["bytes"] != 22 or toc["last"] + 1 != end["first"]:
        raise ValueError("Missing archived ZIP directory")
    original = []
    for r in (toc, end):
        p = directory / "ranges" / f"{archive}-{r['first']}-{r['last']}.bin"
        if sha256(p) != r["sha256"]:
            raise ValueError("Cached directory changed")
        original.append(p.read_bytes())
    with ZipFile(io.BytesIO(b"".join(original))) as z:
        return {
            i.filename: (toc["first"] + i.header_offset, i.compress_size)
            for i in z.infolist()
            if i.compress_type == 8
        }


def compressed_lines(remote, offset, size, name):
    remote.seek(offset)
    header = remote.read(30)
    sig, _, flag, method, *_, n, extra = struct.unpack("<IHHHHHIIIHH", header)
    if sig != 0x04034B50 or flag & 1 or method != 8 or remote.read(n).decode() != name:
        raise ValueError("Member identity changed")
    remote.read(extra)
    inflater = zlib.decompressobj(-15)
    tail = b""
    for start in range(0, size, 64 * 1024):
        part = remote.read(min(64 * 1024, size - start))
        if not part:
            raise ValueError("Incomplete compressed source")
        lines = (tail + inflater.decompress(part)).split(b"\n")
        tail = lines.pop()
        yield from lines
    if tail:
        yield tail
    if not inflater.eof:
        raise ValueError("Truncated compressed member")


def prefix(lines, optical, seconds):
    kept = []
    rate = None
    first = None
    for row in lines:
        cols = row.split(b"\t" if optical else b",")
        key = cols[0].strip()
        if optical and len(kept) == 2:
            rate = float(row.split()[0])
            if rate <= 0 or rate > 1000:
                raise ValueError("Unexpected TRC frame rate")
        # TRC metadata contain numeric fields too; sample rows follow the marker/coordinate headings.
        if key.isdigit() and (not optical or len(kept) >= 5):
            i = int(key)
            if first is None:
                first = i
            if i - first >= (rate if optical else 30) * seconds:
                break
        kept.append(row + b"\n")
    if first is None:
        raise ValueError("Empty source prefix")
    return b"".join(kept)


def capital(directory, cache, out, archive, people, stage=None):
    plan = read(PLAN)
    optical = archive == OPTICAL
    cap, seconds, output_root = (
        plan["capital_max_bytes"],
        plan["capital_seconds"],
        cache,
    )
    if stage:
        limits = read(EXTENSION)
        cap = limits["capital_max_bytes"] - (15_000_000 if optical else 0)
        seconds = limits["stages"][stage]["seconds"]
        output_root = cache / stage
    entries = capital_entries(directory, archive)
    meta = read(OLD / "dual_sources.json")[archive]
    remote = CachedRanges(
        urls_for(19720803, archive),
        meta["bytes"],
        cache / "ranges" / archive,
        cap,
    )
    records = {}
    stopped = None
    for who in people:
        name = (
            f"02_markerbased_data/{who}/Squat.trc"
            if optical
            else f"03_markerless_data/{who}/front/Squat.csv"
        )
        where = output_root / name
        try:
            data = prefix(
                compressed_lines(remote, *entries[name], name), optical, seconds
            )
        except ValueError as exc:
            if str(exc) != "Registered source budget exhausted" or not stage:
                raise
            stopped = who
            break
        publish(where, data)
        records[who] = {
            "member": where.relative_to(cache).as_posix(),
            **({"archive_member": name} if stage else {}),
            "sha256": sha256(where),
            "bytes": len(data),
            "source_header": data.splitlines()[2].decode("utf8", "replace")[:180]
            if optical
            else None,
        }
        print(who, name, len(data), flush=True)
    blocks = ledger(cache / "ranges")
    write_json(
        out,
        {
            "source": plan["capital_source"],
            "plan_sha256": sha256(PLAN),
            **(
                {
                    "stage_sha256": sha256(EXTENSION),
                    "stage": stage,
                    "seconds": seconds,
                    "budget_stopped_at": stopped,
                    "not_acquired": [p for p in people if p not in records],
                }
                if stage
                else {}
            ),
            "members": records,
            "blocks": blocks,
            "unique_source_bytes": sum(x["bytes"] for x in blocks.values()),
        },
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("task", choices=("ucf", "optical", "phones"))
    p.add_argument("--cache", type=Path, required=True)
    p.add_argument("--directory-cache", type=Path)
    p.add_argument("--screen", type=Path)
    p.add_argument("--stage", choices=("late", "additional"))
    p.add_argument("--groups", nargs=2, type=int, default=(1, 8))
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    if a.out.exists():
        raise FileExistsError(a.out)
    if a.task == "ucf":
        first, last = a.groups
        if not 1 <= first <= last <= 25:
            raise ValueError("Unexpected group")
        ucf(a.cache, a.out, range(first, last + 1))
    else:
        people = (
            read(EXTENSION)["stages"][a.stage]["people"]
            if a.stage
            else read(PLAN)["capital_people"]
        )
        if a.task == "phones":
            screen = read(a.screen)
            if (
                screen["plan_sha256"] != sha256(PLAN)
                or not set(screen["take_front"]) <= set(people)
                or screen.get("stage") != a.stage
            ):
                raise ValueError("Unregistered optical selection")
            people = screen["take_front"]
        capital(
            a.directory_cache,
            a.cache,
            a.out,
            OPTICAL if a.task == "optical" else PHONE,
            people,
            a.stage,
        )
