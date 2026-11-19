"""Verify published hip-centre formulae against squat landmarks from existing 4D scans."""

import argparse
from collections import Counter
from pathlib import Path

import numpy as np
from c_squat_optical_pelvis import pelvis_gaps, signed_evidence
from study_c_frontal_knee_alignment import RULES
from study_c_move4d import EVIDENCE, LEGS, table
from study_c_rotation_order import band, knee_gap
from study_c_side_pushups import ROOT, load_config, read, sha256, write_json

PLAN = ROOT / "configs/c_ankle_grounded_inverse.json"


def scan_joints(points, names):
    def pair(marker):
        indices = [names.index(s + "_" + marker) for s in ("Lt", "Rt")]
        return points[:, indices] * 1000

    pelvis = np.concatenate((pair("ASIS"), pair("PSIS")), axis=1)
    knee = 0.5 * (pair("Femoral_Lateral_Epicn") + pair("Femoral_Medial_Epicn"))
    ankle = 0.5 * (pair("Lateral_Malleolus") + pair("Medial_Malleolus"))
    return pelvis, knee, ankle


def study(first_cache, second_cache, out):
    if out.exists():
        raise FileExistsError(out)
    rules = load_config(RULES).rules
    recordings, reps = [], []
    for cache, fixture in (
        (first_cache, "move4d_first_aligned.json"),
        (second_cache, "move4d_second.json"),
    ):
        previous = read(EVIDENCE / fixture)
        manifest = read(cache / "manifest.json")
        for person, record in sorted(previous["screening"].items()):
            path = next(cache.glob(f"TDB_{person}_*__SQUATS__AL.trc"))
            native = path.with_name(path.name.replace("__AL", "__KP3D"))
            names, points, hz = table(path, manifest)
            _, kp, other_hz = table(native, manifest)
            if len(kp) != len(points) or hz != other_hz:
                raise ValueError(
                    "Scan and separately triangulated poses have different clocks"
                )

            pelvis, knee, ankle = scan_joints(points, names)
            signals, size = pelvis_gaps(pelvis, knee, ankle, 1)
            ref = np.stack([signals["bell"], signals["harrington"]])
            model = knee_gap(kp[:, LEGS])
            full, optical = signed_evidence(ref, 0, hz, rules)
            _, other = signed_evidence(model, 0, hz, rules)
            covered = np.zeros(len(points), bool)
            for a, _, b in record["complete_cycles"]:
                covered[a : b + 1] = True
                old = next(
                    r
                    for r in previous["rows"]
                    if r["person"] == person and r["first"] == a and r["last"] == b
                )
                estimates = {
                    k: signed_evidence(signals[k][a : b + 1], a, hz, rules)[0]
                    for k in ("bell", "harrington")
                }
                agreement, _ = signed_evidence(ref[:, a : b + 1], a, hz, rules)
                for k in ("midpoint", "anterior", "posterior"):
                    if (
                        band(
                            signals[k][a : b + 1],
                            np.arange(b - a + 1) * 1000 / hz,
                            rules,
                        )["verdict"]
                        != old["references"]["symmetry"][k]["verdict"]
                    ):
                        raise ValueError("Original scan reference changed")
                reps.append(
                    {
                        "person": person,
                        "frames": [a, b],
                        "original_four_anchor_consensus": old["truth"]["symmetry"],
                        "estimates": estimates,
                        "agreement": agreement,
                    }
                )
            windows = []
            for w in full["windows"]:
                a, _, b = w["frames"]
                sl = slice(a, b + 1)
                windows.append(
                    {
                        **w,
                        "inside_complete_cycle_frames": int(covered[sl].sum()),
                        "same_side_triangulated_frames": int(
                            (other[sl] == optical[sl]).sum()
                        ),
                        "opposite_side_triangulated_frames": int(
                            (other[sl] * optical[sl] < 0).sum()
                        ),
                    }
                )
            recordings.append(
                {
                    "person": person,
                    "sha256": [sha256(path), sha256(native)],
                    "frames": len(points),
                    "scored_cycle_frames": int(covered.sum()),
                    "pelvis": size,
                    "agreement_windows": windows,
                }
            )
    write_json(
        out,
        {
            "plan_sha256": sha256(PLAN),
            "recordings": recordings,
            "complete_cycles": reps,
            "complete_counts": dict(Counter(r["agreement"]["verdict"] for r in reps)),
        },
    )
    print(
        len(recordings),
        len(reps),
        Counter(r["agreement"]["verdict"] for r in reps),
        [
            (r["person"], len(r["agreement_windows"]))
            for r in recordings
            if r["agreement_windows"]
        ],
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--first-cache", required=True, type=Path)
    parser.add_argument("--second-cache", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    study(args.first_cache, args.second_cache, args.out)
