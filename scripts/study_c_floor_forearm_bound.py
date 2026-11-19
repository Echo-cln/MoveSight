"""Test whether the shoulder at the bottom stays above the measured forearm reach."""

import argparse
from itertools import groupby
from math import dist, radians, sin
from pathlib import Path
from statistics import median

from report_c_effectiveness import summarize
from study_c_floor_arm_reach import (
    POSES,
    PRIOR,
    ROOT,
    TAIL,
    measure,
    readings,
)
from study_c_floor_support_line_range import landmarks_valid
from study_c_side_pushups import sha256, write_json

from movesight.coaching._core.geometry import pixel_point
from movesight.coaching._core.rules.floor_range import (
    percentile,
    supported,
    supported_cycle,
)

PLAN = ROOT / "configs/c_floor_forearm_bound.json"


def segments(pose, side, rules):
    joints = [pose.landmarks[j + side] for j in (11, 13, 15, 27)]
    if pose.tracking_status != "tracked" or not landmarks_valid(joints, rules):
        return None
    xy = [pixel_point(p, pose.meta.width, pose.meta.height) for p in joints]
    if any(p is None for p in xy):
        return None
    shoulder, elbow, wrist, ankle = xy
    upper, forearm, span = dist(shoulder, elbow), dist(elbow, wrist), dist(wrist, ankle)
    dx, dy = ankle[0] - wrist[0], ankle[1] - wrist[1]
    if min(upper, forearm, span / 2) < rules.min_reference_length_px or abs(
        dx
    ) < 2 * abs(dy):
        return None
    downward = ((wrist[1] - elbow[1]) * dx - (wrist[0] - elbow[0]) * dy) / span
    return upper, forearm, downward * (1 if dx > 0 else -1) / forearm


def forearm_measure(pairs, close, rules):
    status, value = measure(pairs, close, rules)
    if status != "observed":
        return status, value
    cycle = supported_cycle(pairs, close, rules)
    side = int(cycle[0][0].view == "right_side")
    tops, all_lengths, turn = [], [], []
    for phase, group in groupby(cycle, key=lambda item: item[1].phase):
        part = list(group)
        times = [p.meta.t_ms for p, _ in part]
        coords = [segments(p, side, rules) for p, _ in part]
        valid = supported(coords, times, rules)
        if valid is None:
            return "segment_phase_unobserved", value
        all_lengths.extend(x[1] for x in valid)
        if phase == "turning":
            turn = valid
        else:
            top = (
                slice(None, (len(part) + 1) // 2)
                if phase == "lowering"
                else slice(len(part) // 2, None)
            )
            valid = supported(coords[top], times[top], rules)
            if valid is None:
                return "segment_top_unobserved", value
            tops.append([median(x[i] for x in valid) for i in (0, 1)])
    value["top_segment_lengths_px"] = tops
    if any(min(a, b) / max(a, b) < 0.8 for a, b in zip(*tops, strict=True)):
        return "unequal_top_segment_lengths", value
    limit = percentile(all_lengths, 0.90)
    upper = (tops[0][0] + tops[1][0]) / 2
    value.update(
        {
            "forearm_bound_px": limit,
            "excess": (value["heights_px"][1] - limit) / upper,
            "turn_forearm_support_alignment": median(x[2] for x in turn),
            "turn_forearm_length_fraction": median(x[1] for x in turn) / limit,
        }
    )
    return "observed", value


def verdict(row):
    if row["observation"] != "observed":
        return "unknown"
    if row["excess"] >= sin(radians(15)) and row["corroborated_shallow"]:
        return "fail"
    if (
        row["excess"] <= 0
        and row["turn_forearm_support_alignment"] >= 0.9
        and row["turn_forearm_length_fraction"] >= 0.8
    ):
        return "pass"
    return "unknown"


def supplement(base, prior, geometry):
    return geometry if base == "unknown" and geometry != "unknown" else prior


def run(out):
    if out.exists():
        raise FileExistsError(out)
    rows = readings(forearm_measure)
    for r in rows:
        result = verdict(r)
        base = r["base"]
        r["geometry"] = result
        r["supplement"] = supplement(base, r["prior"], result)
        opposite = base != "unknown" and result != "unknown" and base != result
        r["reject_definite_conflicts"] = "unknown" if opposite else r["supplement"]
    scores = {}
    for name in ("original", "unused", "tail", "mmfit"):
        group = [r for r in rows if r["panel"] == name]
        scores[name] = {
            m: summarize(
                [(r["truth"], r[m], r["duration_seconds"], r["person"]) for r in group]
            )
            for m in ("prior", "geometry", "supplement", "reject_definite_conflicts")
        }
        for method, r in scores[name].items():
            print(name, method, r["macro_f1"], r["confusion"])
    write_json(
        out,
        {
            "sha256": {p.name: sha256(p) for p in (PLAN, PRIOR, TAIL, POSES)},
            "panels": scores,
            "rows": rows,
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    run(parser.parse_args().out)
