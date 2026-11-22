"""Read bounded source intervals from the registered public SUMediPose squat archive."""

import argparse
import io
import json
import struct
import zipfile
import zlib
from hashlib import sha256
from pathlib import Path
from urllib.request import Request, urlopen

import numpy as np
from c_squat_optical_pelvis import pelvis_gaps, signed_evidence
from study_c_frontal_knee_alignment import RULES
from study_c_rotation_order import knee_gap
from study_c_side_pushups import (
    ROOT,
    load_config,
    read,
    write_json,
)
from study_c_side_pushups import (
    sha256 as file_sha256,
)

PLAN = ROOT / "configs/c_sumedipose_public_pilot.json"
ARCHIVE = "S6.zip"
FILE_ID = 10629830
ARCHIVE_SIZE = 20458186
SOURCE = f"https://dataverse.harvard.edu/api/access/datafile/{FILE_ID}"
CATALOG_MD5 = "8ce2edb70134c2bffbd096b9bc65a0c4"
TRIAL = "S6A3D1.json"
PUBLISHED_HZ = (
    60  # Paper section 6: Vicon is interpolated onto the synchronized image timeline.
)


class Ranges:
    def __init__(self, cache, fetch):
        self.path, self.fetch = cache, fetch
        self.limit = read(PLAN)["budget"]["remaining_source_bytes"]
        self.path.mkdir(exist_ok=True, parents=True)

    def parts(self):
        for f in sorted(self.path.glob(f"{FILE_ID}.*.bin")):
            start, stop = map(int, f.name.split(".")[1:3])
            if (
                not 0 <= start < stop <= ARCHIVE_SIZE
                or f.stat().st_size != stop - start
            ):
                raise ValueError("Invalid cached source interval")
            yield start, stop, f

    def used(self):
        return sum(b - a for a, b, _ in self.parts())

    def chunk(self, start, stop):
        """Read [start, stop); reuse contained intervals and forbid unaccounted overlap."""
        if not 0 <= start < stop <= ARCHIVE_SIZE:
            raise ValueError("Source range outside the optical archive")
        for a, b, file in self.parts():
            if a <= start and stop <= b:
                with file.open("rb") as src:
                    src.seek(start - a)
                    return src.read(stop - start)
            if a < stop and start < b:
                raise ValueError(
                    "Partly overlapping request; split it at an existing endpoint"
                )
        size = stop - start
        if not self.fetch or self.used() + size > self.limit:
            raise ValueError(
                f"Missing cached interval [{start}, {stop}) or source allowance exceeded"
            )
        # The proxy may return the same cached ranged response to two different requests.
        # Include the interval in the query and independently verify the actual bytes' extent.
        req = Request(
            f"{SOURCE}?movesight_range={start}-{stop - 1}",
            headers={
                "Range": f"bytes={start}-{stop - 1}",
                "Accept-Encoding": "identity",
                "User-Agent": "MoveSight-research",
            },
        )
        with urlopen(req, timeout=30) as result:
            if (
                result.status != 206
                or result.headers.get("Content-Range")
                != f"bytes {start}-{stop - 1}/{ARCHIVE_SIZE}"
            ):
                raise OSError(
                    f"Public archive did not return the exact range: {result.status}"
                )
            raw = result.read(size + 1)
        if len(raw) != size:
            raise OSError("Truncated or oversized archive interval")
        file = self.path / f"{FILE_ID}.{start}.{stop}.bin"
        with file.open("xb") as out:
            out.write(raw)
        return raw

    def receipts(self):
        return [
            {
                "range_inclusive": [a, b - 1],
                "bytes": b - a,
                "sha256": sha256(p.read_bytes()).hexdigest(),
            }
            for a, b, p in self.parts()
        ]


def central_directory(ranges):
    tail = ranges.chunk(ARCHIVE_SIZE - 22, ARCHIVE_SIZE)
    signature, disk, start_disk, local_count, count, length, offset, comment = (
        struct.unpack("<4s4H2IH", tail)
    )
    if (signature, disk, start_disk, local_count, offset + length, comment) != (
        b"PK\x05\x06",
        0,
        0,
        count,
        ARCHIVE_SIZE - 22,
        0,
    ):
        raise ValueError("Unexpected published ZIP layout")
    table = ranges.chunk(offset, offset + length)
    with zipfile.ZipFile(io.BytesIO(table + tail)) as source:
        return {
            e.filename: (offset + e.header_offset, e) for e in source.infolist()
        }, length + len(tail)


def member_prefix(ranges, name, entry, start, total):
    head = ranges.chunk(start, start + 4096)
    magic, _, flags, method, _, _, crc, compressed, size, n, extra = struct.unpack_from(
        "<IHHHHHIIIHH", head
    )
    if (magic, flags, method, crc, compressed, size, head[30 : 30 + n].decode()) != (
        0x04034B50,
        0,
        8,
        entry.CRC,
        entry.compress_size,
        entry.file_size,
        name,
    ):
        raise ValueError("ZIP directory and local member headers disagree")
    # Exactly the registered allowance remains after the end record and directory.
    if not 4096 < total <= 30 + n + extra + compressed:
        raise ValueError("Unexpected prefix or directory size for this member")
    part = head + ranges.chunk(start + 4096, start + total)
    decoder = zlib.decompressobj(-15)
    raw = decoder.decompress(part[30 + n + extra :])
    return raw, decoder.eof


def complete_records(data):
    # The published member is a JSON array. Accept only complete, sequential objects.
    text = data.decode("utf-8")
    if not text.startswith("["):
        raise ValueError("Expected a world-coordinate array")
    parser, rows, pos = json.JSONDecoder(), [], 1
    while pos < len(text):
        try:
            row, end = parser.raw_decode(text, pos)
        except json.JSONDecodeError as err:
            if "}" in text[pos:]:
                raise ValueError("Invalid complete optical record") from err
            break
        if (
            row["frame_num"] != len(rows)
            or len(row["point_ids"]) != len(set(row["point_ids"]))
            or len(row["point_ids"]) != len(row["xyz"])
        ):
            raise ValueError("Nonconsecutive or malformed published optical record")
        rows.append(row)
        pos = end
        while pos < len(text) and text[pos].isspace():
            pos += 1
        if pos == len(text) or text[pos] == "]":
            break
        if text[pos] != ",":
            raise ValueError("Missing optical record separator")
        pos += 1
        while pos < len(text) and text[pos].isspace():
            pos += 1
    return rows


def measurements(rows):
    markers = [dict(zip(r["point_ids"], r["xyz"], strict=True)) for r in rows]

    def group(names):
        points = np.array(
            [[r.get(n, [np.nan] * 3) for n in names] for r in markers], dtype=float
        )
        points[(points == 0).all(axis=2)] = np.nan
        return points

    joints = group(("LHJC", "RHJC", "LKJC", "RKJC", "LAJC", "RAJC"))
    height = (joints[:, :2, 1] - joints[:, 4:, 1]).mean(axis=1)
    centres = knee_gap(joints)
    pelvis = group(("LASI", "RASI", "LPSI", "RPSI"))
    knees = (group(("LKNE", "RKNE")) + group(("MKNEL", "MKNER"))) / 2
    ankles = (group(("LANK", "RANK")) + group(("LMMED", "RMMED"))) / 2
    anatomical, _ = pelvis_gaps(pelvis, knees, ankles, up=1)
    return height, {
        "published_joint_centres": centres,
        **{k: anatomical[k] for k in ("bell", "harrington")},
    }


def report(ranges, out):
    catalog, directory_bytes = central_directory(ranges)
    start, entry = catalog[TRIAL]
    raw, eof = member_prefix(
        ranges, TRIAL, entry, start, ranges.limit - directory_bytes
    )
    if eof:
        raise ValueError("This pilot is registered as a partial trial")
    rows = complete_records(raw)
    height, series = measurements(rows)
    rules = load_config(RULES).rules
    agreement, _ = signed_evidence(
        np.stack(list(series.values())), 0, PUBLISHED_HZ, rules
    )

    def number(v):
        return round(float(v), 5) if np.isfinite(v) else None

    archive = {}
    for name, (offset, m) in catalog.items():
        if name.startswith("S6A3"):
            archive[name] = {
                "header_offset": offset,
                "compressed": m.compress_size,
                "uncompressed": m.file_size,
                "crc32": f"{m.CRC:08x}",
            }
    payload = {
        "dataset": "SUMediPose v1.0, Stellenbosch University, Harvard Dataverse",
        "dataset_authors": [
            "Chris-Mari Schreuder",
            "Oloff Bergh",
            "Lizé Steyn",
            "Rensu Theart",
        ],
        "doi": "10.7910/DVN/GRRROM",
        "license": "CC BY-NC-SA 4.0",
        "plan_sha256": file_sha256(PLAN),
        "datafile_id": FILE_ID,
        "file_url": SOURCE,
        "archive_bytes": ARCHIVE_SIZE,
        "catalog_archive_md5": CATALOG_MD5,
        "whole_archive_digest_verified": False,
        "member": TRIAL,
        "squat_members": archive,
        "complete_member": False,
        "source_intervals": ranges.receipts(),
        "new_source_bytes": ranges.used(),
        "additional_budget_after_pilot": read(PLAN)["budget"][
            "previous_additional_source_bytes"
        ]
        + ranges.used(),
        "camera_rate_hz_after_alignment": PUBLISHED_HZ,
        "partial_frames": [rows[0]["frame_num"], rows[-1]["frame_num"]],
        "partial_seconds_elapsed": (rows[-1]["frame_num"] - rows[0]["frame_num"])
        / PUBLISHED_HZ,
        "whole_squat_reference": "unknown",
        "complete_squats_scored": 0,
        "rgb_observations": 0,
        "clock_and_scope": "Paper synchronization section: the Vicon recording is interpolated to the 60-Hz camera timeline. The excerpt precedes any complete descent and ascent. A camera time or nominal angle alone does not grant a detector input.",
        "sustained_overlap_in_excerpt": agreement["windows"],
        "hip_above_ankle_height_mm_range": [
            number(np.nanmin(height)),
            number(np.nanmax(height)),
        ],
        "signed_gap_degree_ranges": {
            k: [number(np.nanmin(v)), number(np.nanmax(v))] for k, v in series.items()
        },
        "frames": [
            {
                "frame": r["frame_num"],
                "hip_above_ankle_mm": number(height[i]),
                "right_more_flexed_deg": {k: number(v[i]) for k, v in series.items()},
            }
            for i, r in enumerate(rows)
        ],
    }
    published = ROOT / "docs/C/evidence/effectiveness/sumedipose_pilot.json"
    if (
        published.exists()
        and read(published)["source_intervals"] != payload["source_intervals"]
    ):
        raise ValueError("Range content differs from the archived acquisition receipts")
    write_json(out, payload)
    print(
        "complete optical records",
        len(rows),
        "registered source bytes",
        ranges.used(),
        "gap ranges",
        payload["signed_gap_degree_ranges"],
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cache", type=Path, required=True)
    p.add_argument("--fetch", action="store_true")
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    ranges = Ranges(args.cache, args.fetch)
    if args.out.exists():
        raise FileExistsError(args.out)
    report(ranges, args.out)
