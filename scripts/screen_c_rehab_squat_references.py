"""Screen every published REHAB24 squat segment before requesting any additional RGB stream."""

import argparse
import csv
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from capture_c_frontal_rgb import SEG_SHA, SEGMENTS
from compare_c_trunk_views import angles_3d
from fetch_c_symmetry_floor import CACHE
from study_c_frontal_rgb import OPTICAL_IDS
from study_c_rotation_order import band
from study_c_side_pushups import ROOT, load_config, read, sha256, write_json
from study_c_thigh_transfer import optical_parallel


def load_recording(name, manifest):
    member = f"Ex6/{name}-30fps.npy"
    path = CACHE / "squat3d" / member
    if not path.exists():
        path = ROOT / "data/public/rehab24_target_3d" / Path(member).name
    if sha256(path) != manifest[member]["sha256"]:
        raise ValueError("Changed optical skeleton")
    xyz = np.load(path, allow_pickle=False)
    if xyz.ndim != 3 or xyz.shape[1:] != (26, 4):
        raise ValueError("Unexpected joint layout")
    jnt = xyz[:, [7, 12, *OPTICAL_IDS]].copy()
    jnt[~np.isclose(jnt[:, :, 3], 1)] = np.nan
    delta = jnt[:, 2:4, :3] - jnt[:, 6:8, :3]
    extension = np.linalg.norm(delta, axis=2).mean(axis=1)
    stand = np.isfinite(extension) & (extension >= np.nanquantile(extension, 0.9))
    leg = np.nanmedian(delta[stand], axis=(0, 1))
    trunk = np.nanmedian((jnt[:, :2, :3] - jnt[:, 2:4, :3])[stand], axis=(0, 1))
    if any(v[1] <= 3 * max(abs(v[0]), abs(v[2])) for v in (leg, trunk)):
        raise ValueError("Y-up inconsistent with upright leg and trunk observations")
    return xyz, {
        "leg": leg.tolist(),
        "trunk": trunk.tolist(),
        "sha256": manifest[member]["sha256"],
    }


def run(out):
    if out.exists():
        raise FileExistsError(out)
    cfg = load_config(ROOT / "configs/experimental_shoulder_travel.json").rules
    if sha256(SEGMENTS) != SEG_SHA:
        raise ValueError("Changed exercise intervals")
    manifest = read(ROOT / "docs/C/evidence/v080/symmetry_sources.json")
    with SEGMENTS.open(encoding="utf-8-sig", newline="") as f:
        records = defaultdict(list)
        for row in csv.DictReader(f, delimiter=";"):
            if row["exercise_id"] == "6":
                records[row["video_id"]].append(row)
    trials = []
    sources = {}
    for name, segments in sorted(records.items()):
        xyz, sources[name] = load_recording(name, manifest)
        for r in segments:
            a, b = int(r["first_frame"]), int(r["last_frame"])
            if not 0 <= a <= b < len(xyz):
                raise ValueError("Outside optical recording")
            sample = xyz[a : b + 1, OPTICAL_IDS]
            gap = angles_3d(sample, [0, 2, 4]) - angles_3d(sample, [1, 3, 5])
            time = np.rint(np.arange(a, b + 1) * 1000 / 30).astype(int)
            sym = band(gap, time, cfg)
            valid = np.isclose(sample[:, :, 3], 1) & np.isfinite(sample).all(axis=2)
            coords = np.where(valid[:, :, None], sample[:, :, :3], np.nan)
            hip, knee = coords[:, :2], coords[:, 2:4]
            # This source publishes reconstructed joint centres. There is one hip definition.
            depth = optical_parallel(hip, hip, knee, 1, 30)["midpoint"]
            record = {
                "recording": name,
                "person": r["person_id"],
                "frames": [a, b],
                "rep": int(r["repetition_number"]),
                "cam17": r["cam17_orientation"],
                "mocap_erroneous": r["mocap_erroneous"] != "0",
                "symmetry": sym,
                "parallel_depth": depth,
            }
            trials.append(record)
    summary = {}
    for view in sorted({r["cam17"] for r in trials}):
        block = [r for r in trials if r["cam17"] == view and not r["mocap_erroneous"]]
        summary[view] = {}
        for task in ("symmetry", "parallel_depth"):
            summary[view][task] = {
                v: dict(
                    sorted(
                        Counter(
                            r["recording"] for r in block if r[task]["verdict"] == v
                        ).items()
                    )
                )
                for v in ("pass", "fail", "unknown")
            }
    write_json(
        out,
        {
            "scope": "Reference inventory only. Both knees from the same OptiTrack skeleton at 30Hz; the hip centre is a single anatomical definition. No RGB detection is used to estimate a rule score.",
            "segmentation_sha256": SEG_SHA,
            "sources": sources,
            "by_camera17_orientation": summary,
            "rows": trials,
        },
    )
    print(summary)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    run(p.parse_args().out)
