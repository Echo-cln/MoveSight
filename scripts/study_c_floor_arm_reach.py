"""Evaluate shoulder height above the wrist-ankle line relative to both top positions."""

import argparse
from itertools import groupby
from math import dist
from pathlib import Path
from statistics import median

from prepare_c_floor_unused_windows import EVIDENCE, floor
from replay_c_midpoint_trunk import make_context
from report_c_effectiveness import summarize
from study_c_floor_supplement import grouped, select, supplement
from study_c_floor_support_line_range import CONFIG, evidence_rows, landmarks_valid
from study_c_floor_tail_confirmation import locked_panel
from study_c_side_pushups import ROOT, read, sha256, write_json

from movesight.coaching._core.geometry import pixel_point
from movesight.coaching._core.rules.floor_range import supported, supported_cycle

PLAN = ROOT / "configs/c_floor_arm_reach_fraction.json"
PRIOR = EVIDENCE / "floor_support_line_range.json"
TAIL = EVIDENCE / "floor_tail_confirmation.json"
POSES = EVIDENCE / "floor_tail_poses.jsonl.gz"
FEATURES = EVIDENCE / "floor_predictions.json"
BASE = EVIDENCE / "floor_supplement.json"


def height(pose, side, rules):
    joints = [pose.landmarks[j + side] for j in (11, 15, 27)]
    if pose.tracking_status != "tracked" or not landmarks_valid(joints, rules):
        return None
    points = [pixel_point(p, pose.meta.width, pose.meta.height) for p in joints]
    if any(p is None for p in points):
        return None
    sh, wr, foot = points
    dx, dy = foot[0] - wr[0], foot[1] - wr[1]
    length = dist(wr, foot)
    if length < 2 * rules.min_reference_length_px or abs(dx) < 2 * abs(dy):
        return None
    h = ((wr[1] - sh[1]) * dx - (wr[0] - sh[0]) * dy) / length
    h *= 1 if dx > 0 else -1
    return h if h > 0 else None


def measure(pairs, close, rules):
    selected = supported_cycle(pairs, close, rules)
    if not selected:
        return "unsupported_cycle", {}
    groups = [
        (name, list(part))
        for name, part in groupby(selected, key=lambda pair: pair[1].phase)
    ]
    if [p for p, _ in groups] != ["lowering", "turning", "rising"]:
        return "missing_phase", {}
    side = int(selected[0][0].view == "right_side")
    heights = []
    for phase, part in groups:
        values = [height(p, side, rules) for p, _ in part]
        times = [p.meta.t_ms for p, _ in part]
        vals = supported(values, times, rules)
        if vals is None:
            return "phase_support", {}
        if phase != "turning":
            segment = (
                slice(None, (len(part) + 1) // 2)
                if phase == "lowering"
                else slice(len(part) // 2, None)
            )
            vals = supported(values[segment], times[segment], rules)
            if vals is None:
                return "top_support", {}
        heights.append(median(vals))
    start, bottom, end = heights
    values = {
        "heights_px": heights,
        "relative_top_agreement": min(start, end) / max(start, end),
    }
    if min(start, end) < rules.min_reference_length_px or bottom >= min(start, end):
        return "unsupported_excursion", values
    if values["relative_top_agreement"] < 0.8:
        return "unequal_top_heights", values
    values["bottom_over_top"] = 2 * bottom / (start + end)
    return "observed", values


def readings(measurement=measure):
    reference = {
        (r["panel"], r["clip"], *r["frames"]): r for r in read(PRIOR)["repetitions"]
    }
    reference.update({("tail", r["clip"], *r["frames"]): r for r in read(TAIL)["rows"]})

    def inputs():
        for group, code, clip, frames, a, b, offset, _ in evidence_rows():
            yield group, code, clip, frames, a, b, offset
        clips, sources, _ = locked_panel()
        poses = floor.load_poses(POSES, clips, sources)
        for code, clip in sorted(clips.items()):
            for ref in clip["reps"]:
                yield "tail", code, clip, poses[code], ref["first"], ref["last"], 0

    cfg = floor.load_config(CONFIG)
    output = []
    for panel, code, clip, frames, a, b, offset in inputs():
        row = reference.pop((panel, code, a, b))
        ctx = make_context(code, cfg)
        _, pairs, close = floor.rep_inputs(
            frames, clip, a - offset, b - offset, ctx, cfg, 1
        )
        quality, values = measurement(pairs, close, cfg.rules)
        output.append(
            {
                **{
                    k: row[k]
                    for k in (
                        "person",
                        "clip",
                        "frames",
                        "truth",
                        "base",
                        "prior",
                        "duration_seconds",
                        "corroborated_shallow",
                    )
                },
                "panel": panel,
                "observation": quality,
                **values,
            }
        )
    if reference:
        raise ValueError("Missing floor queries")
    return output


def decision(row, adequate, shallow, *, corroborate=False):
    ratio = row.get("bottom_over_top")
    if ratio is None:
        return "unknown"
    if ratio <= adequate:
        return "pass"
    if ratio >= shallow and (not corroborate or row["corroborated_shallow"]):
        return "fail"
    return "unknown"


def fallback(row, adequate, shallow, baseline, *, corroborate=False):
    if row["base"] != "unknown":
        return row["base"]
    result = decision(row, adequate, shallow, corroborate=corroborate)
    return baseline if result == "unknown" else result


def settings(group, original, features, earlier):
    # Refit the prior head (including its own parameter selection) inside the outer
    # training pool: a held person's labels must not influence even the fallback.
    fit_rows = [r for r in features if r["group"] != group]
    predictions, _, full = grouped(fit_rows, "range", select)
    if group in earlier and [full["strength"], full["threshold"]] != earlier[group]:
        raise ValueError("The published outer fold could not be reproduced")
    refs = {
        (r["person"], r["clip"], r["frames"][0]): r
        for r in original
        if r["person"] != group
    }
    calibration = []
    for r in fit_rows:
        key = r["group"], r["clip"], r["first"]
        previous = supplement(r, "range", predictions[key][0])
        calibration.append((refs.pop(key), previous))
    if refs:
        raise ValueError("Missing original training repetitions")
    best = None
    for low in (0.40, 0.45, 0.50, 0.55):
        for high in (0.55, 0.60, 0.65, 0.70, 0.75, 0.80):
            if round(high - low, 2) < 0.05:
                continue
            series = [
                (
                    r["truth"],
                    fallback(r, low, high, baseline),
                    r["duration_seconds"],
                    r["person"],
                )
                for r, baseline in calibration
            ]
            m = summarize(series)
            correct = sum(t == p and t != "unknown" for t, p, *_ in series)
            value = m["macro_f1"] if m["macro_f1"] is not None else -1
            rank = (
                value,
                -m["false_positive"],
                correct,
                -(abs(low - 0.50) + abs(high - 0.65)),
            )
            if best is None or rank > best[0]:
                best = rank, low, high
    return {
        "adequate": best[1],
        "shallow": best[2],
        "training_people": sorted({r["group"] for r in fit_rows}),
        "training_repetitions": len(fit_rows),
    }


def run(out):
    if out.exists():
        raise FileExistsError(out)
    rows = readings()
    original = [r for r in rows if r["panel"] == "original"]
    features = [r for r in read(FEATURES) if r["cohort"] == "mendeley"]
    earlier = read(BASE)["folds"]["range"]
    folds = {}
    for r in rows:
        p = "external" if r["panel"] == "mmfit" else r["person"]
        if p not in folds:
            folds[p] = settings(p, original, features, earlier)
        low, high = folds[p]["adequate"], folds[p]["shallow"]
        r.update(
            {
                "geometry": decision(r, 0.5, 0.65),
                "fixed": fallback(r, 0.5, 0.65, r["prior"]),
                "fixed_confirmed": fallback(r, 0.5, 0.65, r["prior"], corroborate=True),
                "fitted": fallback(r, low, high, r["prior"]),
            }
        )
    tables = {
        group: {
            m: summarize(
                [
                    (r["truth"], r[m], r["duration_seconds"], r["person"])
                    for r in rows
                    if r["panel"] == group
                ]
            )
            for m in ("prior", "geometry", "fixed", "fixed_confirmed", "fitted")
        }
        for group in ("original", "unused", "tail", "mmfit")
    }
    write_json(
        out,
        {
            "hashes": {
                p.name: sha256(p) for p in (PLAN, PRIOR, TAIL, POSES, FEATURES, BASE)
            },
            "thresholds": folds,
            "panels": tables,
            "rows": rows,
        },
    )
    for group, methods in tables.items():
        for method, r in methods.items():
            print(group, method, r["macro_f1"], r["confusion"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    run(parser.parse_args().out)
