"""Pair expert FMS items with verified member headers in the two-camera trajectory archive."""

import argparse
import json
import re
import struct
from collections import Counter
from pathlib import Path

from fetch_c_fms_keyframes import (
    SIG,
    block,
    digest,
    header,
    net_bytes,
    obtain,
    tar_output,
    vint,
)
from study_c_side_pushups import ROOT, read, sha256, write_json

SIZE = 994977754
FILE_ID = 32895113
LIMIT = 262144
PLAN = ROOT / "configs/c_fms_motion_reference_inventory.json"
LABELS = ROOT / "docs/C/evidence/effectiveness/fms_expert_index.json"
SOURCE = re.compile(
    rb"Skeleton data/(Front|Side)/((front|side)_(s\d\d)_(m\d\d)_(\d{14})_e(\d+)\.json)"
)
EXPERT = re.compile(r"(front|side)_(s\d\d)_(m\d\d)_(\d{14})_e(\d+)_i(\d+)_r(\d+)\.jpg")


def catalogue(cache):
    ledger = {}

    def take(a, b):
        if net_bytes([*ledger, (a, b)]) > LIMIT:
            raise ValueError("Skeleton directory byte limit exceeded")
        raw = obtain(cache / "skeleton" / f"{a}-{b}.bin", FILE_ID, SIZE, (a, b))
        ledger[a, b] = digest(raw)
        return raw

    head = take(0, 511)
    kind, _, extra, _, end = header(head, len(SIG))
    if not head.startswith(SIG) or kind != 1 or not extra:
        raise ValueError("Unexpected skeleton RAR format")
    pos = end - extra
    _, pos = vint(head, pos)
    record, pos = vint(head, pos)
    flags, pos = vint(head, pos)
    offset, _ = vint(head, pos)
    quick = len(SIG) + offset
    if (record, flags) != (1, 1) or not 1024 < SIZE - quick < 1024 * 1024:
        raise ValueError("Unexpected skeleton quick-open footer")
    service = take(quick, quick + 255)
    kind, packed, _, _, header_size = header(service)
    if kind != 3 or quick + header_size + packed > SIZE:
        raise ValueError("Unexpected skeleton quick-open service")
    origin = SIZE - 196608
    tail = take(origin, SIZE - 1)
    stop = quick + header_size + packed - origin

    def member(pos):
        p, nxt = block(tail, pos)
        f, p = vint(tail, p)
        back, p = vint(tail, p)
        length, p = vint(tail, p)
        h = tail[p:nxt]
        if f != 0 or length != len(h):
            raise ValueError("Not a quick-open member")
        kind, size, _, _, used = header(h)
        if used != len(h) or not 0 < back <= quick:
            raise ValueError("Invalid embedded file header")
        name = SOURCE.search(h)
        if name and kind == 2:
            if name[1].lower() != name[3]:
                raise ValueError("Camera name mismatch")
            start = quick - back
            if start + used + size > quick:
                raise ValueError("Member exceeds archive")
            return nxt, {
                "name": name[2].decode(),
                "camera": name[3].decode(),
                "person": name[4].decode(),
                "action": name[5].decode(),
                "recording": name[6].decode(),
                "episode": int(name[7]),
                "range": [start, start + used + size - 1],
                "header_sha256": digest(h),
                "bytes": used + size,
            }
        return nxt, None

    # The bounded tail begins inside a record. Require both outer and inner header CRCs.
    for i in range(512):
        try:
            _, first = member(i)
        except (IndexError, ValueError, struct.error):
            continue
        if first is not None:
            pos = i
            break
    else:
        raise ValueError("Couldn't align to an integrity-checked directory member")
    entries = []
    while pos < stop:
        pos, entry = member(pos)
        if entry is not None:
            entries.append(entry)
    if pos != stop or len({r["name"] for r in entries}) != len(entries):
        raise ValueError("Incomplete record or repeated member")
    return entries, {f"{a}-{b}": v for (a, b), v in ledger.items()}, net_bytes(ledger)


def trunk_labels(cache):
    rules = read(cache / "FMSRules.json")["m11"]
    rubric = rules["rules"]["r02"]
    if rubric["ruleName"] != "Trunk-lower limb Angle" or set(rubric["ruleOptions"]) != {
        "Parallel",
        "Not parallel",
    }:
        raise ValueError("Unexpected trunk rubric")
    archive = cache / "FMS-FineGrainedLabelInfo.rar"
    if (
        sha256(archive)
        != "be11011ad39bb8a36e65deb9d7a4c9e76ccefe36af4957b6f8140ca081e38f0b"
    ):
        raise ValueError("Different author annotation archive")
    raw = tar_output(archive, "FMS-FineGrainedLabelInfo/m11/*.json").decode("utf-8-sig")
    result = []
    decoder = json.JSONDecoder()
    cursor = 0
    while cursor < len(raw):
        if raw[cursor].isspace():
            cursor += 1
            continue
        rec, cursor = decoder.raw_decode(raw, cursor)
        name = rec["picName"]
        m = EXPERT.fullmatch(name)
        grade = rec["ruleResults"]["r02"]
        if not m or m[3] != "m11" or grade["ruleName"] != rubric["ruleName"]:
            raise ValueError("Wrong frame or grading item")
        answer = grade["ruleAnswer"]
        result.append(
            {
                "image": name,
                "view": m[1],
                "person": m[2],
                "recording": m[4],
                "episode": int(m[5]),
                "frame_in_episode": int(m[6]),
                "frame_in_take": int(m[7]),
                "answer": answer,
                "reference": {"Parallel": "pass", "Not parallel": "fail"}.get(
                    answer, "unknown"
                ),
            }
        )
    if len({r["image"] for r in result}) != len(result):
        raise ValueError("Repeated reference image")
    return result


def run(cache, out):
    if out.exists():
        raise FileExistsError(out)
    entries, ranges, size = catalogue(cache)
    side = [
        r for r in entries if r["camera"] == "side" and r["action"] in ("m01", "m11")
    ]
    squats = read(LABELS)["expert_inventory"]
    trunk = trunk_labels(cache)
    for task, expert in [("m01", squats), ("m11", trunk)]:
        for r in expert:
            m = EXPERT.fullmatch(r["image"])
            same_episode = [
                v
                for v in side
                if (v["person"], v["action"], v["episode"]) == (m[2], task, int(m[5]))
            ]
            if m[1] == "side":
                same_episode = [v for v in same_episode if v["recording"] == m[4]]
            r["side_skeleton_candidates"] = [v["name"] for v in same_episode]
            r["match"] = (
                (
                    "same_camera_take_episode"
                    if m[1] == "side"
                    else "cross_camera_subject_action_episode"
                )
                if len(same_episode) == 1
                else "ambiguous_or_missing"
            )
    counts = Counter(r["reference"] for r in trunk)
    write_json(
        out,
        {
            "plan_sha256": sha256(PLAN),
            "source_archive": {
                "doi": "10.25452/figshare.plus.18144266.v1",
                "file_id": FILE_ID,
                "bytes": SIZE,
                "header_bytes": size,
                "header_ranges": ranges,
            },
            "label_source_sha256": sha256(cache / "FMS-FineGrainedLabelInfo.rar"),
            "expert_format": "Author item, image filename and global grade. No joint coordinates or continuous onset labels in these JSON files.",
            "caution": "m11 grades generic alignment at an expert keyframe in prone-start FMS push-ups. Cross-camera take numbers and clocks need verification; no fine-grained sag/pike or whole-repetition claim.",
            "counts": {
                "side_members_in_quick_open_tail": sum(
                    r["camera"] == "side" for r in entries
                ),
                "m01_people": len({r["person"] for r in squats}),
                "m11_people": len({r["person"] for r in trunk}),
                "m11_reference": dict(counts),
                "m11_error_people": sorted(
                    {r["person"] for r in trunk if r["reference"] == "fail"}
                ),
                "m11_view": dict(Counter(r["view"] for r in trunk)),
                "m01_matches": dict(Counter(r["match"] for r in squats)),
                "m11_matches": dict(Counter(r["match"] for r in trunk)),
            },
            "side_members": side,
            "squat_expert": squats,
            "trunk_expert": trunk,
        },
    )
    print(size, len(side), len(trunk), counts)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cache", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    run(a.cache, a.out)
