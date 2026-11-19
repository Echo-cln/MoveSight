"""Read the registered Jiangxi squat keypoint clips; verify CRC, digest and CSV identity."""

import csv
import re
import struct
import zlib
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from fetch_c_camera_evidence import publish
from fetch_c_optical_transfer import ranged, urls_for
from study_c_side_pushups import ROOT, read, sha256

PLAN = ROOT / "configs/c_external_depth_plan.json"
EVIDENCE = ROOT / "docs/C/evidence/effectiveness"
CACHE = ROOT / "data/public/c_effectiveness_depth"


def acquire(partition):
    plan = read(PLAN)["source"]
    index = read(EVIDENCE / "yao_members.json")[partition]
    urls = urls_for(plan["record"], plan["archive"])

    def obtain(item):
        name, meta = item
        path = CACHE / name
        if not path.exists():
            packed = ranged(urls, meta["start"], meta["end"], plan["bytes"])
            sig, _, flags, method, *_, n, extra = struct.unpack_from(
                "<IHHHHHIIIHH", packed
            )
            if (
                sig != 0x04034B50
                or flags & 1
                or method != 8
                or packed[30 : 30 + n].decode() != name
            ):
                raise ValueError("Unexpected registered member")
            pos = 30 + n + extra
            raw = zlib.decompress(packed[pos : pos + meta["packed"]], -15)
        else:
            raw = path.read_bytes()
        if len(raw) != meta["bytes"] or f"{zlib.crc32(raw):08x}" != meta["crc32"]:
            raise ValueError(f"Checksum mismatch for {name}")
        if not path.exists():
            publish(path, raw)
        return name, sha256(path)

    with ThreadPoolExecutor(3) as pool:
        return dict(pool.map(obtain, index.items()))


def load_clip(name):
    path = CACHE / name
    m = re.fullmatch(
        r"(00_Standard|01_Err_Shallow)/(p\d{2})_(Standard|Shallow)_(\d+)\.csv", name
    )
    if not m or m[1][3:] not in (m[3], "Err_" + m[3]):
        raise ValueError("Unexpected source name")
    expected = ["Frame", *[f"{k}_{j}" for j in range(33) for k in "xyzv"]]
    with path.open(encoding="utf-8-sig", newline="") as f:
        source = csv.reader(f)
        if next(source) != expected:
            raise ValueError("Unexpected keypoint schema")
        values = np.asarray([list(map(float, row)) for row in source], dtype=float)
    ids = values[:, 0]
    if (
        not np.isfinite(ids).all()
        or (ids != np.floor(ids)).any()
        or np.any(np.diff(ids) <= 0)
    ):
        raise ValueError("Invalid source frame numbers")
    pose = values[:, 1:].reshape(len(ids), 33, 4)
    return ids.astype(int), pose, m[2], "pass" if m[3] == "Standard" else "fail"


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("partition", choices=("development", "confirmation"))
    clips = acquire(p.parse_args().partition)
    print(f"Verified {len(clips)} source members")
