"""Join four FMS squats using the publisher's per-frame correspondence and both native clocks."""

import argparse
import csv
from pathlib import Path

import numpy as np
from fetch_c_fms_four_frontal import PEOPLE, PLAN
from screen_c_fms_bilateral_knees import knee
from study_c_continuous_leg_optics import EVIDENCE
from study_c_fms_timed_depth import SOURCES, native_data
from study_c_frontal_knee_alignment import RULES, marked_sides, signed_runs
from study_c_side_pushups import load_config, read, sha256, write_json
from study_c_signed_knee_gap import verdict


def integer(s):
    if not s:
        return None
    v = float(s)
    if not v.is_integer():
        raise ValueError("Noninteger frame or microsecond value")
    return int(v)


def native(path, parent, digest):
    return native_data({"member": {"name": path.name}, "json_sha256": digest}, parent)


def legs(frames, identity):
    pts = np.array([[knee(f, (18, 19, 20)), knee(f, (22, 23, 24))] for f in frames])
    return pts if identity else np.full_like(pts, np.nan)


def finite_values(v):
    return [float(x) if np.isfinite(x) else None for x in v]


def low_anchor(rows, first_mid, stable_ms):
    """Select a side-only control near the first side-sensor event."""
    options = []
    for j, item in enumerate(rows):
        start = item["side_usec"]
        for k in range(j, len(rows)):
            r = rows[k]
            if (
                r["front_id"] is None
                or r["side_gap"] is None
                or abs(r["side_gap"]) > 8
                or (k > j and r["ideal"] != rows[k - 1]["ideal"] + 1)
            ):
                break
            if round(r["side_usec"] / 1000) - round(start / 1000) >= stable_ms:
                options.append((abs((start + r["side_usec"]) / 2000 - first_mid), j, k))
                break
    if not options:
        return []
    _, j, k = min(options)
    return [r["front_ordinal"] for r in rows[j : k + 1]]


def join_person(cache, item, side_item, old, rules):
    p = item["person"]
    record = item["front_skeleton"]
    path = cache / "four" / "trajectories" / Path(record["name"]).name
    front, fids, fus, fbody = native(path, cache / "four", record["unpacked_sha256"])
    side, sids, sus, sbody = native_data(side_item, cache)
    tfront = np.rint(np.array(fus) / 1000).astype(int)
    tside = np.rint(np.array(sus) / 1000).astype(int)
    fa, sa = legs(front, fbody), legs(side, sbody)
    fg, sg = fa[:, 0] - fa[:, 1], sa[:, 0] - sa[:, 1]
    sw, fw = signed_runs(sg, tside, rules), signed_runs(fg, tfront, rules)
    if sw != [{k: w[k] for k in ("ms", "more_flexed")} for w in old["signed_windows"]]:
        raise ValueError("Original side selection changed")
    sactive, factive = marked_sides(sw, tside), marked_sides(fw, tfront)
    tip = cache / "four" / "clock" / f"{p}_m01.csv"
    if sha256(tip) != item["frame_correspondence"]["unpacked_sha256"]:
        raise ValueError("Different author clock file")
    with tip.open(encoding="utf-8-sig", newline="") as stream:
        table = [
            {k: integer(v) for k, v in row.items()} for row in csv.DictReader(stream)
        ]
    if [r["idea_frame_num"] for r in table] != list(range(len(table))):
        raise ValueError("Invalid master time axis")
    for cam, ids, times in (("front", fids, fus), ("side", sids, sus)):
        source = {
            r[cam + "_frame_id"]: r[cam + "_frame_timestamp_usec"]
            for r in table
            if r[cam + "_frame_id"] is not None
        }
        if any(source.get(i) != ts for i, ts in zip(ids, times, strict=True)):
            raise ValueError(
                "Skeleton timestamp disagrees with the camera correspondence"
            )
        if sum(r[cam + "_frame_id"] is not None for r in table) != len(source):
            raise ValueError("Duplicate source camera id")
    find_s = {i: j for j, i in enumerate(sids)}
    find_f = {i: j for j, i in enumerate(fids)}
    rows = []
    for m in table:
        si, fi = m["side_frame_id"], m["front_frame_id"]
        if si not in find_s:
            continue
        j, k = find_s[si], find_f.get(fi)
        clock_difference = (
            m["front_no_offset_timestamp_usec"] - m["side_no_offset_timestamp_usec"]
            if k is not None
            else None
        )
        rows.append(
            {
                "ideal": m["idea_frame_num"],
                "side_id": si,
                "side_usec": sus[j],
                "side_ordinal": j + 1,
                "side_legs_deg": finite_values(sa[j]),
                "side_gap": finite_values(sg[j : j + 1])[0],
                "side_active": int(sactive[j]),
                "front_id": fi if k is not None else None,
                "front_ordinal": k + 1 if k is not None else None,
                "front_usec": fus[k] if k is not None else None,
                "front_legs_deg": finite_values(fa[k]) if k is not None else None,
                "front_gap": finite_values(fg[k : k + 1])[0] if k is not None else None,
                "front_active": int(factive[k]) if k is not None else None,
                "corrected_clock_difference_usec": clock_difference,
            }
        )
    if [r["side_id"] for r in rows] != sids:
        raise ValueError("Missing or reordered episode rows")
    windows = []
    for w in sw:
        a, _, c = w["ms"]
        members = [r for r in rows if a <= round(r["side_usec"] / 1000) <= c]
        sign = 1 if w["more_flexed"] == "right" else -1
        common = np.full(len(sg), np.nan)
        for r in members:
            if r["front_active"] == sign:
                common[find_s[r["side_id"]]] = sg[find_s[r["side_id"]]]
        windows.append(
            {
                **w,
                "side_frames": [r["side_id"] for r in members],
                "front_ordinals": [
                    r["front_ordinal"]
                    for r in members
                    if r["front_ordinal"] is not None
                ],
                "front_same_side_frames": sum(
                    r["front_active"] == sign for r in members
                ),
                "front_opposite_side_frames": sum(
                    r["front_active"] == -sign for r in members
                ),
                "front_native_supported_frames": sum(
                    r["front_gap"] is not None for r in members
                ),
                "confirmed_same_side_periods": signed_runs(common, tside, rules),
            }
        )
    idx, frame = side_item["source_frame_indices"]
    if rows[idx - 1]["side_id"] != frame:
        raise ValueError("Expert frame mismatch")
    expert = rows[idx - 1]["front_ordinal"]
    low = low_anchor(rows, sw[0]["ms"][1], rules.stable_window_ms)
    raw = [
        r["corrected_clock_difference_usec"]
        for r in rows
        if r["corrected_clock_difference_usec"] is not None
    ]
    return {
        "person": p,
        "side_member": side_item["member"]["name"],
        "front_member": record["name"],
        "front_count": len(front),
        "front_ids": fids,
        "front_times_usec": fus,
        "side_count": len(side),
        "matched_frames": len(raw),
        "max_abs_clock_difference_usec": max(abs(v) for v in raw) if raw else None,
        "front_identity_consistent": fbody,
        "side_identity_consistent": sbody,
        "side_band": verdict(sg, tside, rules),
        "front_band": verdict(fg, tfront, rules),
        "front_signed_runs": fw,
        "tested_side_windows": windows,
        "expert_front_ordinal": expert,
        "low_control_ordinals": low,
        "rows": rows,
    }


def run(cache, index, out):
    if out.exists():
        raise FileExistsError(out)
    items = read(index)
    if items["plan_sha256"] != sha256(PLAN):
        raise ValueError("Acquisition plan changed")
    sides = {
        r["person"]: r for r in read(SOURCES)["rows"] if r["task"] == "squat_expert"
    }
    old_file = EVIDENCE / "frontal_knee_alignment.json"
    prior = {r["person"]: r for r in read(old_file)["fms"]["rows"]}
    rules = load_config(RULES).rules
    if [r["person"] for r in items["people"]] != list(PEOPLE):
        raise ValueError("Wrong study population")
    rows = [
        join_person(cache, r, sides[r["person"]], prior[r["person"]], rules)
        for r in items["people"]
    ]
    write_json(
        out,
        {
            "plan_sha256": sha256(PLAN),
            "prior_side_sha256": sha256(old_file),
            "clock_index_sha256": sha256(index),
            "time_source": "Publisher frame number correspondence CSV. Signed gap = left minus right internal knee angle.",
            "people": rows,
        },
    )
    for r in rows:
        print(
            r["person"],
            r["side_count"],
            r["front_count"],
            r["matched_frames"],
            r["max_abs_clock_difference_usec"],
            r["side_band"],
            r["front_band"],
            [
                (w["front_same_side_frames"], len(w["side_frames"]))
                for w in r["tested_side_windows"]
            ],
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cache", type=Path, required=True)
    p.add_argument("--index", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    run(a.cache, a.index, a.out)
