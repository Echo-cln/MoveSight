"""Retrieve only registered FMS front RGB, timing and skeleton ranges for four subjects."""

import argparse
import re
import struct
from collections import defaultdict
from itertools import pairwise
from pathlib import Path

from fetch_c_fms_keyframes import (
    SIG,
    block,
    digest,
    extract_rar_member,
    header,
    net_bytes,
    obtain,
    vint,
)
from study_c_side_pushups import ROOT, read, write_json

PLAN = ROOT / "configs/c_fms_four_frontal.json"
PEOPLE = ("s37", "s45", "s51", "s60")
SKELETON, CLOCK = 32895113, 32894807
COLOR = {"s37": 33076742, "s45": 33076775, "s51": 33076775, "s60": 33076775}
SIZES = {
    SKELETON: 994977754,
    CLOCK: 4835444,
    33076742: 10011464146,
    33076775: 9967909227,
}
COLOR_FILE = re.compile(
    r"(s\d\d)_m(\d\d)_e(\d+)/front_\1_m\2_\d{14}_e\3_i(\d+)_r(\d+)\.jpg"
)
SKELETON_FILE = re.compile(r"Skeleton data/Front/front_(s\d\d)_m01_(\d{14})_e2\.json")


class Ranges:
    """Reuse old/new ranges, account for overlaps, and check the total before transfer."""

    def __init__(self, cache):
        self.cache = cache
        self.cap = (
            read(PLAN)["total_source_byte_limit"] - read(PLAN)["prior_distinct_bytes"]
        )
        self.paths = defaultdict(dict)
        self.previous = defaultdict(set)
        for ident in SIZES:
            folders = [(cache / "four" / str(ident), False)]
            if ident == SKELETON:
                folders.insert(0, (cache / "skeleton", True))
            for folder, old in folders:
                for p in folder.glob("*.bin"):
                    m = re.fullmatch(r"(\d+)-(\d+)", p.stem)
                    if not m:
                        continue
                    key = tuple(map(int, m.groups()))
                    if key[1] - key[0] + 1 != p.stat().st_size:
                        raise ValueError("Truncated range " + p.name)
                    self.paths[ident][key] = p
                    if old:
                        self.previous[ident].add(key)

    def increment(self):
        return sum(
            net_bytes(entries) - net_bytes(self.previous[i])
            for i, entries in self.paths.items()
        )

    def take(self, ident, a, b):
        if not 0 <= a <= b < SIZES[ident]:
            raise ValueError("Requested interval exceeds archive")
        entries = self.paths[ident]
        cost = net_bytes([*entries, (a, b)]) - net_bytes(entries)
        if self.increment() + cost > self.cap:
            raise ValueError("Cumulative 270 MB source budget exceeded")
        segments = sorted(entries)
        cursor, parts = a, []
        for left, right in segments:
            if left > b or cursor > b:
                break
            if right < cursor:
                continue
            if left > cursor:
                parts.append(self.fresh(ident, cursor, left - 1))
                cursor = left
            stop = min(right, b)
            with entries[left, right].open("rb") as src:
                src.seek(cursor - left)
                parts.append(src.read(stop - cursor + 1))
            cursor = stop + 1
        if cursor <= b:
            parts.append(self.fresh(ident, cursor, b))
        data = b"".join(parts)
        if len(data) != b - a + 1:
            raise ValueError("Range assembly failed")
        return data

    def fresh(self, ident, a, b):
        p = self.cache / "four" / str(ident) / f"{a}-{b}.bin"
        try:
            data = obtain(p, ident, SIZES[ident], (a, b))
        except OSError:
            # A previously cached Figshare redirect can expire. Retry a fresh
            # publisher redirect, accepting just the exact bounded response.
            from time import time_ns
            from urllib.request import Request, urlopen

            last = None
            for host in (
                "ndownloader.figstatic.com",
                "ndownloader.figshare.com",
                "ndownloader.figstatic.com",
                "ndownloader.figshare.com",
            ):
                req = Request(
                    f"https://{host}/files/{ident}?range={a}-{b}&retry={time_ns()}",
                    headers={
                        "Range": f"bytes={a}-{b}",
                        "Accept-Encoding": "identity",
                        "User-Agent": "MoveSight C research",
                    },
                )
                try:
                    with urlopen(req, timeout=35) as response:
                        if (
                            response.status != 206
                            or response.headers.get("Content-Range")
                            != f"bytes {a}-{b}/{SIZES[ident]}"
                        ):
                            raise OSError("Publisher did not return exact byte range")
                        data = response.read(b - a + 2)
                    if len(data) != b - a + 1:
                        raise OSError("Truncated verified range")
                    break
                except OSError as exc:
                    last = exc
            else:
                raise OSError(
                    f"Unable to retrieve verified interval {ident}/{a}-{b}"
                ) from last
            p.write_bytes(data)
        self.paths[ident][a, b] = p
        return data

    def ledger(self):
        return {
            str(i): [
                {"range": list(k), "sha256": digest(p.read_bytes())}
                for k, p in sorted(paths.items())
                if k not in self.previous[i]
            ]
            for i, paths in self.paths.items()
        }


def file_name(h, p):
    f, p = vint(h, p)
    _, p = vint(h, p)  # unpacked size
    _, p = vint(h, p)  # attributes
    p += 4 * bool(f & 2) + 4 * bool(f & 4)
    _, p = vint(h, p)  # compression flags
    _, p = vint(h, p)  # host OS
    n, p = vint(h, p)
    return h[p : p + n].decode("utf8")


def service(ranges, ident):
    h = ranges.take(ident, 0, 511)
    k, _, extra, _, end = header(h, len(SIG))
    if not h.startswith(SIG) or k != 1 or not extra:
        raise ValueError("Expected a RAR5 quick-open archive")
    p = end - extra
    _, p = vint(h, p)
    record, p = vint(h, p)
    flags, p = vint(h, p)
    dist, _ = vint(h, p)
    quick = len(SIG) + dist
    if (record, flags) != (1, 1) or not 0 < quick < SIZES[ident] - 256:
        raise ValueError("Invalid quick-open locator")
    h = ranges.take(ident, quick, quick + 255)
    k, n, _, p, end = header(h)
    if k != 3 or file_name(h, p) != "QO" or quick + end + n > SIZES[ident]:
        raise ValueError("Invalid quick-open footer")
    return quick, quick + end, quick + end + n


def entry(data, p, quick):
    j, end = block(data, p)
    flags, j = vint(data, j)
    back, j = vint(data, j)
    length, j = vint(data, j)
    h = data[j:end]
    if flags or length != len(h) or not 0 < back <= quick:
        raise ValueError("Invalid quick-open record")
    kind, packed, _, start, sz = header(h)
    physical = quick - back
    if sz != len(h) or physical + sz + packed > quick:
        raise ValueError("Original member outside archive")
    if kind != 2:
        return end, None
    name = file_name(h, start)
    return end, {
        "name": name,
        "range": [physical, physical + sz + packed - 1],
        "header_sha256": digest(h),
        "bytes": sz + packed,
    }


def small_index(ranges, ident):
    quick, start, end = service(ranges, ident)
    data = ranges.take(ident, start, end - 1)
    p, output = 0, {}
    while p < len(data):
        p, e = entry(data, p, quick)
        if e is not None:
            if e["name"] in output:
                raise ValueError("Duplicate member in quick-open index")
            output[e["name"]] = e
    return output


def extract(ranges, ident, member, destination):
    a, b = member["range"]
    data = ranges.take(ident, a, b)
    # The shared extraction utility verifies the registered header and the archive CRC.
    # A member assembled from overlapping ranges can be read as a single local input.
    from tempfile import TemporaryDirectory

    with TemporaryDirectory(dir=ranges.cache) as tmp:
        p = Path(tmp) / "member.bin"
        p.write_bytes(data)
        content, packed = extract_rar_member(
            p, ident, SIZES[ident], (a, b), member["header_sha256"], member["name"]
        )
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists() and destination.read_bytes() != content:
        raise ValueError("Conflicting cached member " + destination.name)
    destination.write_bytes(content)
    return {
        "archive": ident,
        **member,
        "packed_sha256": packed,
        "unpacked_sha256": digest(content),
    }


def camera_and_clock(ranges):
    skel = small_index(ranges, SKELETON)
    timing = small_index(ranges, CLOCK)
    rows = []
    for person in PEOPLE:
        matches = [
            e
            for n, e in skel.items()
            if (m := SKELETON_FILE.fullmatch(n)) and m[1] == person
        ]
        if len(matches) != 1:
            raise ValueError("Cannot uniquely identify front episode for " + person)
        r = extract(
            ranges,
            SKELETON,
            matches[0],
            ranges.cache / "four" / "trajectories" / Path(matches[0]["name"]).name,
        )
        n = f"Preprocessing files/frame number correspondence of Front&Side cameras/{person}_m01.csv"
        clock = extract(
            ranges,
            CLOCK,
            timing[n],
            ranges.cache / "four" / "clock" / f"{person}_m01.csv",
        )
        rows.append(
            {"person": person, "front_skeleton": r, "frame_correspondence": clock}
        )
    return rows


class ColorIndex:
    """Seek within the directory by subject, exercise, episode and ordinal, validating each RAR header."""

    def __init__(self, ranges, ident):
        self.ranges, self.ident = ranges, ident
        self.quick, self.start, self.end = service(ranges, ident)
        self.pages = {}
        self.found = {}

    def page(self, page):
        if page in self.pages:
            return self.pages[page]
        size = 32768
        start = self.start + size * page
        stop = min(start + size + 512, self.end)
        data = self.ranges.take(self.ident, start, stop - 1)
        for p in range(min(512, len(data))):
            try:
                _, e = entry(data, p, self.quick)
                if e is not None:
                    break
            except (ValueError, IndexError, struct.error, UnicodeError):
                continue
        else:
            raise ValueError("Couldn't locate a directory record")
        rows = []
        while p < len(data):
            try:
                nxt, e = entry(data, p, self.quick)
            except (ValueError, IndexError, struct.error):
                if stop == self.end or len(data) - p >= 512:
                    raise
                break
            p = nxt
            if e and (m := COLOR_FILE.fullmatch(e["name"])):
                person, motion, episode, ordinal, _ = m.groups()
                key = person, int(motion), int(episode), int(ordinal)
                if key in self.found and self.found[key] != e:
                    raise ValueError("Conflicting directory entry")
                self.found[key] = e
                rows.append(key)
        if rows != sorted(rows) or len(rows) != len(set(rows)):
            raise ValueError("Unordered image directory; use a targeted verified scan")
        self.pages[page] = rows
        return rows

    def get(self, person, ordinal):
        key = person, 1, 2, ordinal
        if person not in PEOPLE or COLOR[person] != self.ident:
            raise ValueError("Outside the four approved participants")
        lo, hi = 0, (self.end - self.start - 1) // 32768
        while lo <= hi and key not in self.found:
            mid = (lo + hi) // 2
            rows = self.page(mid)
            if not rows or key < rows[0]:
                hi = mid - 1
            elif key > rows[-1]:
                lo = mid + 1
            else:
                break
        if key not in self.found:
            raise KeyError(f"Front image absent from quick-open directory: {key}")
        return self.found[key]


def image_selection(ranges, paired):
    catalogs = {i: ColorIndex(ranges, i) for i in sorted(set(COLOR.values()))}
    members = {}
    mandatory, edges = set(), set()
    for row in paired["people"]:
        p = row["person"]
        for j, source_frame in enumerate(row["front_ids"], 1):
            e = catalogs[COLOR[p]].get(p, j)
            match = COLOR_FILE.fullmatch(e["name"])
            if (
                int(match[5]) != source_frame
                or Path(row["front_member"]).stem + "_i" not in e["name"]
            ):
                raise ValueError(
                    "RGB and front skeleton have different take, ordinal or original frame"
                )
            members[p, j] = e
        observed = {k for w in row["tested_side_windows"] for k in w["front_ordinals"]}
        observed.update(row["low_control_ordinals"])
        if row["expert_front_ordinal"] is not None:
            observed.add(row["expert_front_ordinal"])
        mandatory.update((p, j) for j in observed)
        count = row["front_count"]
        edge = (count + 4) // 5
        edges.update(
            (p, j)
            for j in range(1, count + 1)
            if j <= edge or j > count - edge or any(abs(j - k) <= 2 for k in observed)
        )
    # Fix membership independently of how many earlier payload requests succeeded.
    # Only archive-directory bytes and legacy inputs count toward the starting budget.
    metadata = {
        i: {k for k in ranges.paths[i] if k[0] == 0 or k[0] >= catalogs[i].quick}
        for i in catalogs
    }
    prior_media = sum(
        net_bytes(ranges.paths[i]) - net_bytes(keys) for i, keys in metadata.items()
    )

    def cost(keys):
        keys = tuple(keys)
        sums = 0
        for ident in set(COLOR.values()):
            intervals = [
                tuple(members[k]["range"]) for k in keys if COLOR[k[0]] == ident
            ]
            sums += net_bytes([*metadata[ident], *intervals]) - net_bytes(
                metadata[ident]
            )
        return sums

    remaining = ranges.cap - ranges.increment() + prior_media
    if cost(members) <= remaining:
        return members, {k: "complete_episode" for k in members}
    if cost(mandatory) > remaining:
        raise ValueError("Registered paired windows exceed remaining download budget")
    selected = dict.fromkeys(sorted(mandatory), "matched_window_or_control")
    counts = {p: sum(k[0] == p for k in members) for p in PEOPLE}
    for j in range(1, max(counts.values()) + 1):
        for p in PEOPLE:
            k = p, j
            if k in edges and k not in selected and cost([*selected, k]) <= remaining:
                selected[k] = "standing_or_filter_support"
    for p in sorted(
        PEOPLE,
        key=lambda p: cost(k for k in members if k[0] == p and k not in selected),
    ):
        keys = [k for k in members if k[0] == p and k not in selected]
        if keys and cost([*selected, *keys]) <= remaining:
            selected.update(dict.fromkeys(keys, "complete_episode"))
    # Extend the remaining partial stream only to the frozen 75% / 100 ms support
    # requirements. Use the largest temporal hole and original clock, never predictions.
    for r in paired["people"]:
        p = r["person"]
        times = r["front_times_usec"]
        while True:
            ords = [j for j in range(1, len(times) + 1) if (p, j) in selected]
            a, b = max(
                pairwise(ords), key=lambda pair: times[pair[1] - 1] - times[pair[0] - 1]
            )
            if (
                len(ords) >= 0.75 * len(times)
                and round(times[b - 1] / 1000) - round(times[a - 1] / 1000) <= 100
            ):
                break
            if b - a < 2:
                break
            j = min(
                range(a + 1, b),
                key=lambda x: abs(2 * times[x - 1] - times[a - 1] - times[b - 1]),
            )
            if cost([*selected, (p, j)]) > remaining:
                break
            selected[p, j] = "minimum_clock_coverage"
    return members, selected


def fetch_images(ranges, paired_path):
    from concurrent.futures import ThreadPoolExecutor
    from copy import copy
    from io import BytesIO

    from PIL import Image

    people = read(paired_path)
    if people["plan_sha256"] != digest(PLAN.read_bytes()) or [
        r["person"] for r in people["people"]
    ] != list(PEOPLE):
        raise ValueError("Foreign acquisition population")
    members, selected = image_selection(ranges, people)
    # Merge only exactly adjacent approved image members, bounded to 1.5 MB per request.
    chunks = []
    for p, j in sorted(selected):
        a, b = members[p, j]["range"]
        if (
            chunks
            and chunks[-1][0] == p
            and chunks[-1][2] + 1 == a
            and b + 1 - chunks[-1][1] <= 1500000
        ):
            chunks[-1] = (p, chunks[-1][1], b)
        else:
            chunks.append((p, a, b))
    added = sum(
        net_bytes([*ranges.paths[i], *((a, b) for p, a, b in chunks if COLOR[p] == i)])
        - net_bytes(ranges.paths[i])
        for i in set(COLOR.values())
    )
    if ranges.increment() + added > ranges.cap:
        raise ValueError("Preflight bulk acquisition exceeds cumulative budget")
    print(
        "Selected",
        len(selected),
        "frames, additional unique payload bytes",
        added,
        flush=True,
    )

    # Each worker uses private state. Each requested interval is disjoint, and all
    # were counted together before dispatch. A retry reuses completed blocks.
    def fetch_chunk(piece):
        p, a, b = piece
        private = copy(ranges)
        private.paths = defaultdict(dict, {i: dict(v) for i, v in ranges.paths.items()})
        private.take(COLOR[p], a, b)
        return p, a, b

    with ThreadPoolExecutor(4) as workers:
        for p, a, b in workers.map(fetch_chunk, chunks):
            print(p, a, b, flush=True)
    ranges = Ranges(ranges.cache)
    result = []
    for (p, j), purpose in sorted(selected.items()):
        m = members[p, j]
        dest = ranges.cache / "four" / "images" / Path(m["name"]).name
        rec = extract(ranges, COLOR[p], m, dest)
        with Image.open(BytesIO(dest.read_bytes())) as im:
            if im.size != (1920, 1080) or im.format != "JPEG":
                raise ValueError("Unexpected front source image")
        result.append(
            {
                "person": p,
                "ordinal": j,
                "original_frame": int(COLOR_FILE.fullmatch(m["name"])[5]),
                "purpose": purpose,
                **rec,
            }
        )
    return {
        "plan_sha256": digest(PLAN.read_bytes()),
        "native_sha256": digest(paired_path.read_bytes()),
        "selected": result,
        "range_ledger": ranges.ledger(),
        "new_source_bytes": ranges.increment(),
        "all_studies_bytes": read(PLAN)["prior_distinct_bytes"] + ranges.increment(),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("clock", "rgb"))
    parser.add_argument("--paired", type=Path)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        raise FileExistsError(args.out)
    ranges = Ranges(args.cache)
    if args.stage == "rgb":
        if args.paired is None:
            parser.error("--paired is required for RGB acquisition")
        write_json(args.out, fetch_images(ranges, args.paired))
    else:
        for archive in set(COLOR.values()):
            if not ranges.take(archive, 0, 511).startswith(SIG):
                raise ValueError("Front colour archive format changed")
        rows = camera_and_clock(ranges)
        ledger = ranges.ledger()
        for archive in set(COLOR.values()):
            ledger[str(archive)] = [
                r for r in ledger[str(archive)] if r["range"] == [0, 511]
            ]
        clock_bytes = sum(
            net_bytes(r["range"] for r in entries) for entries in ledger.values()
        )
        write_json(
            args.out,
            {
                "people": rows,
                "new_source_bytes": clock_bytes,
                "range_ledger": ledger,
                "plan_sha256": digest(PLAN.read_bytes()),
            },
        )
        print(
            [(r["person"], r["front_skeleton"]["name"]) for r in rows],
            clock_bytes,
        )
