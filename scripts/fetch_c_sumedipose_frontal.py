"""Acquire only complete registered external camera grids using real, uniquely indexed photographs."""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256 as digest
from pathlib import Path

import numpy as np
from c_sumedipose_source import Members, Source, arguments
from fetch_c_camera_evidence import publish
from screen_c_sumedipose_motion_phase import EVIDENCE, STAGE1
from screen_c_sumedipose_squats import traces
from study_c_rotation_order import knee_gap
from study_c_side_pushups import ROOT, read, sha256, write_json

PHASE = EVIDENCE / "sumedipose_motion_phase.json"
PLAN = ROOT / "configs/c_sumedipose_setup_control.json"
TIMING = ROOT / "configs/c_sumedipose_observed_frames.json"


def real_grid(lo, hi, observed, neighbor):
    grid = {}
    previous = lo - 1
    for t in range(lo + (lo % 2), hi + 1, 2):
        value = t if observed[t] else None
        if value is None and neighbor:
            value = next(
                (
                    i
                    for i in (t - 1, t + 1)
                    if lo <= i <= hi and observed[i] and i > previous
                ),
                None,
            )
        grid[t] = value
        if value is not None:
            previous = value
    return grid


def mapped(source, trial):
    person, speed = trial["person"], trial["speed"]
    name = trial["member"]
    world = Members(source, "WCS", person + ".zip")
    _, _, gaps = traces(world.read(name))
    index = Members(source, "internal_data/C1", person + ".zip")
    records = json.loads(index.read(name))
    images = Members(source, f"frames/C1/{person}", f"C1{person}A3{speed}.zip")
    start = records[0]["frame_num_w_drop"]
    if len(records) != len(gaps["published_joint_centres"]):
        raise ValueError("Author's synchronized WCS and image arrays differ in length")
    source_ids = []
    joints = []
    for i, r in enumerate(records):
        if r["frame_num_w_drop"] != start + i or not 1 <= r["dup_num"] <= r["factor"]:
            raise ValueError(
                "Nonconsecutive dropped-frame index or invalid placeholder"
            )
        frame = r["frame_num"]
        expected = f"C1{person}A3{speed}_{frame:04d}.jpg"
        member = Path(r["path"]).name
        if member != expected:
            raise ValueError("Mismatched original frame path")
        actual = r["dup_num"] == r["factor"]
        if actual and member not in images.members:
            raise ValueError("Actual frame is not present in published images")
        source_ids.append(member if actual else None)
        m = dict(zip(r["point_ids"], r["xyz"], strict=True))
        joints.append(
            [
                m.get(k, [np.nan] * 3)
                for k in ("LHJC", "RHJC", "LKJC", "RKJC", "LAJC", "RAJC")
            ]
        )
    names = [s for s in source_ids if s is not None]
    if len(names) != len(set(names)):
        raise ValueError("Multiple aligned ticks claim a single genuine image")
    observed = np.array([s is not None for s in source_ids])
    original = gaps["published_joint_centres"]
    discrepancy = abs(knee_gap(np.array(joints, dtype=float)) - original)
    error = float(np.nanpercentile(discrepancy, 95))
    if (
        np.isfinite(discrepancy).sum() < 0.75 * len(records)
        or not np.isfinite(error)
        or error > 2
    ):
        raise ValueError(
            "Author's camera-coordinate and synchronized world traces disagree"
        )
    return (
        images,
        source_ids,
        observed,
        {
            "aligned_first_source_tick": start,
            "author_index_id": index.ident,
            "image_archive_id": images.ident,
            "world_motion_frames": len(records),
            "unique_real_images": len(names),
            "transformed_optical_gap_p95_deg": round(error, 5),
        },
    )


def cost(source, archive, names):
    total = 0
    for n in set(names):
        a, b, _ = archive.members[n]
        total += sum(
            right - left
            for left, right, path, _ in source.pieces(archive.ident, a, b)
            if path is None
        )
    return total


def run(a):
    if a.out.exists():
        raise FileExistsError(a.out)
    source = Source(a.cache, a.pilot, a.catalog, a.fetch)
    world, phase = read(STAGE1), read(PHASE)
    source.include(world["source_intervals"], a.first_cache)
    source.include(phase["source_intervals"], a.phase_cache)
    spent = world["new_optical_bytes"] + phase["this_stage_bytes"]
    source.limit = min(source.limit, spent + 90000000)
    if phase["reference_counts"].get("fail"):
        raise ValueError(
            "Setup-only selection requires the registered absence of in-motion positives"
        )
    people = {(r["person"], r["speed"]): r for r in phase["trials"]}
    acquired, skipped, meta, digests = [], [], {}, {}
    drafts = {}
    for speed, side in (("D1", "right"), ("D3", "left")):
        trial = people["S14", speed]
        z, names, observed, qa = mapped(source, trial)
        meta[speed] = qa
        pair = trial["cycles"][:2]
        if (
            [r["whole_reference"] for r in pair] != ["fail", "pass"]
            or any(r["phase_reference"] != "pass" for r in pair)
            or pair[0]["whole_windows"][0]["side"] != side
        ):
            raise ValueError("Registered optical setup-control pair changed")
        for i, r in enumerate(pair):
            lo, _, hi = r["frames"]
            drafts[speed, i] = {
                "trial": trial,
                "cycle": r,
                "archive": z,
                "names": names,
                "grids": {
                    label: real_grid(lo, hi, observed, recovery)
                    for label, recovery in (("even", False), ("neighbor", True))
                },
            }

    def obtain(case_keys, mode):
        requested = {}
        for sp, i in case_keys:
            rec = drafts[sp, i]
            z, names = rec["archive"], rec["names"]
            for v in rec["grids"][mode].values():
                if v is not None:
                    requested[names[v]] = z
        amount = sum(cost(source, z, [name]) for name, z in requested.items())
        if source.used + amount > source.limit:
            skipped.append(
                {
                    "cycles": [list(k) for k in case_keys],
                    "grid": mode,
                    "cost_of_missing_bytes": amount,
                    "reason": "whole grids exceed remaining camera allocation",
                }
            )
            return False

        def fetch_one(item):
            name, z = item
            if name in digests:
                return name, digests[name]
            data = z.read(name)
            path = a.cache.parent / "images" / name
            publish(path, data)
            return name, digest(data).hexdigest()

        with ThreadPoolExecutor(max_workers=7) as pool:
            digests.update(pool.map(fetch_one, requested.items()))
        for sp, i in case_keys:
            rec = drafts[sp, i]
            acquired.append(
                {
                    "person": "S14",
                    "speed": sp,
                    "cycle_index": i,
                    "grid": mode,
                    "reference": rec["cycle"],
                    "samples": [
                        {
                            "target": t,
                            "actual": v,
                            "name": rec["names"][v] if v is not None else None,
                        }
                        for t, v in rec["grids"][mode].items()
                    ],
                }
            )
        print(
            mode,
            case_keys,
            "photos",
            len(requested),
            "total tranche",
            source.used,
            flush=True,
        )
        return True

    accepted = []
    for sp in ("D1", "D3"):
        keys = [(sp, 0), (sp, 1)]
        if obtain(keys, "even"):
            accepted.extend(keys)
    for k in accepted:
        obtain([k], "neighbor")
    receipts = source.receipts()
    write_json(
        a.out,
        {
            "plan_sha256": sha256(PLAN),
            "timing_plan_sha256": sha256(TIMING),
            "optical_phase_sha256": sha256(PHASE),
            "alignment": meta,
            "grids": acquired,
            "skipped": skipped,
            "original_sha256": digests,
            "new_camera_bytes": sum(r["bytes"] for r in receipts),
            "total_new_tranche_bytes": source.used,
            "receipts": receipts,
        },
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    arguments(p)
    p.set_defaults(cache=ROOT / "outputs/c_sumedipose_200m/camera")
    p.add_argument(
        "--first-cache", type=Path, default=ROOT / "outputs/c_sumedipose_200m/ranges"
    )
    p.add_argument(
        "--phase-cache", type=Path, default=ROOT / "outputs/c_sumedipose_200m/extension"
    )
    run(p.parse_args())
