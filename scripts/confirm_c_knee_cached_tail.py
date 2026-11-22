"""Decode unused complete Capital squat cycles from locally archived, hash-verified ZIP blocks."""

import argparse
import hashlib
import re
import struct
import zlib
from collections import Counter, defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from c_squat_optical_pelvis import capture_reference
from confirm_c_capital10_phone_knees import phone, view_clock
from confirm_c_external_squat import optical_data
from fetch_c_external_motion import (
    EVIDENCE,
    EXTENSION,
    OPTICAL,
    PHONE,
    capital_entries,
    prefix,
)
from study_c_dual_squat import DIMS, smooth, valleys_and_cycles
from study_c_expanded_camera_knees import additional
from study_c_frontal_knee_alignment import RULES
from study_c_knee_cycle_limits import classifiers, peak, predict
from study_c_paired_leg_training import score
from study_c_profile_knee_transfer import clock, pixel_joints
from study_c_projected_knee_motion import design
from study_c_side_pushups import ROOT, load_config, read, sha256, write_json
from study_c_signed_knee_state import decide, observations, probabilities
from study_c_temporal_optical_knees import signed_comparison

PLAN = ROOT / "configs/c_knee_cached_tail.json"
PRIOR = EVIDENCE / "knee_cycle_limits.json"
FRONT_END = {"06": 60, "08": 60, "10": 12, "15": 30, "16": 90}


def source_blocks(cache, extension, phones):
    result = defaultdict(list)
    for name, meta in read(EVIDENCE / "expanded_side_sources.json")["blocks"].items():
        archive, file = name.split("/")
        first, end = map(int, Path(file).stem.split("-"))
        result[archive].append(
            (first, end + 1, cache / "ranges" / name, meta["sha256"])
        )
    for root, ledger in (
        (extension, "capital_four.json"),
        (phones, "capital10_phone_sources.json"),
    ):
        for v in read(EVIDENCE / ledger)["range_ledger"].values():
            key = f"{v['archive']}-{v['first']}-{v['last']}.bin"
            result[v["archive"]].append(
                (v["first"], v["last"] + 1, root / "ranges" / key, v["sha256"])
            )
    return {k: sorted(v) for k, v in result.items()}


def local_member(name, offset, size, blocks):
    compressed = bytearray()
    pos = offset
    hashes = []
    for lo, hi, path, digest in blocks:
        if lo > pos:
            break
        if hi <= pos:
            continue
        block = path.read_bytes()
        if len(block) != hi - lo or hashlib.sha256(block).hexdigest() != digest:
            raise ValueError("Cached ZIP block differs from its original receipt")
        compressed.extend(block[pos - lo :])
        hashes.append(digest)
        pos = hi
        if len(compressed) >= size + 65565:
            break
    if len(compressed) < 30:
        return None
    sig, _, flags, method, *_, n, extra = struct.unpack("<IHHHHHIIIHH", compressed[:30])
    if (
        sig != 0x04034B50
        or flags & 1
        or method != 8
        or compressed[30 : 30 + n].decode() != name
    ):
        raise ValueError("Unexpected cached ZIP member")
    start = 30 + n + extra
    payload = compressed[start : start + size]
    inflater = zlib.decompressobj(-15)
    raw = inflater.decompress(payload)
    if len(payload) == size and not inflater.eof:
        raise ValueError(
            "Member apparently complete but its DEFLATE stream did not end"
        )
    # The last text line may stop mid-column when the recorded byte range ends.
    lines = raw.split(b"\n")
    if not inflater.eof or not lines[-1].strip():
        lines.pop()
    return lines, {
        "decompressed_from_bytes": len(payload),
        "compressed_member_bytes": size,
        "contributing_blocks": hashes,
    }


def whole_seconds(lines, optical):
    delimiter = b"\t" if optical else b","
    tail = [line.split(delimiter) for line in lines[-30:] if line.strip()]
    if not tail or not tail[-1][0].isdigit():
        return 0
    last = int(tail[-1][0])
    if optical:
        return last // 120
    final_points = {int(v[2]) for v in tail if v[0].isdigit() and int(v[0]) == last}
    return (last + int(final_points == set(range(17)))) // 30


def recover(cache, extension, phones, work, view="front"):
    blocks = source_blocks(cache, extension, phones)
    results = {OPTICAL: {}, PHONE: {}} if view == "front" else {PHONE: {}}
    for archive, members in results.items():
        optical = archive == OPTICAL
        for name, (offset, size) in sorted(capital_entries(extension, archive).items()):
            pattern = (
                r"02_markerbased_data/(\d+)/Squat\.trc"
                if optical
                else rf"03_markerless_data/(\d+)/{re.escape(view)}/Squat\.csv"
            )
            match = re.fullmatch(pattern, name)
            if not match:
                continue
            item = local_member(name, offset, size, blocks[archive])
            if item is None:
                continue
            lines, receipt = item
            seconds = whole_seconds(lines, optical)
            if not seconds:
                continue
            data = prefix(lines, optical, seconds)
            path = work / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            members[match[1]] = {
                "member": name,
                "seconds": seconds,
                "sha256": sha256(path),
                **receipt,
            }
    return results


def screen(signals, height, floor_seconds, rules):
    _, cycles = valleys_and_cycles(smooth(height[::4]))
    rows = []
    for a, _, b in cycles:
        lo, hi = 4 * a, 4 * (b + 1) - 1
        if lo < 120 * floor_seconds:
            continue
        ref, _, _ = capture_reference(signals, lo, hi, 120, rules)
        rows.append({"frames": [lo, hi], **ref["anatomical"]["agreement"]})
    return rows


def front_predictions(raw, t, model, calibration, rules):
    xy, good = pixel_joints(raw, DIMS[-1], False)
    probs = probabilities(model, design(np.where(good[:, :, None], xy, np.nan)))
    return {
        "fixed": decide(probs, t, 0.6, rules),
        "pooled": predict(probs, t, peak(probs, t), calibration, rules),
    }


def run(cache, extension, phones, out):
    rules = load_config(RULES).rules
    previous = read(PRIOR)
    training = observations(extension, phones, rules) + additional(cache, rules)
    stages = read(EXTENSION)["stages"]
    optical_end = {p: s["seconds"] for s in stages.values() for p in s["people"]} | {
        "10": 12
    }
    screening, clocks, rows, donors = {}, {}, [], {}
    with TemporaryDirectory() as temp:
        work = Path(temp)
        rec = recover(cache, extension, phones, work)
        for p, detail in rec[OPTICAL].items():
            seconds = detail["seconds"]
            signals, height = optical_data(work, detail, seconds)
            screening[p] = screen(signals, height, optical_end[p], rules)
            if p not in rec[PHONE]:
                continue
            report = rec[PHONE][p]
            raw = phone(work / report["member"], p, "front", report["seconds"])
            sec = min(seconds, report["seconds"])
            qa, matches = view_clock(raw[: 30 * sec], height[: 120 * sec], rules)
            clocks[p] = qa
            who = "Capital/" + p
            old_intervals = [
                r["frames"] for r in previous["rows"] if r["person"] == who
            ]
            train = [r for r in training if r["person"] != who]
            donors[p] = sorted({r["person"] for r in train})
            model = classifiers(train)
            calibration = previous["folds"][who]["cutoffs"]["pooled"]
            for a, b, lo, hi, _ in matches:
                if a < 30 * FRONT_END[p] or lo < 120 * FRONT_END[p]:
                    continue
                if any(not (b < i or j < a) for i, j in old_intervals):
                    raise ValueError(
                        "Previously scored camera interval in the new tail"
                    )
                t = clock(a, b)
                ref, mask, _ = capture_reference(signals, lo, hi, 120, rules)
                methods = front_predictions(
                    raw[a : b + 1], t, model, calibration, rules
                )
                for v in methods.values():
                    v.update(signed_comparison(v, mask[::4], t, rules))
                rows.append(
                    {
                        "person": who,
                        "frames": [a, b],
                        "optical_frames": [lo, hi],
                        "reference": ref["anatomical"]["agreement"]["verdict"],
                        "optical_windows": ref["anatomical"]["agreement"]["windows"],
                        "methods": methods,
                    }
                )
    tables = {
        k: score([{**r, **r["methods"]} for r in rows], k) for k in ("fixed", "pooled")
    }
    counts = dict(Counter(r["verdict"] for vs in screening.values() for r in vs))
    print("Unscored optical completions", counts, "paired", len(rows))
    print(
        {
            k: [v["confusion"], v["macro_f1"], v["sustained_same_side"]]
            for k, v in tables.items()
        }
    )
    write_json(
        out,
        {
            "plan_sha256": sha256(PLAN),
            "earlier_sha256": sha256(PRIOR),
            "source_bytes_added": 0,
            "archives": rec,
            "screening": screening,
            "optical_counts": counts,
            "clocks": clocks,
            "training_people": donors,
            "rows": rows,
            "tables": tables,
        },
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("cache", "previous-optical", "previous-phones", "out"):
        p.add_argument("--" + key, required=True, type=Path)
    a = p.parse_args()
    if a.out.exists():
        raise FileExistsError(a.out)
    run(a.cache, a.previous_optical, a.previous_phones, a.out)
