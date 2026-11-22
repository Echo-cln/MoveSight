"""Compare signed hip deflection at externally reviewed floor errors with the normal controls."""

import argparse
from pathlib import Path

import numpy as np
from capture_c_floor_relative_depth import (
    external_identity,
    external_inputs,
    load_depths,
)
from study_c_external_floor_panels import EVIDENCE, floor
from study_c_floor_causal_posture import joints
from study_c_floor_relative_depth import geometry
from study_c_upper_arm import CONFIG


def sustained_peak(times, values):
    """Highest deflection continuously supported for 100 ms in the source display clock."""
    best = None
    for i in range(len(times)):
        if values[i] is None:
            continue
        current = values[i]
        for j in range(i + 1, len(times)):
            if values[j] is None or times[j] - times[j - 1] > 100:
                break
            current = min(current, values[j])
            if times[j] - times[i] >= 100:
                if best is None or current > best[0]:
                    best = (float(current), i, j)
                break
    return best


def run(out):
    rows = []
    for name, review, poses, depths in (
        ("ucf", "ucf_blind_review", "ucf_external_poses", "ucf_relative_depths"),
        ("hmdb", "hmdb_blind_review", "hmdb_external_poses", "hmdb_relative_depths"),
        (
            "ucf_target",
            "ucf_hip_group_review",
            "ucf_hip_group_poses",
            "ucf_hip_group_depths",
        ),
    ):
        review, poses, depths = (
            EVIDENCE / (review + ".json"),
            EVIDENCE / (poses + ".jsonl.gz"),
            EVIDENCE / (depths + ".jsonl.gz"),
        )
        labels = floor.read(review)["clips"]
        zz = load_depths(depths, external_identity(review, poses))
        for _, k, c, frames, _ in external_inputs(review, poses):
            a, b = frames[0][0], frames[-1][0]
            rep = next(
                r for r in labels[k]["reps"] if (a, b) == (r["first"], r["last"])
            )
            if (
                c.get("ucf_scene")
                or rep.get("overlap")
                or rep["trunk"] not in ("straight", "sag")
            ):
                continue
            side, turn, observed = floor.side_and_turn(
                frames, c, floor.load_config(CONFIG).rules
            )
            t = np.array([f[1] for f in frames])
            row = {
                "source": name,
                "clip": k,
                "frames": [a, b],
                "reference": rep["trunk"],
                "visual_bottom": rep["bottom"],
                "camera_bottom": turn,
                "selected_side": ("left", "right")[side],
                "evidence": {},
            }
            for limb, s in (("selected", side), ("other", 1 - side)):
                offsets = {"image": [], "relative_depth": []}
                ids = [j + s for j in (11, 23, 27)]
                for f, pts in zip(frames, observed, strict=True):
                    xy = joints(f, pts, s)
                    stamp, z = zz[k, f[0]]
                    if stamp != f[1]:
                        raise ValueError("Depth clock differs")
                    xyz = (
                        np.column_stack((xy, [z[j] for j in ids]))
                        if xy is not None and all(j in z for j in ids)
                        else None
                    )
                    for field, v in (("image", xy), ("relative_depth", xyz)):
                        g = geometry(v) if v is not None else None
                        offsets[field].append(float(g[0]) if g is not None else None)
                for field, v in offsets.items():
                    tag = limb + "/" + field
                    peak = sustained_peak(t, v)
                    row["evidence"][tag] = {
                        "valid": sum(x is not None for x in v),
                        "review_frames": {
                            str(i): v[i - a] for i in rep["trunk_frames"]
                        },
                        "at_visual_bottom": v[rep["bottom"] - a],
                        "peak_100ms": peak[0] if peak else None,
                        "peak_frames": [frames[peak[1]][0], frames[peak[2]][0]]
                        if peak
                        else None,
                    }
            rows.append(row)
    normal = [r for r in rows if r["reference"] == "straight"]
    for r in rows:
        if r["reference"] != "sag":
            continue
        for k, measurement in r["evidence"].items():
            control = [
                c["evidence"][k]["peak_100ms"]
                for c in normal
                if c["evidence"][k]["peak_100ms"] is not None
            ]
            peak = measurement["peak_100ms"]
            measurement["measurable_normal_controls"] = len(control)
            measurement["normal_controls_with_at_least_this_peak"] = (
                sum(v >= peak for v in control) if peak is not None else None
            )
    floor.write_json(
        out,
        {
            "scope": "Retrospective diagnosis of these same external errors. Positive is downward in the image, normalized by horizontal shoulder-to-ankle distance. Split the selected, better-visible side from the other. Controls are complete independent intervals, not verified independent people. The comparison applies to thresholding this scalar alone.",
            "rows": rows,
        },
    )
    for r in rows:
        if r["reference"] == "sag":
            print(
                r["source"],
                r["clip"],
                r["frames"],
                [
                    (
                        k,
                        round(v["peak_100ms"], 4)
                        if v["peak_100ms"] is not None
                        else None,
                        v["normal_controls_with_at_least_this_peak"],
                        v["measurable_normal_controls"],
                    )
                    for k, v in r["evidence"].items()
                ],
            )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    if a.out.exists():
        raise FileExistsError(a.out)
    run(a.out)
