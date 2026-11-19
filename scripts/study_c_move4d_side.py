"""Evaluate every definite torso reference in a registered panel with its single side-view detections."""

import argparse
from pathlib import Path

from study_c_grouped_floor import score
from study_c_move4d import EVIDENCE, ROOT, native_views, table
from study_c_side_pushups import load_config, read, sha256, write_json


def run(cache, selection, out, aligned=False):
    if out.exists():
        raise FileExistsError(out)
    ref = read(selection)
    cfg = load_config(ROOT / "configs/experimental_shoulder_travel.json").rules
    results = []
    sources = {}
    people = sorted(
        {r["person"] for r in ref["rows"] if r["truth"]["torso"] in ("pass", "fail")}
    )
    block_two = set(people) == {"011", "012"}
    if not block_two and set(people) != {"002", "006", "007"}:
        raise ValueError("Unexpected registered subject panel")
    if block_two and not aligned:
        raise ValueError("Second block requires the verified camera mapping")
    for person in people:
        path = cache / (
            f"views_aligned_{person}.json" if aligned else f"views_{person}.json"
        )
        views = read(path)
        kp_file = next(cache.glob(f"TDB_{person}_*__SQUATS__KP3D.trc"))
        if list(views["views"]) != ["side"] or views[
            "filename"
        ] != kp_file.name.replace("__KP3D.trc", "__KP2D.json"):
            raise ValueError("Unexpected single-camera source")
        _, kp, hz = table(kp_file, ref["sources"])
        sources[person] = {
            "filename": views["filename"],
            "camera": views["views"]["side"],
            "sha256": sha256(path),
            "original_sha256": views["file_sha256"],
        }
        absent = {
            r["frame"]: r["source_absence"]
            for r in views["records"]
            if r.get("source_absence")
        }
        if absent:
            sources[person]["confirmed_missing_source_rows"] = {
                str(k): v for k, v in absent.items()
            }
        reps = [
            r
            for r in ref["rows"]
            if r["person"] == person and r["truth"]["torso"] in ("pass", "fail")
        ]
        expected = {i for r in reps for i in range(r["first"], r["last"] + 1)}
        if {r["frame"] for r in views["records"]} != expected or len(
            views["records"]
        ) != len(expected):
            raise ValueError("Source coverage differs from the registered study")
        for r in reps:
            a, b = r["first"], r["last"]
            output = native_views(views, a, b, kp[a : b + 1], hz, cfg, [])
            results.append(
                {
                    "person": person,
                    "first": a,
                    "last": b,
                    "truth": r["truth"],
                    "virtual_camera": output,
                }
            )

    def metrics(key):
        return score(
            [r["truth"][key] for r in results],
            [r["virtual_camera"][key] for r in results],
            ("pass", "fail"),
        )

    bundle = {
        "selection_sha256": sha256(selection),
        "plan_sha256": sha256(
            ROOT
            / "configs"
            / (
                "c_move4d_camera_confirmation.json"
                if block_two
                else "c_move4d_followup.json"
            )
        ),
        "sources": sources,
        "rows": results,
        "metrics": {k: metrics(k) for k in ("torso", "depth")},
    }
    if aligned:
        bundle["camera_plan_sha256"] = sha256(
            ROOT / "configs/c_move4d_camera_order.json"
        )
    write_json(out, bundle)
    print({k: v["confusion"] for k, v in bundle["metrics"].items()})


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cache", required=True, type=Path)
    p.add_argument("--selection", type=Path, default=EVIDENCE / "move4d_first.json")
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--aligned", action="store_true")
    args = p.parse_args()
    run(args.cache, args.selection, args.out, args.aligned)
