"""Validate camera-conditioned hip-offset limits against other subjects' normal repetitions."""

import argparse
from collections import Counter
from math import atan2, hypot
from pathlib import Path

import numpy as np
from report_c_effectiveness import subject_interval, summarize
from study_c_external_floor_panels import EVIDENCE, LABEL, floor
from study_c_floor_bilateral_depth import PRIOR
from study_c_floor_matched_depth import dataset
from study_c_floor_sustained_hip_offset import target_rows

PLAN = floor.ROOT / "configs/c_floor_view_offset.json"
BASELINE = EVIDENCE / "floor_sustained_hip_offset.json"
SIGNS = ("sag", "pike")


def view_features(key, clip, frames, depths, rules):
    side, _, points = floor.side_and_turn(frames, clip, rules)
    ids = (11 + side, 27 + side)
    first, last = frames[0][1], frames[-1][1]
    quarters, eligible = [[], []], 0
    for frame, pts in zip(frames, points, strict=True):
        i, t, width, height, _ = frame
        if last <= first:
            break
        phase = (t - first) / (last - first)
        if 0.25 < phase < 0.75:
            continue
        eligible += 1
        stamp, z = depths[key, i]
        if stamp != t:
            raise ValueError("View and depth clocks differ")
        if not all(j in pts and j in z for j in ids):
            continue
        a, b = (pts[j] for j in ids)
        if any(
            p[2] < 0.6
            or p[3] is None
            or p[3] < 0.5
            or not all(0 <= c <= 1 for c in p[:2])
            for p in (a, b)
        ):
            continue
        dx, dy, dz = (
            (b[0] - a[0]) * width,
            (b[1] - a[1]) * height,
            z[ids[1]] - z[ids[0]],
        )
        span = hypot(dx, dz)
        if span <= 1e-6 or not np.isfinite([dx, dy, dz]).all():
            continue
        quarters[int(phase >= 0.75)].append(
            (atan2(dy, span), abs(dz) / span, span / hypot(width, height))
        )
    values = quarters[0] + quarters[1]
    view = (
        np.median(values, axis=0).tolist()
        if all(quarters) and 2 * len(values) >= eligible
        else None
    )
    return {"view": view}


def person_weights(rows):
    counts = Counter(r["person"] for r in rows)
    return np.array([1 / (len(counts) * counts[r["person"]]) for r in rows])


def fit_view(rows, sign):
    if len({r["person"] for r in rows}) < 3:
        return None
    x = np.asarray([r["view"] for r in rows])
    y = np.asarray([r["peaks"]["depth"][sign]["value"] for r in rows])
    w = person_weights(rows)
    center = w @ x
    scale = np.sqrt(w @ ((x - center) ** 2))
    scale[scale <= 1e-12] = 1
    z = (x - center) / scale
    bias = float(w @ y)
    coeff = np.linalg.solve(
        z.T @ (w[:, None] * z) + 0.1 * np.eye(x.shape[1]), z.T @ (w * (y - bias))
    )
    return {
        "center": center.tolist(),
        "scale": scale.tolist(),
        "coeff": coeff.tolist(),
        "bias": bias,
        "low": x.min(axis=0).tolist(),
        "high": x.max(axis=0).tolist(),
    }


def estimate(model, view):
    x = np.clip(view, model["low"], model["high"])
    return float(
        model["bias"] + ((x - model["center"]) / model["scale"]) @ model["coeff"]
    )


def fit_fold(training, held, sign):
    normal = [
        r
        for r in training
        if r["person"] != held
        and r["label"] == "straight"
        and r["view"] is not None
        and r["peaks"]["depth"][sign] is not None
    ]
    people = sorted({r["person"] for r in normal})
    if len(people) < 4:
        return None
    residuals = []
    for person in people:
        inner = fit_view([r for r in normal if r["person"] != person], sign)
        for r in normal:
            if r["person"] == person:
                value = r["peaks"]["depth"][sign]["value"] - estimate(inner, r["view"])
                residuals.append({"person": person, "residual": value})
    residuals.sort(key=lambda r: r["residual"])
    index = int(np.searchsorted(np.cumsum(person_weights(residuals)), 0.975))
    return {
        "model": fit_view(normal, sign),
        "residual_limit": residuals[index]["residual"],
        "normal_people": dict(sorted(Counter(r["person"] for r in normal).items())),
    }


def panels(measure=view_features, feature="view"):
    originals = floor.read(PRIOR)["rows"]
    earlier = floor.read(BASELINE)["rows"]
    panels = {}
    for name, source in earlier.items():
        measured = (
            target_rows(measure)
            if name == "ucf_target"
            else dataset(name, originals[name], measure)
        )
        indexed = {(r["clip"], *r["frames"]): r for r in measured}
        if len(indexed) != len(measured) or len(measured) != len(source):
            raise ValueError("Different or duplicate repetition set")
        rows = []
        for r in source:
            same = indexed.pop((r["clip"], *r["frames"]))
            if any(r[k] != same[k] for k in ("person", "label", "single")):
                raise ValueError("Repetition differs from the original cohort")
            rows.append({**r, feature: same[feature]})
        panels[name] = rows
    return panels


def run(out):
    data = panels()
    folds, tables, results = {}, {}, {}
    for panel, rows in data.items():
        found = []
        for r in rows:
            held = r["person"] if panel == "mendeley" else None
            key = held or "all_training_people"
            if key not in folds:
                folds[key] = {s: fit_fold(data["mendeley"], held, s) for s in SIGNS}
            thresholds, cues = {}, []
            for s, fit in folds[key].items():
                limit = (
                    estimate(fit["model"], r["view"]) + fit["residual_limit"]
                    if fit and r["view"] is not None
                    else None
                )
                thresholds[s] = limit
                obs = r["peaks"]["depth"][s]
                if limit is None:
                    if s in r["predictions"]["depth"]["cues"]:
                        cues.append(s)
                elif obs is not None and obs["value"] > limit:
                    cues.append(s)
            old = r["predictions"]["depth"]["decision"]
            found.append(
                {
                    **{
                        k: r[k]
                        for k in (
                            "clip",
                            "frames",
                            "label",
                            "duration_seconds",
                            "person",
                            "view",
                        )
                    },
                    "overlap": bool(r.get("previous_ucf_scene") or r.get("overlap")),
                    "thresholds": thresholds,
                    "peaks": r["peaks"]["depth"],
                    "cues": cues,
                    "global": old,
                    "view_only": "fail" if cues else r["single"],
                    "global_and_view": "fail" if cues else old,
                }
            )
        results[panel] = found
        tables[panel] = {}
        for k in ("global", "view_only", "global_and_view"):
            obs = [
                (LABEL[r["label"]], r[k], r["duration_seconds"], r["person"])
                for r in found
                if not r["overlap"]
            ]
            table = summarize(obs)
            if panel == "mendeley" and k != "global":
                table["interval"] = subject_interval(obs)
            tables[panel][k] = table
        print(
            panel,
            [
                (
                    k,
                    t["macro_f1"],
                    t["false_positive"],
                    t["wrong_pass"],
                    t["rejected_known"],
                )
                for k, t in tables[panel].items()
            ],
            flush=True,
        )
    floor.write_json(
        out,
        {
            "plan_sha256": floor.sha256(PLAN),
            "baseline_sha256": floor.sha256(BASELINE),
            "rows": results,
            "tables": tables,
            "folds": folds,
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        raise FileExistsError(args.out)
    run(args.out)
