"""Count parallel-depth references in each previously cached Capital optical prefix."""

import argparse
from collections import Counter
from pathlib import Path

import numpy as np
from fetch_c_dual_prefixes import CACHE
from study_c_dual_squat import optical_markers, smooth, valleys_and_cycles
from study_c_side_camera_squat import OLD, WINDOWS
from study_c_side_pushups import ROOT, read, sha256, write_json
from study_c_thigh_transfer import consensus, optical_parallel

PLAN = ROOT / "configs/c_native_floor_and_cached_depth.json"
PREFIXES = {"01": 30, "02": 30, "04": 30, "05": 6, "06": 6, "07": 6, "08": 12}


def study(out):
    if out.exists():
        raise FileExistsError(out)
    thirty = read(OLD / "dual_prefixes.json")
    scout = read(OLD / "dual_error_screen.json")
    records = []
    for person, seconds in PREFIXES.items():
        base = CACHE if seconds == 30 else CACHE / f"first_{seconds}s"
        relative = f"02_markerbased_data/{person}/Squat.trc"
        path = base / relative
        hashes = (
            thirty
            if seconds == 30
            else scout["confirmation_sha" if seconds == 12 else "screening_sha"]
        )
        digest = sha256(path)
        if hashes[relative]["sha256"] != digest:
            raise ValueError("Cached source digest changed")
        pelvis, knees, ankles = optical_markers(path, seconds)
        front, rear = pelvis[:, :2], pelvis[:, 2:]
        height = np.mean((front[:, :, 1] + rear[:, :, 1]) / 2 - ankles[:, :, 1], axis=1)
        try:
            _, cycles = valleys_and_cycles(smooth(height[::4]))
            clock_issue = None
        except ValueError as exc:
            cycles, clock_issue = [], str(exc)
        reps = []
        for lo, turn, hi in cycles:
            a, b = lo * 4, (hi + 1) * 4
            ref = optical_parallel(front[a:b], rear[a:b], knees[a:b], 1, 120)
            reps.append(
                {
                    "first": a,
                    "turn": turn * 4,
                    "last": b - 1,
                    "reference": ref,
                    "truth": consensus(v["verdict"] for v in ref.values()),
                }
            )
        records.append(
            {
                "person": person,
                "seconds": seconds,
                "sha256": digest,
                "previous_side_test": person in WINDOWS,
                "clock_issue": clock_issue,
                "repetitions": reps,
                "counts": dict(Counter(r["truth"] for r in reps)),
            }
        )
    write_json(
        out,
        {
            "plan_sha256": sha256(PLAN),
            "people": records,
            "counts": dict(
                Counter(r["truth"] for p in records for r in p["repetitions"])
            ),
            "additional_people_with_parallel": [
                p["person"]
                for p in records
                if not p["previous_side_test"] and p["counts"].get("pass")
            ],
        },
    )
    for p in records:
        print(p["person"], p["counts"], p["clock_issue"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    study(parser.parse_args().out)
