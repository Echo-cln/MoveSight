"""Retrieve the expert's m01 records and selected JPG members from Xing et al.'s Figshare release."""

import argparse
import hashlib
import json
import re
import shutil
import struct
import subprocess
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import Request, urlopen

from report_c_effectiveness import ROOT
from study_c_side_pushups import write_json

PLAN = ROOT / "configs/c_fms_expert_depth.json"
SIZE = 203501870
KEYFRAMES = 51395039
BUDGET = 4 * 1024 * 1024
FILES = {
    "FMSRules.json": (
        51395027,
        21774,
        "599e52f695f7a82018f397dde9ccd89aa822acac7baad018fd070a634d1ef189",
    ),
    "FMS-FineGrainedLabelInfo.rar": (
        51395042,
        689574,
        "be11011ad39bb8a36e65deb9d7a4c9e76ccefe36af4957b6f8140ca081e38f0b",
    ),
}
SIG = b"Rar!\x1a\x07\x01\x00"
EPISODE = re.compile(r"side_(s\d{2})_m01_(\d{14})_e(\d+)_i(\d+)_r(\d+)\.jpg")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def obtain(cache, file_id, size, bounds=None):
    """Refuse archive-wide responses to a request for a small, inclusive byte interval."""
    start, end = bounds or (0, size - 1)
    length = end - start + 1
    if bounds and not 0 <= start <= end < size:
        raise ValueError("Range outside the released archive")
    if cache.is_file():
        data = cache.read_bytes()
        if len(data) != length:
            raise ValueError("Truncated cached Figshare range")
        return data
    cache.parent.mkdir(exist_ok=True, parents=True)
    last = None
    for attempt in range(2):
        for host in ("ndownloader.figstatic.com", "ndownloader.figshare.com"):
            u = f"https://{host}/files/{file_id}?movesight={start}-{end}-{attempt}"
            headers = {
                "User-Agent": "MoveSight C research",
                "Accept-Encoding": "identity",
            }
            if bounds:
                headers["Range"] = f"bytes={start}-{end}"
            try:
                with urlopen(Request(u, headers=headers), timeout=18) as response:
                    if bounds and (
                        response.status != 206
                        or response.headers.get("Content-Range")
                        != f"bytes {start}-{end}/{size}"
                    ):
                        raise OSError("Server did not honor the exact archive range")
                    data = response.read(length + 1)
                if len(data) != length:
                    raise OSError("Incorrect response length")
            except OSError as exc:
                last = exc
                continue
            cache.write_bytes(data)
            return data
    raise OSError(
        f"Failed to retrieve Figshare {file_id} bytes {start}-{end}"
    ) from last


def tar_output(archive, pattern):
    binary = shutil.which("bsdtar") or shutil.which("tar")
    if not binary:
        raise RuntimeError(
            "bsdtar with RAR5 support is needed for the publisher archives"
        )
    return subprocess.run(
        [binary, "-xOf", str(archive), pattern],
        capture_output=True,
        check=True,
    ).stdout


def inventory(cache):
    for name, (ident, size, expected) in FILES.items():
        raw = obtain(cache / name, ident, size)
        if digest(raw) != expected:
            raise ValueError("Publisher annotation changed: " + name)
    rules = json.loads((cache / "FMSRules.json").read_bytes())["m01"]
    if rules["view"] != "side" or rules["rules"]["r02"]["ruleOptions"] != [
        "Higher",
        "Equal",
        "Lower",
    ]:
        raise ValueError("Unexpected expert rubric")
    raw = tar_output(
        cache / "FMS-FineGrainedLabelInfo.rar", "FMS-FineGrainedLabelInfo/m01/*.json"
    ).decode("utf-8-sig")
    decoder = json.JSONDecoder()
    items = {}
    cursor = 0
    while cursor < len(raw):
        if raw[cursor].isspace():
            cursor += 1
            continue
        rec, cursor = decoder.raw_decode(raw, cursor)
        name = rec["picName"]
        m = EPISODE.fullmatch(name)
        item = rec["ruleResults"].get("r02", {})
        if not m or name in items or item.get("ruleName") != "Hip height":
            raise ValueError("Unknown, missing or repeated m01 item")
        ans = item.get("ruleAnswer")
        truth = {"Higher": "fail", "Equal": "pass", "Lower": "pass"}.get(ans, "unknown")
        items[name] = {
            "person": m[1],
            "episode": int(m[3]),
            "image": name,
            "source_frame_indices": [int(m[4]), int(m[5])],
            "expert_hip_height": ans,
            "reference": truth,
        }
    if not items:
        raise ValueError("No expert records")
    return items


def vint(data, pos):
    value = 0
    for shift in range(0, 70, 7):
        byte = data[pos]
        pos += 1
        value |= (byte & 127) << shift
        if byte < 128:
            return value, pos
    raise ValueError("Invalid RAR5 integer")


def block(data, pos=0):
    """Read an integrity-checked RAR5 header (or quick-open record) with its exact length."""
    crc = struct.unpack_from("<I", data, pos)[0]
    size, p = vint(data, pos + 4)
    end = p + size
    if end > len(data) or zlib.crc32(data[pos + 4 : end]) != crc:
        raise ValueError("Changed RAR5 header CRC")
    return p, end


def header(data, pos=0):
    p, end = block(data, pos)
    kind, p = vint(data, p)
    flags, p = vint(data, p)
    extra, p = vint(data, p) if flags & 1 else (0, p)
    packed, p = vint(data, p) if flags & 2 else (0, p)
    return kind, packed, extra, p, end


def archive_index(
    cache,
    filename_pattern=rb"FMS-Keyframes/m01/(side_s\d{2}_m01_\d{14}_e\d+_i\d+_r\d+\.jpg)",
):
    def take(a, b):
        return obtain(cache / "ranges" / f"{a}-{b}.bin", KEYFRAMES, SIZE, (a, b))

    head = take(0, 511)
    kind, _, extra, _, end = header(head, len(SIG))
    if not head.startswith(SIG) or kind != 1 or not extra:
        raise ValueError("Expected unlocked RAR5 main header")
    p = end - extra
    _, p = vint(head, p)
    record, p = vint(head, p)
    flags, p = vint(head, p)
    offset, _ = vint(head, p)
    quick = len(SIG) + offset
    if record != 1 or flags != 1 or not 1 <= SIZE - quick <= 400000:
        raise ValueError("Unexpected Figshare quick-open locator")
    tail = take(quick, SIZE - 1)
    kind, packed, _, _, pos = header(tail)
    end = pos + packed
    if kind != 3 or end > len(tail):
        raise ValueError("Invalid quick-open service block")
    result = {}
    while pos < end:
        p, nxt = block(tail, pos)
        flags, p = vint(tail, p)
        distance, p = vint(tail, p)
        length, p = vint(tail, p)
        data = tail[p:nxt]
        if flags or len(data) != length:
            raise ValueError("Unsupported quick-open record")
        kind, nbytes, _, _, nheader = header(data)
        if kind == 2:
            m = re.search(filename_pattern, data)
            if m:
                start = quick - distance
                name = m[1].decode("ascii")
                if name in result or not 0 <= start < start + nheader + nbytes <= quick:
                    raise ValueError("Duplicate or invalid JPG range")
                result[name] = (start, start + nheader + nbytes - 1, data[:nheader])
        pos = nxt
    ranges = {(0, 511): digest(head), (quick, SIZE - 1): digest(tail)}
    return result, ranges


def minimal_block(contents):
    if len(contents) >= 128:
        raise ValueError("Only a short, standard main/end header is needed")
    payload = bytes([len(contents)]) + contents
    return struct.pack("<I", zlib.crc32(payload)) + payload


def net_bytes(ranges):
    stop = -1
    length = 0
    for a, b in sorted(ranges):
        length += max(0, b - max(a, stop + 1) + 1)
        stop = max(stop, b)
    return length


def extract_rar_member(path, file_id, archive_size, bounds, header_sha, member_name):
    data = obtain(path, file_id, archive_size, tuple(bounds))
    kind, packed, _, _, used = header(data)
    if kind != 2 or used + packed != len(data) or digest(data[:used]) != header_sha:
        raise ValueError("Original member differs from the quick-open header")
    small = (
        SIG + minimal_block(bytes([1, 0, 0])) + data + minimal_block(bytes([5, 4, 0]))
    )
    # The RAR5 reader seeks during decompression, including on Windows.
    with TemporaryDirectory() as tmp:
        archive = Path(tmp) / "selected.rar"
        archive.write_bytes(small)
        return tar_output(archive, member_name), digest(data)


def fetch(cache, out, initial=None):
    if out.exists():
        raise FileExistsError(out)
    annotations = inventory(cache)
    members, ranges = archive_index(cache)
    wanted = {}
    for name, r in sorted(annotations.items()):
        # First published episode of this person, independent of the expert's judgment.
        if (
            r["person"] not in wanted
            or r["episode"] < annotations[wanted[r["person"]]]["episode"]
        ):
            wanted[r["person"]] = name
    basics = sum(t[1] for t in FILES.values())
    plan = PLAN
    base_ranges = {}
    first_digest = None
    if initial is not None:
        first_data = initial.read_bytes()
        first = json.loads(first_data)
        first_digest = digest(first_data)
        if first["plan_sha256"] != digest(PLAN.read_bytes()) or first[
            "expert_inventory"
        ] != list(annotations.values()):
            raise ValueError("Initial FMS population changed")
        wanted = {
            r["person"]: r["image"]
            for r in first["first_episode_per_person"]
            if r["status"] == "study_byte_cap"
        }
        base_ranges = {
            tuple(map(int, k.split("-"))): v for k, v in first["range_sha256"].items()
        }
        if (
            len(wanted) != 20
            or sum(members[n][1] - members[n][0] + 1 for n in wanted.values())
            != 2232346
        ):
            raise ValueError("Unexpected independent confirmation members")
        plan = ROOT / "configs/c_fms_depth_confirmation.json"
    records = []
    selected = []
    cap_reached = False
    for person, name in sorted(wanted.items()):
        row = {"person": person, "image": name}
        records.append(row)
        if name not in members:
            row["status"] = "not_in_publisher_index"
            continue
        start, end, hdr = members[name]
        within = (
            basics + net_bytes([*ranges, (start, end)]) <= BUDGET
            if initial is None
            else (
                net_bytes([*base_ranges, *ranges, (start, end)])
                - net_bytes(base_ranges)
                <= 2300000
            )
        )
        if cap_reached or not within:
            cap_reached = True
            row["status"] = "study_byte_cap"
            continue
        ranges[start, end] = None
        selected.append((row, start, end, hdr))

    def extract(entry):
        row, start, end, hdr = entry
        jpg, packed_sha = extract_rar_member(
            cache / "ranges" / f"{start}-{end}.bin",
            KEYFRAMES,
            SIZE,
            (start, end),
            digest(hdr),
            "FMS-Keyframes/m01/" + row["image"],
        )
        if not jpg.startswith(b"\xff\xd8") or not jpg.endswith(b"\xff\xd9"):
            raise ValueError("Expected a complete JPG")
        path = cache / "images" / row["image"]
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(jpg)
        return (start, end), packed_sha, digest(jpg)

    with ThreadPoolExecutor(3) as pool:
        for (row, _, _, _), (bounds, hsh, jpgsha) in zip(
            selected, pool.map(extract, selected), strict=True
        ):
            ranges[bounds] = hsh
            row.update(status="paired", image_sha256=jpgsha, byte_range=list(bounds))
    write_json(
        out,
        {
            "source_articles": [28102889, 28102907, 28102904],
            "plan_sha256": digest(plan.read_bytes()),
            "source_files": {
                n: {"id": i, "bytes": size, "sha256": h}
                for n, (i, size, h) in FILES.items()
            },
            "keyframe_file_id": KEYFRAMES,
            "keyframe_archive_bytes": SIZE,
            "registered_net_bytes": basics + net_bytes(ranges),
            "range_sha256": {f"{a}-{b}": v for (a, b), v in ranges.items()},
            **(
                {
                    "initial_index_sha256": first_digest,
                    "net_new_bytes": net_bytes([*base_ranges, *ranges])
                    - net_bytes(base_ranges),
                    "both_studies_distinct_bytes": basics
                    + net_bytes([*base_ranges, *ranges]),
                }
                if initial is not None
                else {}
            ),
            "expert_inventory": list(annotations.values()),
            "first_episode_per_person": records,
        },
    )
    print(
        len(annotations),
        len(wanted),
        len(selected),
        basics + net_bytes(ranges),
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--after",
        type=Path,
        help="Initial index of 25 people; fetch its 20 unpaired people only",
    )
    args = parser.parse_args()
    fetch(args.cache, args.out, args.after)
