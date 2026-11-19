"""Measure how four independent optical knee references change when a pelvic marker drifts."""

from argparse import ArgumentParser
from itertools import combinations
from pathlib import Path

import numpy as np
from compare_c_optical_knees import SIDES
from fetch_c_dual_prefixes import CACHE, EVIDENCE, ROOT
from study_c_dual_squat import optical_markers
from study_c_rotation_order import band, knee_gap, sources
from study_c_side_pushups import load_config, read, write_json

NAMES = ("LASI", "RASI", "LPSI", "RPSI")


def held_marker(template, frames, held):
    trusted = [i for i in range(4) if i != held]
    origin = template[trusted].mean(axis=0)
    local = template[trusted] - origin
    xyz = frames[:, trusted]
    target = xyz.mean(axis=1)
    valid = np.isfinite(xyz).all(axis=(1, 2))
    delta = np.full((len(xyz), 3), np.nan)
    if not valid.any() or np.linalg.matrix_rank(local) < 2:
        return delta
    dest = xyz[valid] - target[valid, None, :]
    u, s, vt = np.linalg.svd(local.T @ dest, full_matrices=False)
    # Row-vector Kabsch transform; enforce a proper rotation for a three-marker triangle.
    u[:, :, -1] *= np.where(np.linalg.det(u @ vt) < 0, -1.0, 1.0)[:, None]
    estimate = (template[held] - origin) @ (u @ vt) + target[valid]
    estimate[s[:, 1] <= s[:, 0] * 1.0e-6] = np.nan
    delta[valid] = estimate
    return delta


def assess(pelvis, knees, ankles, hz, rules):
    edge = max(1, len(pelvis) // 5)
    distances = np.stack(
        [np.linalg.norm(pelvis[:, i] - pelvis[:, j], axis=1) for i, j in combinations(range(4), 2)], axis=1
    )
    limits = np.r_[np.arange(edge), np.arange(len(pelvis) - edge, len(pelvis))]
    limits = limits[np.isfinite(distances[limits]).all(axis=1)]
    if not len(limits):
        raise ValueError("No complete optical stance")
    errors = abs(distances[limits] - np.median(distances[limits], axis=0)).sum(axis=1)
    t = int(limits[np.argmin(errors)])
    times = np.arange(len(pelvis)) * 1000 / hz

    def gap(points):
        hips = (points[:, :2] + points[:, 2:]) / 2
        return band(knee_gap(np.concatenate((hips, knees, ankles), axis=1)), times, rules)

    actual = gap(pelvis)
    checks = {}
    for j, name in enumerate(NAMES):
        fixed = pelvis.copy()
        fixed[:, j] = held_marker(pelvis[t], pelvis, j)
        mm = 1000 * np.linalg.norm(fixed[:, j] - pelvis[:, j], axis=1)
        measured = mm[np.isfinite(mm)]
        checks[name] = {
            "verdict": gap(fixed),
            "usable_frames": len(measured),
            "residual_p90_mm": round(float(np.quantile(measured, 0.9)), 2) if len(measured) else None,
            "residual_max_mm": round(float(measured.max()), 2) if len(measured) else None,
        }
    spans = {
        "-".join((NAMES[a], NAMES[b])): [
            round(float(x) * 1000, 2) for x in (np.nanmin(distances[:, j]), np.nanmax(distances[:, j]))
        ]
        for j, (a, b) in enumerate(combinations(range(4), 2))
    }
    return {
        "template_local_frame": t,
        "measured": actual,
        "segment_min_max_mm": spans,
        "leave_one_out": checks,
    }


def study(out):
    rules = load_config(ROOT / "configs/experimental_shoulder_travel.json").rules
    ui = []
    for panel in ("reviewed", "confirmation"):
        for (form, person, rep), files in sorted(sources(panel, False, False).items()):
            markers = np.loadtxt(files[2], delimiter=",").reshape(-1, 39, 3) / 1000
            markers[(markers == 0).all(axis=2)] = np.nan
            left, right = SIDES
            ids = [left[0], right[0], left[1], right[1], left[2], right[2], left[3], right[3]]
            points = markers[:, np.array(ids) - 1]
            ui.append(
                dict(
                    person=person,
                    form=form,
                    rep=rep,
                    **assess(points[:, :4], points[:, 4:6], points[:, 6:], 100, rules),
                )
            )
    dual = []
    follow = read(EVIDENCE / "dual_error_screen.json")["confirmation"]
    batches = [(read(EVIDENCE / "dual_results.json"), CACHE, 30)]
    if follow:
        batches.append((follow, CACHE / "first_12s", 12))
    for batch, cache, seconds in batches:
        for person in sorted({r["person"] for r in batch["matched_reps"]}):
            data = optical_markers(cache / f"02_markerbased_data/{person}/Squat.trc", seconds)
            for r in (r for r in batch["matched_reps"] if r["person"] == person):
                lo, hi = r["optical_first"], r["optical_last"] + 1
                measured = assess(*(v[lo:hi] for v in data), 120, rules)
                if measured["measured"]["verdict"] != r["reference"]["midpoint"]["verdict"]:
                    raise ValueError("Midpoint reference changed")
                dual.append(
                    dict(person=person, camera_first=r["camera_first"], optical_first=lo, **measured)
                )
    write_json(out, {"ui_prmd": ui, "dual_sensor": dual})
    print(len(ui), len(dual), flush=True)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    if a.out.exists():
        p.error("Use a new output file")
    study(a.out)
