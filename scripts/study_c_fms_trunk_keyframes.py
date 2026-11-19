"""Compare generic trunk alignment on the exact expert-rated FMS push-up photos."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from math import acos, degrees, hypot, isfinite
from pathlib import Path

from fetch_c_fms_keyframes import (
    KEYFRAMES,
    SIZE,
    archive_index,
    digest,
    extract_rar_member,
)
from fetch_c_fms_timed_pilot import EVIDENCE, selection
from study_c_fms_keyframe_depth import metrics
from study_c_side_pushups import ROOT, read, sha256, write_json

PLAN = ROOT / "configs/c_fms_trunk_keyframe_pilot.json"
PATTERN = rb"FMS-Keyframes/m11/(front_s\d{2}_m11_\d{14}_e\d+_i\d+_r\d+\.jpg)"


def acquire(cache, out):
    if out.exists():
        raise FileExistsError(out)
    members, _ = archive_index(cache, PATTERN)
    rows = [r for r in selection() if r["task"] == "trunk_expert"]
    if sum(members[r["image"]][1] - members[r["image"]][0] + 1 for r in rows) != 922712:
        raise ValueError("Unexpected expert-frame selection")

    def extract(row):
        name = row["image"]
        a, b, hdr = members[name]
        jpg, packed = extract_rar_member(
            cache / "ranges" / f"{a}-{b}.bin",
            KEYFRAMES,
            SIZE,
            (a, b),
            digest(hdr),
            "FMS-Keyframes/m11/" + name,
        )
        if not jpg.startswith(bytes.fromhex("ffd8")) or not jpg.endswith(
            bytes.fromhex("ffd9")
        ):
            raise ValueError("Incomplete expert JPG")
        path = cache / "images" / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(jpg)
        return {
            "image": name,
            "person": row["person"],
            "source_view": row["view"],
            "reference": row["reference"],
            "image_sha256": digest(jpg),
            "packed_sha256": packed,
            "range": [a, b],
            "status": "paired",
        }

    with ThreadPoolExecutor(3) as pool:
        result = list(pool.map(extract, rows))
    write_json(
        out,
        {
            "selected_keyframes": result,
            "plan_sha256": sha256(PLAN),
            "new_bytes": 922712,
        },
    )


def angle(points, side, size):
    joints = [points.get(str(j + side)) for j in (11, 23, 27)]
    if any(p is None for p in joints):
        return None, None
    conf = min(min(p[2:]) for p in joints)
    if not all(
        all(isfinite(x) for x in p)
        and min(p[:2]) >= 0
        and max(p[:2]) <= 1
        and p[2] >= 0.6
        and p[3] >= 0.5
        for p in joints
    ):
        return None, conf
    a, h, k = [(p[0] * size[0], p[1] * size[1]) for p in joints]
    u, v = (a[0] - h[0], a[1] - h[1]), (k[0] - h[0], k[1] - h[1])
    lu, lv = hypot(*u), hypot(*v)
    if min(lu, lv) < 5:
        return None, conf
    return degrees(
        acos(max(-1.0, min(1.0, (u[0] * v[0] + u[1] * v[1]) / (lu * lv))))
    ), conf


def prepare_view_review(index, cache, out):
    from PIL import Image, ImageDraw

    if out.exists():
        raise FileExistsError(out)
    ordered = sorted(read(index)["selected_keyframes"], key=lambda r: r["image_sha256"])
    canvas = Image.new("RGB", (1440, 780), "white")
    draw = ImageDraw.Draw(canvas)
    for i, entry in enumerate(ordered):
        p = cache / "images" / entry["image"]
        if sha256(p) != entry["image_sha256"]:
            raise ValueError("Review image hash mismatch")
        with Image.open(p) as src:
            w, h = src.size
            # The floor movement occupies the lower center. Keep the full view above its crop.
            full = src.convert("RGB")
            full.thumbnail((360, 176))
            zoom = src.crop(
                (int(0.23 * w), int(0.43 * h), int(0.82 * w), int(0.95 * h))
            )
            zoom.thumbnail((360, 181))
        x, y = (i % 4) * 360, (i // 4) * 390
        canvas.paste(full, (x, y))
        canvas.paste(zoom, (x, y + 177))
        draw.text((x + 5, y + 361), chr(ord("A") + i), fill="black")
    canvas.save(out)


def measure(index, poses, visual, out):
    if out.exists():
        raise FileExistsError(out)
    desc = read(index)
    camera = read(poses)
    review = read(visual)
    if (
        desc["plan_sha256"] != sha256(PLAN)
        or camera["index_sha256"] != sha256(index)
        or review["plan_sha256"] != sha256(PLAN)
    ):
        raise ValueError("Mismatched annotation or detector index")
    grades = {r["image_sha256"]: r for r in review["rows"]}
    obs = {r["image"]: r for r in camera["rows"]}
    rows = []
    for entry in desc["selected_keyframes"]:
        shot = obs.pop(entry["image"])
        mark = grades.pop(entry["image_sha256"])
        if shot["image_sha256"] != entry["image_sha256"]:
            raise ValueError("Image pair mismatch")
        sides = [
            angle(shot["joints_xy_visibility_presence"], s, shot["width_height"])
            for s in (0, 1)
        ]
        near = max(
            (0, 1), key=lambda s: sides[s][1] if sides[s][1] is not None else -1.0
        )

        def grade(v):
            if v is None:
                return "unknown"
            if v >= 165:
                return "pass"
            if v <= 150:
                return "fail"
            return "unknown"

        verdict = grade(sides[near][0])
        admissible = (
            mark["view"] == "side"
            and mark["support"] == "palms_toes"
            and mark["clear_points"]
        )
        rows.append(
            {
                **entry,
                "visual": mark,
                "primary_side": near,
                "angles_deg": [v[0] for v in sides],
                "left": grade(sides[0][0]),
                "right": grade(sides[1][0]),
                "primary": verdict,
                "view_and_support": verdict if admissible else "unknown",
            }
        )
    if obs or grades or len(rows) != 8:
        raise ValueError("Incomplete expert comparison")
    write_json(
        out,
        {
            "plan_sha256": sha256(PLAN),
            "pose_sha256": sha256(poses),
            "review_sha256": sha256(visual),
            "rows": rows,
            "metrics": {
                k: metrics(rows, k)
                for k in ("primary", "left", "right", "view_and_support")
            },
        },
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="mode", required=True)
    c = sub.add_parser("fetch")
    c.add_argument("--cache", type=Path, required=True)
    v = sub.add_parser("prepare-review")
    v.add_argument("--cache", type=Path, required=True)
    v.add_argument(
        "--index", type=Path, default=EVIDENCE / "fms_trunk_frame_index.json"
    )
    e = sub.add_parser("evaluate")
    for name, file in (
        ("index", "fms_trunk_frame_index"),
        ("poses", "fms_trunk_frame_pose"),
        ("visual", "fms_trunk_frame_review"),
    ):
        e.add_argument("--" + name, type=Path, default=EVIDENCE / (file + ".json"))
    for p in (c, e, v):
        p.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    if a.mode == "fetch":
        acquire(a.cache, a.out)
    elif a.mode == "prepare-review":
        prepare_view_review(a.index, a.cache, a.out)
    else:
        measure(a.index, a.poses, a.visual, a.out)
