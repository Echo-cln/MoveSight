"""Fetch selected public recording members without downloading either complete archive."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
from urllib.parse import urlsplit
import zipfile
import zlib

from review_c_source_windows import CurlZip

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "data/public/c_symmetry_floor"
MENDELEY = ("https://data.mendeley.com/public-files/datasets/kgbb3yn47p/files/"
            "a31fa913-6f29-4c31-b1a6-414a718eebf4/file_downloaded")
ZENODO = "https://zenodo.org/api/records/13305826/files/"
RECORDINGS = ("PM_008", "PM_022", "PM_029", "PM_038")
REMAINING = ("PM_043", "PM_105", "PM_113", "PM_118")


def object_url():
    p = subprocess.run(["curl", "--silent", "--show-error", "--fail", "--retry", "2", "--connect-timeout", "7",
                        "--max-time", "20", "--max-filesize", "32768", "--dump-header", "-", "--output", os.devnull,
                        MENDELEY], capture_output=True, check=True)
    urls = re.findall(r"(?im)^location:\s*(https://[^\r\n]+)", p.stdout.decode("latin1"))
    if not urls or not urlsplit(urls[-1]).hostname.endswith(".amazonaws.com"):
        raise ValueError("Unexpected Mendeley public-object redirect")
    return urls[-1].strip()


def fetch(source_id, url, archive_size, members, cap):
    dest = CACHE / source_id
    dest.mkdir(parents=True, exist_ok=True)
    output = dest / "members.json"
    manifest = json.loads(output.read_text(encoding="utf8")) if output.exists() else {"archive_bytes": archive_size, "members": {}}
    if manifest["archive_bytes"] != archive_size:
        raise ValueError("Source archive changed")
    with CurlZip(url, expected_archive_bytes=archive_size, max_transfer_bytes=cap+4_000_000) as remote, zipfile.ZipFile(remote) as z:
        selected = {s: z.getinfo(s) for s in members}
        combined = {s: v["bytes"] for s, v in manifest["members"].items()}
        combined.update({s: v.file_size for s, v in selected.items()})
        if sum(combined.values()) > cap:
            raise ValueError("Selected source members exceed the size cap")
        for name, info in selected.items():
            path = dest / name
            path.parent.mkdir(parents=True, exist_ok=True)
            data = path.read_bytes() if path.exists() else z.read(info)
            if len(data) != info.file_size or zlib.crc32(data) & 0xffffffff != info.CRC:
                raise ValueError("Member size or CRC mismatch: " + name)
            entry = {"bytes": len(data), "zip_crc32": f"{info.CRC:08x}", "sha256": hashlib.sha256(data).hexdigest()}
            if name in manifest["members"] and manifest["members"][name] != entry:
                raise ValueError("Previously recorded source changed: " + name)
            if not path.exists():
                pending = path.with_suffix(path.suffix + ".part")
                pending.write_bytes(data)
                pending.replace(path)
            manifest["members"][name] = entry
            pending = output.with_suffix(".tmp")
            pending.write_text(json.dumps(manifest, sort_keys=True, indent=2) + "\n", encoding="utf8")
            pending.replace(output)
            print(name, entry["bytes"], entry["sha256"], flush=True)


def floor_names(people):
    return [f"Dataset Exercise-wise/push_up/{form}/side/subject_{i:03d}_push_up_{form}_side.mp4"
            for i in sorted(set(people)) for form in ("good", "bad")]


def positive_reps(labels):
    for key, clip in sorted(labels.items()):
        if clip["variant"] == "palms_toes_floor":
            for index, rep in enumerate(clip["reps"], 1):
                if rep["range"] == "shallow" or rep["trunk"] == "sag":
                    yield key, index, rep


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", choices=("squat2d", "squat3d", "floor", "floor-examples"))
    parser.add_argument("--subjects", nargs="+", type=int, default=[1, 2, 3])
    groups = parser.add_mutually_exclusive_group()
    groups.add_argument("--remaining", action="store_true", help="Second predefined REHAB24 group")
    groups.add_argument("--exposed", action="store_true", help="Previously studied original recording PM_126")
    args = parser.parse_args()
    if args.source == "floor-examples":
        evidence = ROOT / "docs/C/evidence/v080"
        labels = json.loads((evidence / "floor_labels.json").read_text(encoding="utf8"))["clips"]
        sources = json.loads((evidence / "floor_sources.json").read_text(encoding="utf8"))
        keys = sorted({key for key, _, _ in positive_reps(labels)})
        fetch("floor", object_url(), 3113452092, [sources[k]["member"] for k in keys], 165_000_000)
        manifest = json.loads((CACHE / "floor/members.json").read_text(encoding="utf8"))["members"]
        if any(manifest[sources[k]["member"]]["sha256"] != sources[k]["sha256"] for k in keys):
            raise ValueError("Downloaded RGB does not match the locked examples")
    elif args.source == "floor":
        if not all(1 <= i <= 24 for i in args.subjects):
            parser.error("Subject outside the side-view push-up inventory")
        fetch("floor", object_url(), 3113452092, floor_names(args.subjects), 165_000_000)
    else:
        two = args.source == "squat2d"
        archive = "2d_joints.zip" if two else "3d_joints.zip"
        suffix = "-c17-30fps.npy" if two else "-30fps.npy"
        recordings = ("PM_126",) if args.exposed else REMAINING if args.remaining else RECORDINGS
        fetch(args.source, ZENODO + archive + "/content", 693401748 if two else 551298977,
              ["Ex6/" + r + suffix for r in recordings], 40_000_000)
