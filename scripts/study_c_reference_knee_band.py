"""Require two concordant, earlier confirmed references for a personal knee-spacing decision."""

import argparse
from collections import defaultdict
from pathlib import Path

import numpy as np
from run_c_candidate_study import PEOPLE
from study_c_knee_torso_effectiveness import details
from study_c_side_pushups import ROOT, read, write_json
from validate_c_ec3d import PLAN, anatomical_planes, sequences

from movesight.coaching.knee_spacing import measure_spacing
from movesight.coaching.research import _prepare


def decision(value, anchors):
    refs = [r["spacing"] for r in anchors]
    if len(refs) != 2 or any(v is None or not np.isfinite(v) or v <= 0 for v in refs):
        return "unknown", "unavailable_reference"
    if max(refs) - min(refs) > 0.15 * np.mean(refs):
        return "unknown", "disagreeing_reference"
    if value is None or not np.isfinite(value):
        return "unknown", "unobserved_current"
    if value <= 0.825 * min(refs):
        return "fail", "narrower_than_both_references"
    if 0.90 * max(refs) <= value <= 1.25 * min(refs):
        return "pass", "within_both_reference_bands"
    return "unknown", "outside_agreement_bands"


def compare(cohort):
    rows, refs = [], []
    groups = defaultdict(list)
    for r in cohort:
        groups[r["group"], r["view"]].append(r)
    for values in groups.values():
        ordered = sorted(values, key=lambda r: r["first"])
        anchors = [r for r in ordered if r["truth"] == "pass"][:2]
        if len(anchors) != 2:
            raise ValueError("Missing prespecified support")
        refs.extend(anchors)
        for r in ordered:
            if r in anchors:
                continue
            if r["first"] <= anchors[-1]["last"]:
                raise ValueError("A support is not earlier than all queries")
            pred, why = decision(r["spacing"], anchors)
            rows.append(
                {
                    **r,
                    "prediction": pred,
                    "reason": why,
                    "supports": [a["first"] for a in anchors],
                }
            )
    return {**details(rows), "supports": refs}


def exact_and_projected():
    recordings, _ = _prepare(ROOT / "data/public/rehab26", list(PEOPLE), "research")
    exact = []
    for rep in recordings:
        if rep.check != "squat_knee_alignment" or rep.view != "front":
            continue
        poses = [p for p, _ in rep.samples]
        w, h = poses[0].meta.width, poses[0].meta.height
        pts = np.full((len(poses), 6, 3), np.nan)
        for i, p in enumerate(poses):
            for j, k in enumerate((23, 24, 25, 26, 27, 28)):
                joint = p.landmarks[k]
                if joint is not None:
                    pts[i, j] = joint.x, joint.y, joint.visibility
        valid = (
            ((pts[:, :, :2] >= 0) & (pts[:, :, :2] <= 1)).all(axis=2)
            & (pts[:, :, 2] >= 0.60)
            & (pts[:, :, 2] <= 1)
        )
        first = poses[0].meta.frame_id
        meas = measure_spacing(pts[:, :, :2] * [w, h], valid, w, first)
        exact.append(
            {
                "group": rep.person,
                "view": str(rep.camera),
                "trial": rep.identity,
                "first": first,
                "last": poses[-1].meta.frame_id,
                "truth": rep.truth,
                **meas,
            }
        )
    projected = []
    traces, _ = sequences(ROOT / "data/public/ec3d/data_3D.pickle", read(PLAN)["ec3d"])
    for person in sorted({k[0] for k in traces}):
        keys = sorted(k for k in traces if k[0] == person and k[1] in (1, 3))
        anchors = [k for k in keys if k[1] == 1][:2]
        plane = anatomical_planes([traces[k][1] for k in anchors])
        for k in keys:
            first, points, _ = traces[k]
            six = (points @ plane)[:, [12, 9, 13, 10, 14, 11]][:, :, [0, 2]]
            m = measure_spacing(six, np.isfinite(six).all(axis=2), 1000, first)
            projected.append(
                {
                    "group": person,
                    "view": "standardized_front",
                    "trial": list(k),
                    "first": first,
                    "last": first + len(six) - 1,
                    "truth": "pass" if k[1] == 1 else "fail",
                    **m,
                }
            )
    return exact, projected


def run(out):
    if out.exists():
        raise FileExistsError(out)
    exact, ec = exact_and_projected()
    folder = ROOT / "docs/C/evidence/v070/knee_offset"
    import json

    nearby = [
        json.loads(line)
        for line in (folder / "repetitions.jsonl")
        .read_text(encoding="utf8")
        .splitlines()
    ]
    nearby += read(folder / "report.json")["references"]
    nearby = [
        {
            "group": r["person"],
            "view": str(r["camera"]),
            "first": r["first"],
            "last": r["last"],
            "truth": r["truth"],
            "spacing": r["spacing"],
            "window_first": r["window_first"],
            "window_last": r["window_last"],
        }
        for r in nearby
    ]
    result = {
        name: compare(rows)
        for name, rows in (
            ("true_frontal", exact),
            ("near_frontal", nearby),
            ("ec3d_projection", ec),
        )
    }
    write_json(out, result)
    for name, s in result.items():
        print(name, s["metrics"]["confusion"], s["metrics"]["macro_f1"])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    run(p.parse_args().out)
