"""Complete public optical members for new people; buy front keypoints only for true tail errors."""

import argparse
import io
import zipfile
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256 as digest
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock

import numpy as np
from c_squat_optical_pelvis import capture_reference, pelvis_gaps
from c_sumedipose_source import Members, Source
from confirm_c_capital10_phone_knees import phone, view_clock
from confirm_c_knee_cached_tail import source_blocks, whole_seconds
from fetch_c_camera_evidence import publish
from fetch_c_external_motion import EVIDENCE, OLD, OPTICAL, PHONE, prefix
from fetch_c_optical_transfer import ranged, urls_for
from screen_c_sumedipose_motion_phase import motion_phase
from study_c_dual_squat import DIMS, optical_markers, smooth, valleys_and_cycles
from study_c_expanded_camera_knees import additional
from study_c_frontal_knee_alignment import RULES
from study_c_knee_frontal_motion_gate import analyze
from study_c_knee_matched_controls import fit_excluding, source_id, training_matches
from study_c_paired_leg_training import score
from study_c_profile_knee_transfer import clock, pixel_joints
from study_c_projected_knee_motion import design
from study_c_side_pushups import ROOT, load_config, read, sha256, write_json
from study_c_signed_knee_state import observations

PLAN = ROOT / "configs/c_capital_complete_motion_tails.json"
PRIOR = EVIDENCE / "capital_squat_reference_inventory.json"
SUM = EVIDENCE / "sumedipose_frontal_sources.json"
ID = {OPTICAL: 2, PHONE: 3}


class CapitalRanges(Source):
    def __init__(self, args):
        self.cache, self.fetch = args.dest, args.fetch
        self.cache.mkdir(parents=True, exist_ok=True)
        self.intervals = defaultdict(list)
        self.used = 0
        self.lock = Lock()
        self.reserved = 0
        sizes = read(OLD / "dual_sources.json")
        self.sizes = {i: sizes[name]["bytes"] for name, i in ID.items()}
        self.urls = {i: urls_for(19720803, z) for z, i in ID.items()}
        self.limit = read(PLAN)["budget"]["remaining"]
        for archive, intervals in source_blocks(
            args.cache, args.previous_optical, args.previous_phones
        ).items():
            for a, b, path, checksum in intervals:
                if path.stat().st_size != b - a or sha256(path) != checksum:
                    raise ValueError("Earlier range changed")
                self.intervals[ID[archive]].append((a, b, path))
        self.previous = {i: list(v) for i, v in self.intervals.items()}
        for f in self.cache.glob("*.*.*.bin"):
            i, a, b = map(int, f.name.split(".")[:3])
            if (
                f.stat().st_size != b - a
                or sum(y - x for x, y, p, _ in self.pieces(i, a, b) if p is None)
                != b - a
            ):
                raise ValueError("Invalid new Capital cache interval")
            self.intervals[i].append((a, b, f))
            self.used += b - a

    def obtain(self, i, start, stop):
        def block(a):
            end = min(a + 900000, stop) - 1
            urls = [
                u + ("&" if "?" in u else "?") + f"movesight_range={a}-{end}"
                for u in self.urls[i]
            ]
            return ranged(urls, a, end, self.sizes[i], split=False)

        with ThreadPoolExecutor(max_workers=5) as pool:
            return b"".join(pool.map(block, range(start, stop, 900000)))

    def original_cost(self, i, a, b):
        covered = 0
        cursor = a
        for x, y, _ in sorted(self.previous.get(i, [])):
            if x >= b:
                break
            if y <= cursor:
                continue
            covered += min(b, y) - max(x, cursor)
            cursor = min(b, y)
        return b - a - covered


class CapitalMembers(Members):
    def __init__(self, source, archive, directory):
        self.source = source
        self.ident = ID[archive]
        rows = sorted(
            (
                r
                for r in read(EVIDENCE / "capital_four.json")["range_ledger"].values()
                if r["archive"] == archive
            ),
            key=lambda r: r["first"],
        )
        index, end = rows[-2:]
        original = []
        for r in (index, end):
            p = directory / "ranges" / f"{archive}-{r['first']}-{r['last']}.bin"
            if sha256(p) != r["sha256"]:
                raise ValueError("Author ZIP directory changed")
            original.append(p.read_bytes())
        at = index["first"]
        with zipfile.ZipFile(io.BytesIO(b"".join(original))) as file:
            ordered = sorted(file.infolist(), key=lambda e: e.header_offset)
        ends = [at + e.header_offset for e in ordered[1:]] + [at]
        self.members = {
            e.filename: (at + e.header_offset, stop, e)
            for e, stop in zip(ordered, ends, strict=True)
        }

    def name(self, p):
        return (
            f"02_markerbased_data/{p}/Squat.trc"
            if self.ident == 2
            else f"03_markerless_data/{p}/front/Squat.csv"
        )

    def cost(self, p):
        lo, hi, _ = self.members[self.name(p)]
        return self.source.original_cost(self.ident, lo, hi)


def optical_rows(path, old_seconds, rules):
    pelvis, knees, ankles = optical_markers(path, None)
    h = pelvis[:, :, 1].mean(axis=1) - ankles[:, :, 1].mean(axis=1)
    signals, _ = pelvis_gaps(pelvis * 1000, knees * 1000, ankles * 1000, up=1)
    feet = ankles[:, :, 1] * 1000
    floor = np.nanpercentile(feet, 10, axis=0)
    _, cycles = valleys_and_cycles(smooth(h[::4]))
    rows = []
    for a, turn, b in cycles:
        lo, mid, hi = 4 * a, 4 * turn, min(len(h) - 1, 4 * (b + 1) - 1)
        if lo < old_seconds * 120:
            continue
        ref, _, _ = capture_reference(signals, lo, hi, 120, rules)
        whole = ref["anatomical"]["agreement"]
        phase, ground = motion_phase(
            h, feet, floor, np.nanpercentile(h, 90), lo, mid, hi
        )
        part = None
        if ground:
            q, _, _ = capture_reference(signals, *phase, 120, rules)
            part = q["anatomical"]["agreement"]
        rows.append(
            {
                "frames": [lo, mid, hi],
                "whole": whole,
                "phase_frames": phase,
                "phase_reference": part,
            }
        )
    return rows, h, signals


def paired_front_rows(
    p, blob, cam, work, prior, fits, full_cut, phase_cut, rules, *, complete_front=True
):
    lines = blob.splitlines()
    sec = whole_seconds(lines, False)
    path = work / f"{p}.csv"
    publish(path, prefix(lines, False, sec))
    phone_data = phone(path, p, "front", sec)
    cycles, h, signals = optical_rows(work / f"{p}.trc", prior, rules)
    n = min(sec, len(h) // 120)
    qa, matches = view_clock(phone_data[: 30 * n], h[: 120 * n], rules)
    meta = {
        **(
            {
                "front_original_sha256": digest(blob).hexdigest(),
                "front_crc32": f"{cam.members[cam.name(p)][2].CRC:08x}",
                "front_new_bytes": cam.cost(p),
            }
            if complete_front
            else {
                "front_prefix_sha256": digest(blob).hexdigest(),
                "front_whole_crc_verified": False,
                "front_new_bytes": 0,
            }
        ),
        "front_seconds": sec,
        "clock": qa,
        "camera_status": "accepted" if qa["accepted"] else "unresolved",
    }
    grids = []
    for a, b, lo, hi, turn in matches:
        if a < prior * 30 or lo < prior * 120 or hi >= len(h):
            continue
        matches_cycle = [c for c in cycles if c["frames"][0] <= turn <= c["frames"][-1]]
        if len(matches_cycle) != 1:
            continue
        ref, mask, _ = capture_reference(signals, lo, hi, 120, rules)
        xy, valid = pixel_joints(phone_data[a : b + 1], DIMS[-1], False)
        item = analyze(
            {
                "time": clock(a, b),
                "x": design(np.where(valid[:, :, None], xy, np.nan)),
                "ref_mask": mask[::4],
            },
            fits,
            full_cut,
            phase_cut,
            rules,
        )
        grids.append(
            {
                "person": "Capital/" + p,
                "frames": [a, b],
                "optical_frames": [lo, hi],
                "source_cycle": matches_cycle[0]["frames"],
                "reference": ref["anatomical"]["agreement"]["verdict"],
                "optical_windows": ref["anatomical"]["agreement"]["windows"],
                **item,
            }
        )
    return meta, grids, cycles


def run(args):
    if args.out.exists():
        raise FileExistsError(args.out)
    before = read(SUM)["total_new_tranche_bytes"]
    plan = read(PLAN)["budget"]
    if (
        before != plan["already_spent_sumedipose"]
        or before + plan["remaining"] != plan["tranche"]
    ):
        raise ValueError("Tranche ledger changed")
    old = read(PRIOR)
    src = CapitalRanges(args)
    opt = CapitalMembers(src, OPTICAL, args.previous_optical)
    cam = CapitalMembers(src, PHONE, args.previous_optical)
    order = sorted(
        (
            p
            for p, r in old["people"].items()
            if r["status"] == "screened" and not r["trained_panel_seen"]
        ),
        key=lambda p: (
            -max(
                (c["peak_abs_gap_deg"] or 0 for c in old["people"][p]["rows"]),
                default=0,
            ),
            p,
        ),
    )
    rules = load_config(RULES).rules
    results = {}
    expenses = 0
    opt_spent = 0
    previous_people = read(EVIDENCE / "knee_opposite_sides.json")["rgb_training_people"]
    targeted = []
    with TemporaryDirectory() as folder:
        work = Path(folder)
        for stage in ("optical", "reserve"):
            if stage == "reserve" and targeted:
                break
            for p in order:
                if p in results:
                    continue
                amount = opt.cost(p)
                max_opt = (
                    plan["optical_stage_limit"]
                    if stage == "optical"
                    else plan["remaining"] - cam.cost(p)
                )
                if opt_spent + amount > max_opt:
                    continue
                raw = opt.read(opt.name(p))
                dest = work / f"{p}.trc"
                publish(dest, raw)
                rows, h, _ = optical_rows(
                    dest, old["people"][p]["optical"]["seconds"], rules
                )
                new = Counter(r["whole"]["verdict"] for r in rows)
                if new["fail"]:
                    targeted.append(p)
                opt_spent += amount
                expenses += amount
                results[p] = {
                    "previous_seconds": old["people"][p]["optical"]["seconds"],
                    "source_frames_120hz": len(h),
                    "optical_sha256": sha256(dest),
                    "member_crc32": f"{opt.members[opt.name(p)][2].CRC:08x}",
                    "optical_new_bytes": amount,
                    "counts": dict(new),
                    "cycles": rows,
                }
                print(
                    p,
                    "whole optical tail",
                    dict(new),
                    "cumulative new Capital",
                    expenses,
                    flush=True,
                )
                if stage == "reserve" and targeted:
                    break
        training = (
            observations(args.previous_optical, args.previous_phones, rules)
            + additional(args.cache, rules)
            if targeted
            else []
        )
        if targeted and sorted({r["person"] for r in training}) != previous_people:
            raise ValueError("Frozen training people changed")
        grids = []
        if targeted:
            pairs, _ = training_matches(training)
            fits = fit_excluding(
                (),
                training,
                pairs,
                {source_id(r): r for r in training},
                ("mixed", "matched"),
            )
            full_cut = read(EVIDENCE / "knee_opposite_sides.json")["mixed_calibration"]
            phase_cut = read(EVIDENCE / "knee_frontal_motion_gate.json")[
                "external_phase_cut"
            ]
        for p in targeted:
            if "Capital/" + p in previous_people:
                raise ValueError("Full participant overlap")
            if expenses + cam.cost(p) > plan["remaining"]:
                results[p]["camera_status"] = (
                    "complete front member exceeds remaining allocation"
                )
                continue
            blob = cam.read(cam.name(p))
            expenses += cam.cost(p)
            meta, acquired, _ = paired_front_rows(
                p,
                blob,
                cam,
                work,
                results[p]["previous_seconds"],
                fits,
                full_cut,
                phase_cut,
                rules,
            )
            results[p].update(meta)
            grids.extend(acquired)
            print(
                p,
                "camera",
                results[p]["camera_status"],
                "paired",
                sum(r["person"] == "Capital/" + p for r in grids),
                flush=True,
            )
    receipts = src.receipts()
    if expenses != sum(r["bytes"] for r in receipts):
        raise ValueError(
            "Capital member selection differs from newly archived intervals"
        )
    merged = [{**r, **r["methods"]} for r in grids]
    tables = {m: score(merged, m) for m in grids[0]["methods"]} if grids else {}
    write_json(
        args.out,
        {
            "plan_sha256": sha256(PLAN),
            "prior_screen_sha256": sha256(PRIOR),
            "prior_tranche_sha256": sha256(SUM),
            "previous_tranche_bytes": before,
            "source_bytes_added": expenses,
            "total_tranche_bytes": before + expenses,
            "source_intervals": receipts,
            "ranked_people": order,
            "skipped_people": [p for p in order if p not in results],
            "optical_screening": results,
            "new_error_people": targeted,
            "training_people": previous_people,
            "paired_rows": grids,
            "tables": tables,
        },
    )
    print(
        "receipts",
        expenses,
        "total",
        before + expenses,
        "new people with errors",
        targeted,
        "paired",
        len(grids),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for k, v in (
        ("cache", "outputs/c_external_200m/capital"),
        ("previous-optical", "outputs/c_effectiveness_1119/capital_four"),
        ("previous-phones", "outputs/c_effectiveness_1119/capital10_phones"),
        ("dest", "outputs/c_sumedipose_200m/capital"),
    ):
        p.add_argument("--" + k, type=Path, default=ROOT / v)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--fetch", action="store_true")
    run(p.parse_args())
