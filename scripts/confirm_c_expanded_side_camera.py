"""Check a second phone against the frozen optical intervals from the expanded frontal cohort."""

import argparse
from collections import defaultdict
from pathlib import Path

import numpy as np

from c_squat_optical_pelvis import capture_reference
from confirm_c_capital10_phone_knees import phone, view_clock
from confirm_c_external_squat import optical_data
from fetch_c_external_motion import (
    EVIDENCE,
    OLD,
    PHONE,
    CachedRanges,
    capital_entries,
    compressed_lines,
    ledger,
    prefix,
    publish,
    urls_for,
)
from study_c_continuous_leg_optics import smooth_supported
from study_c_dual_squat import DIMS
from study_c_frontal_knee_alignment import RULES
from study_c_paired_leg_training import score
from study_c_profile_knee_transfer import (
    clock,
    gap,
    pixel_joints,
    profile_angles,
    screen,
)
from study_c_side_pushups import ROOT, load_config, read, sha256, write_json
from study_c_temporal_optical_knees import signed_comparison

PLAN = ROOT / "configs/c_expanded_squat_side_camera.json"


def acquire(cache, directory, out):
    cfg = read(PLAN)
    entries = capital_entries(directory, PHONE)
    archive = read(OLD / "dual_sources.json")[PHONE]
    source = CachedRanges(
        urls_for(19720803, PHONE),
        archive["bytes"],
        cache / "ranges" / PHONE,
        cfg["capital_archive_limit"],
    )
    members = {}
    for person, seconds in cfg["people_seconds"].items():
        name = f"03_markerless_data/{person}/side/Squat.csv"
        destination = cache / "second_phone" / name
        try:
            data = prefix(
                compressed_lines(source, *entries[name], name), False, seconds
            )
        except ValueError as exc:
            if str(exc) != "Registered source budget exhausted":
                raise
            break
        publish(destination, data)
        members[person] = dict(
            member=destination.relative_to(cache).as_posix(),
            seconds=seconds,
            bytes=len(data),
            sha256=sha256(destination),
        )
    blocks = ledger(cache / "ranges")
    write_json(
        out,
        dict(
            plan_sha256=sha256(PLAN),
            members=members,
            blocks=blocks,
            not_acquired=sorted(set(cfg["people_seconds"]) - members.keys()),
            unique_source_bytes=sum(r["bytes"] for r in blocks.values()),
        ),
    )


def evaluate(cache, manifest, out):
    rules = load_config(RULES).rules
    source = read(manifest)
    if source["plan_sha256"] != sha256(PLAN):
        raise ValueError("Side-phone selection differs from the plan")
    by_person = {}
    for person, meta in source["members"].items():
        p = cache / meta["member"]
        if sha256(p) != meta["sha256"]:
            raise ValueError("Side phone file changed")
        raw = phone(p, person, "side", meta["seconds"])
        tag = {"06": "additional", "08": "additional", "16": "late", "15": "new"}[
            person
        ]
        suffix = "optical_sources" if tag == "new" else "optical"
        optics = read(EVIDENCE / f"capital_{tag}_{suffix}.json")["members"][person]
        signals, height = optical_data(cache, optics, meta["seconds"])
        qa, _ = view_clock(raw, height, rules)
        by_person[person] = raw, signals, qa
    rows = []
    for tag in ("new", "late", "additional"):
        paired = read(EVIDENCE / f"capital_{tag}_pairs.json")
        for r in paired["rows"]:
            person = r["person"].split("/")[1]
            a, b = r["frames"]
            lo, hi = r["optical_frames"]
            if (hi - lo + 1) != 4 * (b - a + 1) or lo % 4:
                raise ValueError("Frozen optical/phone sampling grid changed")
            time = clock(a, b)
            methods, side_frames = {}, None
            angles = [np.full((len(time), 2), np.nan)] * 2
            marked = np.zeros(len(time), dtype=int)
            if person in by_person:
                raw, signals, qa = by_person[person]
                ref, sign, _ = capture_reference(signals, lo, hi, 120, rules)
                if ref["anatomical"]["agreement"]["verdict"] != r["reference"]:
                    raise ValueError("Side revisit changed the independent reference")
                marked = sign[::4]
                if qa["accepted"]:
                    start = lo // 4 - qa["lag_frames"]
                    end = start + len(time)
                    if start >= 0 and end <= len(raw):
                        side_frames = [start, end - 1]
                        angles = profile_angles(
                            *pixel_joints(raw[start:end], DIMS[-1], False)
                        )
            else:
                # Retain the original signed mask for an unacquired phone.
                sample_frames = np.arange(lo, hi + 1, 4)
                for window in r["signed_reference"]:
                    start, _, end = window["frames"]
                    marked[(sample_frames >= start) & (sample_frames <= end)] = {
                        "left": -1,
                        "right": 1,
                    }[window["side"]]
            for name, values in zip(("all", "separated"), angles, strict=True):
                pred = screen(gap(smooth_supported(values)), time, rules)
                methods[name] = {**pred, **signed_comparison(pred, marked, time, rules)}
                if (
                    methods[name]["native_reference_active_camera_frames"]
                    != r["methods"]["clean/0.60"][
                        "native_reference_active_camera_frames"
                    ]
                ):
                    raise ValueError("Reference time grid changed")
            rows.append(
                dict(
                    person=r["person"],
                    cohort=tag,
                    frames=[a, b],
                    side_frames=side_frames,
                    optical_frames=[lo, hi],
                    reference=r["reference"],
                    **methods,
                )
            )
    groups = defaultdict(list)
    for row in rows:
        for key in ("all", row["person"], row["cohort"]):
            groups[key].append(row)
    tables = {
        k: {name: score(g, name) for name in ("all", "separated")}
        for k, g in groups.items()
    }
    write_json(
        out,
        dict(
            plan_sha256=sha256(PLAN),
            manifest_sha256=sha256(manifest),
            clocks={k: v[2] for k, v in by_person.items()},
            rows=rows,
            tables=tables,
        ),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("task", choices=("fetch", "evaluate"))
    p.add_argument("--directory-cache", type=Path)
    p.add_argument("--cache", type=Path, required=True)
    p.add_argument("--manifest", type=Path)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    if a.out.exists():
        raise FileExistsError(a.out)
    if a.task == "fetch":
        acquire(a.cache, a.directory_cache, a.out)
    else:
        evaluate(a.cache, a.manifest, a.out)
