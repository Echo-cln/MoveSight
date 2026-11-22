"""Screen independent original Vicon trajectories before selecting any new camera images."""

import argparse
import json
from collections import Counter

import numpy as np
from c_squat_optical_pelvis import signed_evidence
from c_sumedipose_source import PLAN, Members, Source, arguments
from confirm_c_sumedipose_pilot import PUBLISHED_HZ, measurements
from study_c_dual_squat import valleys_and_cycles
from study_c_frontal_knee_alignment import RULES
from study_c_side_pushups import load_config, sha256, write_json


def traces(raw):
    rows = json.loads(raw)
    for idx, r in enumerate(rows):
        if (
            r["frame_num"] != idx
            or len(r["point_ids"]) != len(set(r["point_ids"]))
            or len(r["point_ids"]) != len(r["xyz"])
        ):
            raise ValueError("Unaligned optical record")
    h, signals = measurements(rows)
    feet = []
    for r in rows:
        markers = dict(zip(r["point_ids"], r["xyz"], strict=True))
        ankles = np.array(
            [markers.get(k, [np.nan] * 3) for k in ("LAJC", "RAJC")], dtype=float
        )
        ankles[(ankles == 0).all(axis=1)] = np.nan
        feet.append(ankles[:, 1])
    return h, np.array(feet), signals


def full_cycles(h):
    # Original segmenter runs at 30 Hz. Map each pair of standing tops back to *all* native ticks.
    t = np.arange(0, len(h), 2)
    good = t[np.isfinite(h[t])]
    for block in np.split(good, np.flatnonzero(np.diff(good) != 2) + 1):
        if len(block) < 20:
            continue
        _, cycles = valleys_and_cycles(h[block])
        for a, b, c in cycles:
            yield int(block[a - 1] + 1), int(block[b]), int(block[c])


def scan(person, archive, rules):
    name = f"{person}A3D1.json"
    k, _, info = archive.members[name]
    raw = archive.read(name)
    h, feet, signals = traces(raw)
    floor = np.nanpercentile(feet, 10, axis=0)
    rows = []
    for a, low, b in full_cycles(h):
        gap = feet[a : b + 1] - floor
        planted = bool(np.isfinite(gap).all() and np.max(gap) <= 60)
        joined, _ = signed_evidence(
            np.stack(list(signals.values()))[:, a : b + 1], a, PUBLISHED_HZ, rules
        )
        rows.append(
            {
                "frames": [a, low, b],
                "grounded": planted,
                "ankle_max_above_floor_mm": round(float(np.max(gap)), 2)
                if np.isfinite(gap).all()
                else None,
                "reference": joined["verdict"] if planted else "unknown",
                "agreement": joined,
                "per_definition": {
                    s: signed_evidence(v[a : b + 1], a, PUBLISHED_HZ, rules)[0]
                    for s, v in signals.items()
                },
            }
        )
    return {
        "person": person,
        "member": name,
        "datafile_id": archive.ident,
        "member_header_offset": k,
        "member_crc32": f"{info.CRC:08x}",
        "compressed_bytes": info.compress_size,
        "frames": len(h),
        "cycles": rows,
    }


def enough(people):
    active = {
        r["person"]
        for r in people
        if any(v["reference"] == "fail" for v in r["cycles"])
    }
    directions = {
        w["side"]
        for p in people
        for v in p["cycles"]
        if v["reference"] == "fail"
        for w in v["agreement"]["windows"]
    }
    return (
        len(active) >= 2
        and directions == {"left", "right"}
        and any(v["reference"] == "pass" for p in people for v in p["cycles"])
    )


def main(a):
    if a.out.exists():
        raise FileExistsError(a.out)
    s = Source(a.cache, a.pilot, a.catalog, a.fetch)
    rules = load_config(RULES).rules
    priority = s.plan["first_subjects"]
    eligible = sorted(
        (m["filesize"], n[:-4])
        for (d, n), m in s.catalog.items()
        if d == "WCS" and (f"frames/C1/{n[:-4]}", f"C1{n[:-4]}A3D1.zip") in s.catalog
    )
    order = priority + [p for _, p in eligible if p not in priority]
    people = []
    s.limit = s.plan["optical_first_four_max_bytes"]
    reason = "all eligible normal-speed subjects screened"
    for idx, p in enumerate(order):
        if idx >= len(priority):
            if enough(people):
                reason = "two abnormal people, both anatomical directions and a normal control"
                break
            s.limit = s.plan["optical_max_bytes"]
        archive = Members(s, "WCS", p + ".zip")
        lo, hi, _ = archive.members[p + "A3D1.json"]
        remaining = sum(
            b - a for a, b, part, _ in s.pieces(archive.ident, lo, hi) if part is None
        )
        if remaining and s.used + remaining > s.limit:
            reason = "registered optical allocation"
            break
        data = scan(p, archive, rules)
        people.append(data)
        print(
            p,
            "frames",
            data["frames"],
            "cycles",
            [
                (r["reference"], [w["side"] for w in r["agreement"]["windows"]])
                for r in data["cycles"]
            ],
            "new bytes",
            s.used,
            flush=True,
        )
    world_ids = {d["id"] for (folder, _), d in s.catalog.items() if folder == "WCS"}
    receipts = [v for v in s.receipts() if int(v["file"].split(".")[0]) in world_ids]
    write_json(
        a.out,
        {
            "plan_sha256": sha256(PLAN),
            "dataset": "SUMediPose v1.0, 10.7910/DVN/GRRROM, CC BY-NC-SA 4.0",
            "catalog_sha256": s.plan["catalog_sha256"],
            "stop_reason": reason,
            "new_optical_bytes": sum(x["bytes"] for x in receipts),
            "reused_pilot_bytes": s.plan["pilot_reuse_bytes"],
            "counts": dict(
                Counter(v["reference"] for p in people for v in p["cycles"])
            ),
            "people": people,
            "source_intervals": receipts,
        },
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    arguments(p)
    main(p.parse_args())
