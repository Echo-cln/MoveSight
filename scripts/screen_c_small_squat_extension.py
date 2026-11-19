"""Select small optical squat prefixes and pair only new depth or symmetry cases."""

import argparse
import re
import struct
import zlib
from collections import Counter
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from fetch_c_camera_evidence import publish
from fetch_c_optical_transfer import ranged, urls_for
from screen_c_cached_parallel_depth import PREFIXES
from study_c_depth_instruments import decide
from study_c_dual_squat import (
    align,
    optical,
    optical_markers,
    paired_study,
    smooth,
    valleys_and_cycles,
)
from study_c_rotation_order import band
from study_c_side_camera_squat import EVIDENCE, OLD, camera, facing, supported_sizes
from study_c_side_pushups import ROOT, load_config, read, write_json
from study_c_thigh_transfer import consensus, native_feature, optical_parallel

PLAN = ROOT / "configs/c_capital_small_extension.json"
SECONDS = 12
RECORD = 19720803


class RangeBudget:
    def __init__(self, cache):
        self.cache = cache
        self.sizes = {k: r["bytes"] for k, r in read(OLD / "dual_sources.json").items()}
        self.cap = read(PLAN)["transfer_cap_bytes"]
        self.ledger = {}

    def block(self, archive, lo, hi):
        size = self.sizes[archive]
        key = f"{archive}-{lo}-{hi}"
        path = self.cache / "ranges" / (key + ".bin")
        if (
            key not in self.ledger
            and hi - lo + 1 + sum(v["bytes"] for v in self.ledger.values()) > self.cap
        ):
            return None
        if not path.is_file():
            urls = [
                u + ("&" if "?" in u else "?") + f"movesight_range={lo}-{hi}"
                for u in urls_for(RECORD, archive)
            ]
            payload = ranged(urls, lo, hi, size)
            publish(path, payload)
        data = path.read_bytes()
        if len(data) != hi - lo + 1:
            raise ValueError("Incomplete cached archive range")
        self.ledger[key] = {
            "archive": archive,
            "first": lo,
            "last": hi,
            "bytes": len(data),
            "sha256": sha256(data).hexdigest(),
        }
        return data

    def directory(self, archive):
        size = self.sizes[archive]
        tail = self.block(archive, size - 22, size - 1)
        sig, disk, central, n, total, count, start, comment = struct.unpack(
            "<4s4H2IH", tail
        )
        if (sig, disk, central, n, comment, start + count) != (
            b"PK\x05\x06",
            0,
            0,
            total,
            0,
            size - 22,
        ):
            raise ValueError("Unrecognized source ZIP")
        table = self.block(archive, start, start + count - 1)
        with ZipFile(BytesIO(table + tail)) as z:
            return {
                i.filename: (i.header_offset + start, i.compress_size)
                for i in z.infolist()
                if i.compress_type == 8
            }

    def prefix(self, archive, name, entry):
        start, compressed = entry
        step = 131072
        decoder = zlib.decompressobj(-15)
        residual = b""
        rows = []
        trc = name.endswith(".trc")
        for lo in range(start, start + compressed, step):
            block = self.block(archive, lo, min(lo + step - 1, start + compressed - 1))
            if block is None:
                return None
            if lo == start:
                sig, _, flags, method, *_, n, extra = struct.unpack_from(
                    "<IHHHHHIIIHH", block
                )
                if (
                    sig != 0x04034B50
                    or flags & 1
                    or method != 8
                    or block[30 : 30 + n].decode() != name
                ):
                    raise ValueError("Unexpected local member")
                block = block[30 + n + extra :]
            lines = (residual + decoder.decompress(block)).split(b"\n")
            residual = lines.pop()
            for line in lines:
                key = line.split(b"\t" if trc else b",", 1)[0].strip()
                if key.isdigit() and int(key) >= (
                    (120 * SECONDS + 1) if trc else 30 * SECONDS
                ):
                    path = self.cache / name
                    publish(path, b"".join(rows))
                    return path
                rows.append(line + b"\n")
        raise ValueError("Source too short for a complete registered prefix")


def references(pelvis, knees, sig, a, b, rules):
    depth = optical_parallel(pelvis[a:b, :2], pelvis[a:b, 2:], knees[a:b], 1, 120)
    clock = np.arange(a, b) * 1000 / 120
    symmetry = {k: band(s[a:b], clock, rules) for k, s in sig.items()}
    return {
        "depth": consensus(v["verdict"] for v in depth.values()),
        "depth_anchors": depth,
        "symmetry": consensus(v["verdict"] for v in symmetry.values()),
        "symmetry_anchors": symmetry,
    }


def optical_cases(path, rules):
    pelvis, knees, _ = optical_markers(path, SECONDS)
    height, sig = optical(path, SECONDS)
    _, cycles = valleys_and_cycles(smooth(height[::4]))
    return [
        {
            "frames_120hz": [lo * 4, turn * 4, (hi + 1) * 4 - 1],
            **references(pelvis, knees, sig, lo * 4, (hi + 1) * 4, rules),
        }
        for lo, turn, hi in cycles
    ]


def side_check(person, cam_file, opt_file, rules):
    cam = camera(cam_file, person, SECONDS)
    pelvis, knees, _ = optical_markers(opt_file, SECONDS)
    h, sig = optical(opt_file, SECONDS)
    dims, _ = supported_sizes(cam, rules)
    signal = (cam[:, [15, 16], 1] - cam[:, [11, 12], 1]).mean(axis=1)
    signal[~(cam[:, [11, 12, 15, 16], 2] >= rules.min_visibility).all(axis=1)] = np.nan
    try:
        clock, lag, matched, _ = align(smooth(signal), smooth(h[::4]))
    except ValueError as e:
        clock, matched = {"accepted": False, "reason": str(e)}, []
    limits = read(EVIDENCE / "depth_instruments.json")["training_limits"]
    rows = []
    if clock["accepted"]:
        for lo, turn, hi, opt_turn in matched:
            a, b = (lo + lag) * 4, (hi + lag + 1) * 4
            if not 0 <= a < b <= len(knees):
                raise ValueError("Camera interval outside optical capture")
            ref = references(pelvis, knees, sig, a, b, rules)
            side = facing(cam[lo : hi + 1], rules)
            vals = []
            feats = {}
            if side:
                s = int(side == "right_side")
                for w, hgt in dims:
                    xy = cam[lo : hi + 1, [11 + s, 13 + s]].copy()
                    xy[:, :, :2] /= (w, hgt)
                    f = native_feature(range(lo, hi + 1), xy)
                    feats[f"{w}x{hgt}"] = f
                    vals.append(f["value"])
            feat = {
                "values": vals
                if vals and all(v is not None and np.isfinite(v) for v in vals)
                else []
            }
            thresholds = {
                "fixed_parallel": [0.0, 0.075],
                **{k: limits[k] for k in ("ui_kinect", "yao_retrospective")},
            }
            rows.append(
                {
                    "camera_frames": [lo, turn, hi],
                    "optical_frames": [a, opt_turn * 4, b - 1],
                    "side": side,
                    "features": feats,
                    **ref,
                    "predictions": {k: decide(feat, *v) for k, v in thresholds.items()},
                }
            )
    return {"clock": clock, "rows": rows}


def pair_person(pay, cache, p, observed, cam, rules):
    paired = {}
    cam_name = "03_markerless_data.zip"
    optical_file = cache / f"02_markerbased_data/{p}/Squat.trc"
    for view, key, target in (("side", "depth", "pass"), ("front", "symmetry", "fail")):
        if not any(r[key] == target for r in observed):
            continue
        name = f"03_markerless_data/{p}/{view}/Squat.csv"
        address = f"{p}/{view}"
        if name not in cam:
            paired[address] = {"status": "source_view_missing"}
            continue
        path = pay.prefix(cam_name, name, cam[name])
        if path is None:
            paired[address] = {"status": "budget"}
            continue
        if view == "side":
            result = side_check(p, path, optical_file, rules)
        else:
            try:
                result = paired_study([p], cache, SECONDS)
            except ValueError as e:
                result = {"status": "clock_or_data_rejected", "reason": str(e)}
        paired[address] = {"sha256": sha256(path.read_bytes()).hexdigest(), **result}
    return paired


def study(cache, out, remaining=False):
    if out.exists():
        raise FileExistsError(out)
    pay = RangeBudget(cache)
    opt_name, cam_name = "02_markerbased_data.zip", "03_markerless_data.zip"
    opt, cam = pay.directory(opt_name), pay.directory(cam_name)
    people = sorted(
        {
            m[1]
            for key in opt
            if (m := re.fullmatch(r"02_markerbased_data/(\d+)/Squat\.trc", key))
            and m[1] not in PREFIXES
            and f"03_markerless_data/{m[1]}/side/Squat.csv" in cam
        },
        key=int,
    )
    if len(people) < 6:
        raise ValueError("Insufficient source participants")
    preregistration = PLAN
    if remaining:
        preregistration = ROOT / "configs/c_capital_remaining_ranges.json"
        prev = read(EVIDENCE / "capital_four.json")
        if prev["selected"] != people[:4]:
            raise ValueError("Prior selection mismatch")
        for row in prev["range_ledger"].values():
            part = pay.block(row["archive"], row["first"], row["last"])
            if part is None or sha256(part).hexdigest() != row["sha256"]:
                raise ValueError("The earlier transfer ledger changed")
        people = people[4:6]
    else:
        people = people[:4]
    rules = load_config(ROOT / "configs/experimental_shoulder_travel.json").rules
    screening, paired = {}, {}
    for p in people:
        name = f"02_markerbased_data/{p}/Squat.trc"
        path = pay.prefix(opt_name, name, opt[name])
        if path is None:
            screening[p] = {"status": "budget", "rows": []}
            continue
        rows = optical_cases(path, rules)
        screening[p] = {
            "status": "complete",
            "sha256": sha256(path.read_bytes()).hexdigest(),
            "rows": rows,
            "counts": {
                k: dict(Counter(r[k] for r in rows)) for k in ("depth", "symmetry")
            },
        }
        if remaining:
            paired.update(pair_person(pay, cache, p, rows, cam, rules))
    if not remaining:
        for p in people:
            paired.update(pair_person(pay, cache, p, screening[p]["rows"], cam, rules))
    write_json(
        out,
        {
            "plan_sha256": sha256(preregistration.read_bytes()).hexdigest(),
            "source_record": RECORD,
            "selected": people,
            "used_bytes": sum(v["bytes"] for v in pay.ledger.values()),
            "range_ledger": pay.ledger,
            "screening": screening,
            "paired": paired,
        },
    )
    print(
        people,
        {p: r.get("counts", r["status"]) for p, r in screening.items()},
        list(paired),
        sum(v["bytes"] for v in pay.ledger.values()),
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cache", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument(
        "--remaining",
        action="store_true",
        help="Use only the remaining bytes of the first screen",
    )
    args = ap.parse_args()
    study(args.cache, args.out, args.remaining)
