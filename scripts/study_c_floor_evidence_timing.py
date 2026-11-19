"""Align emitted evidence windows with sparse, pre-existing visual support frames in the original clock."""

import argparse
from pathlib import Path
from statistics import median

from replay_c_grouped_range import ROOT
from study_c_side_pushups import read, write_json
from study_c_upper_arm import clips

EVIDENCE = ROOT / "docs/C/evidence"


def measure(span, targets):
    a, b = span
    if not targets or b < a:
        raise ValueError("Invalid localization target/window")
    return {
        "window_ms": [a, b],
        "target_pts_ms": targets,
        "window_length_ms": b - a,
        "nearest_window_distance_ms": min(max(a - t, 0, t - b) for t in targets),
        "nearest_midpoint_distance_ms": min(abs(0.5 * (a + b) - t) for t in targets),
    }


def study(out):
    if out.exists():
        raise FileExistsError(out)
    final = {
        (r["clip"], r["first"]): r
        for r in read(EVIDENCE / "effectiveness/floor_public.json")["repetitions"]
    }
    trunk = {
        r["clip"]: r
        for r in read(EVIDENCE / "camera_followup/floor_results.json")["results"]
    }
    rows = {"range": [], "trunk_late": []}
    for panel, key, person, _, frames, reps, offset in clips():
        if panel == "mmfit":
            continue
        for r in reps:
            f = final[key, r["first"]]
            detail = {
                "clip": key,
                "person": person,
                "first": r["first"],
                "last": r["last"],
            }
            if r["range"] == "shallow":
                item = {
                    **detail,
                    "output": f["public_final"],
                    "reference_frame": r["bottom"],
                }
                if f["public_final"] == "fail":
                    item["timing"] = measure(
                        f["evidence_ms"], [frames[r["bottom"] - offset][1]]
                    )
                rows["range"].append(item)
            if panel == "late" and r["trunk"] in ("sag", "pike"):
                result = trunk[key]["checks"]["pushup_trunk_control"]
                item = {
                    **detail,
                    "subtype": r["trunk"],
                    "output": result["verdict"],
                    "reference_frames": r["trunk_frames"],
                }
                if result["verdict"] == "fail":
                    pts = [frames[i - offset][1] for i in r["trunk_frames"]]
                    item["timing"] = measure(result["evidence_ms"], pts)
                rows["trunk_late"].append(item)
    summaries = {}
    for k, items in rows.items():
        timed = [i["timing"] for i in items if "timing" in i]
        summaries[k] = {
            "positive_reps": len(items),
            "localized": len(timed),
            "within_window": sum(i["nearest_window_distance_ms"] == 0 for i in timed),
            **{
                "median_" + field: median(i[field] for i in timed) if timed else None
                for field in (
                    "window_length_ms",
                    "nearest_midpoint_distance_ms",
                    "nearest_window_distance_ms",
                )
            },
        }
    write_json(
        out,
        {
            "scope": "Range uses the final public full-data fit, trunk uses the earlier 25-repetition geometric profile. Lowest-frame and sparse support-frame proximity are measurable; true first onset was not continuously annotated.",
            "summary": summaries,
            "rows": rows,
        },
    )
    print(summaries)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    study(p.parse_args().out)
