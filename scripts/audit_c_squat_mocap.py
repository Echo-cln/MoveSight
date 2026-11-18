"""Compare two original-camera projections with synchronized raw REHAB24 squat geometry."""
import argparse
import csv
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from movesight.coaching.config import load_config
from movesight.coaching.geometry import angle_degrees, projected_angle_observable
from movesight.coaching.io import write_json, write_jsonl
from compare_c_trunk_views import angles_3d, consensus, cross_table, verify, MATCHED, REHAB
from validate_c_ec3d import anatomical_planes, whole_rep

SOURCES = {"cam17": ("a42bdab006483e68aaf6ea441af3ada0bafe122ce2574f5121b6ca23ba9bcbdc", "2fbb1e0d"),
           "cam18": ("12ef64c5a0bb8d777b4a5e1c8ada5baf38232ea294c79fe08df7aba8b53c53dc", "0f9fec95"),
           "3d": ("280a0aa0819c25180bf2e8a25c31fc7ee55f68ea839f15afbe1146f15a320d05", "51e2b4b7")}
LEGS = ([16, 17, 18], [21, 22, 23])


def torso(points, first, cfg):
    sides = {}
    for side, (shoulder, hip) in {"left": (7, 16), "right": (12, 21)}.items():
        line = points[:, shoulder] - points[:, hip]
        angles = np.degrees(np.arctan2(line[:, 0], -line[:, 1]))
        values = [float(v) if np.isfinite(v) and n >= cfg.min_reference_length_px else None
                  for v, n in zip(angles, np.linalg.norm(line, axis=1))]
        decision, reason = whole_rep(values, first, cfg, cfg.squat_torso_pass_max_deg, cfg.squat_torso_fail_min_deg, torso=True)
        sides[side] = {"verdict": decision, "reason": reason}
    return {"verdict": consensus(v["verdict"] for v in sides.values()), "sides": sides}


def symmetry(angles, first, cfg):
    values = [abs(a - b) if a is not None and b is not None and np.isfinite([a, b]).all() else None
              for a, b in zip(*angles)]
    verdict, reason = whole_rep(values, first, cfg, cfg.squat_symmetry_pass_max_deg, cfg.squat_symmetry_fail_min_deg)
    finite = [v for v in values if v is not None]
    return {"verdict": verdict, "reason": reason, "usable_frames": len(finite),
            "max_bilateral_angle_difference_deg": max(finite, default=None)}


def run(args):
    cfg = load_config(ROOT / "configs/experimental_projection_research.json").rules
    paths = {"cam17": args.cam17, "cam18": args.cam18, "3d": args.xyz}
    a = {k: np.load(verify(p, SOURCES[k][0]), mmap_mode="r", allow_pickle=False) for k, p in paths.items()}
    if (a["cam17"].shape != a["cam18"].shape or a["cam17"].shape[1:] != (26, 2)
            or a["3d"].shape != (len(a["cam17"]), 26, 4)):
        raise ValueError("Recording dimensions disagree")
    segmentation = verify(REHAB / "Segmentation.csv", "72c70bc7e56eafb132452a850f7a56d21c3cb4a602bab1e98370f9b606567100")
    with segmentation.open(encoding="utf-8-sig", newline="") as stream:
        segments = [s for s in csv.DictReader(stream, delimiter=";") if s["video_id"] == "PM_126" and s["exercise_id"] == "6"]
    intervals, excluded = {}, []
    for s in segments:
        n = int(s["repetition_number"])
        if s["mocap_erroneous"] != "0" or s["cam17_orientation"] != "front":
            excluded.append({"rep": n, "orientation": s["cam17_orientation"], "mocap_erroneous": s["mocap_erroneous"]})
            continue
        first, last = int(s["first_frame"]), int(s["last_frame"])
        if n in intervals or not 0 <= first <= last < len(a["3d"]):
            raise ValueError("Unexpected source segmentation")
        intervals[n] = (first, last, s)
    support = sorted(n for n, (_, _, s) in intervals.items() if s["correctness"] == "1")[:2]
    if support != [1, 2]:
        raise ValueError("Reference pair differs from the fixed recording")
    xyz = a["3d"][:, :, :3].copy()
    xyz[~np.isclose(a["3d"][:, :, 3], 1)] = np.nan
    planes = anatomical_planes([xyz[intervals[n][0]:intervals[n][1]+1] for n in support], (7, 12), (18, 23))
    rows = []
    for n, (first, last, seg) in sorted(intervals.items()):
        if n in support:
            continue
        window = slice(first, last+1)
        sag = (xyz[window] @ planes)[:, :, (1, 2)]
        refs = {"torso": torso(sag, first, cfg), "symmetry": symmetry([angles_3d(a["3d"][window], j) for j in LEGS], first, cfg)}
        angles = []
        for ids in LEGS:
            series = []
            for frame in a["cam17"][window]:
                leg = frame[ids]
                resolved = projected_angle_observable(*leg, min_length=cfg.min_reference_length_px, min_ratio=cfg.min_angle_segment_ratio)
                series.append(angle_degrees(*leg) if resolved else None)
            angles.append(series)
        observed = {"torso": torso(a["cam18"][window], first, cfg), "symmetry": symmetry(angles, first, cfg)}
        rows.append({"rep": n, "person": seg["person_id"], "recording": "PM_126", "frames": [first, last],
                     "reference_3d": refs, "projected_2d": observed, "source_overall": seg["correctness"]})
    tables = {k: cross_table(rows, lambda r: r["reference_3d"][k]["verdict"],
                             lambda r: r["projected_2d"][k]["verdict"]) for k in ("torso", "symmetry")}
    report = {"source": "REHAB24-6 synchronized projected mocap and original 3D. Subject 7, recording PM_126.",
              "sources": {k: {"sha256": v[0], "zip_crc32": v[1], "bytes": paths[k].stat().st_size} for k, v in SOURCES.items()},
              "query_actions": len(rows), "support": support, "excluded": excluded,
              "reference": "3D sagittal within-rep torso tilt and bilateral 3D knee-angle difference with fixed temporal rules.",
              "projection": "Cam18 side torso and cam17 front knee-angle difference; geometric adapter, no detector visibility or image-bound claims.",
              "tables_3d_reference_then_2d_prediction": tables}
    args.out.mkdir(parents=True, exist_ok=False)
    write_json(args.out / "report.json", report)
    write_jsonl(args.out / "repetitions.jsonl", rows)
    print(json.dumps(tables))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cam17", type=Path, default=MATCHED / "PM_126-c17-30fps.npy")
    parser.add_argument("--cam18", type=Path, default=ROOT / "data/public/rehab24_transfer/poses/Ex6/PM_126-c18-30fps.npy")
    parser.add_argument("--xyz", type=Path, default=MATCHED / "PM_126-30fps.npy")
    parser.add_argument("--out", type=Path, required=True)
    run(parser.parse_args())
