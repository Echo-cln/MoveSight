"""Attribute frontal knee error to pixel locations and test a correction on other people."""

import argparse
import json
from collections import defaultdict
from itertools import combinations
from pathlib import Path

import numpy as np
from capture_c_frontal_rgb import IMAGE_SIZE
from report_c_effectiveness import summarize
from study_c_ankle_grounded_knees import (
    CALIBRATION,
    body_lengths,
    camera_decision,
    camera_rays,
    image_inverse,
    inverse,
)
from study_c_continuous_leg_optics import EVIDENCE, ridge_fit, typical_length
from study_c_frontal_context import real_inputs
from study_c_frontal_knee_alignment import RULES, marked_sides, signed_runs
from study_c_frontal_rgb import OPTICAL_IDS
from study_c_projection_knee_ambiguity import quantiles, recordings
from study_c_side_pushups import (
    ROOT,
    load_config,
    read,
    sha256,
    write_json,
    write_jsonl,
)
from study_c_temporal_optical_knees import signed_comparison

PLAN = ROOT / "configs/c_frontal_landmark_error_budget.json"
JOINTS = ("hip", "knee", "ankle")


def basis(xy):
    h, k, a = np.split(xy, 3, axis=1)
    lt = np.linalg.norm(h - k, axis=2)
    ls = np.linalg.norm(k - a, axis=2)
    scale = np.mean(
        [typical_length(lt[:, s]) + typical_length(ls[:, s]) for s in (0, 1)]
    )
    sign = np.where(
        abs(h[:, 0, 0] - h[:, 1, 0]) >= 5, np.sign(h[:, 0, 0] - h[:, 1, 0]), np.nan
    )
    x = scale * np.column_stack((sign, -sign))
    return np.stack((x, np.full_like(x, scale)), axis=2)


def offsets(r):
    n = len(r["time"])
    delta = (r["projected"] - r["observed_xy"]).reshape(n, 3, 2, 2).swapaxes(1, 2)
    return (delta / r["basis"][:, :, None, :]).reshape(n, 2, 6)


def corrected(r, fit, method):
    n = len(r["time"])
    shift = fit(r["inputs"][method]).reshape(n, 2, 3, 2) * r["basis"][:, :, None, :]
    return r["observed_xy"] + shift.swapaxes(1, 2).reshape(n, 6, 2)


def both_angles(r, xy, camera_models):
    estimated = image_inverse(xy, IMAGE_SIZE)
    exact = np.full_like(estimated, np.nan)
    a, b = r["frames"]
    for item in camera_models:
        lo, hi = max(a, item["test_frames"][0]), min(b, item["test_frames"][1])
        if lo > hi or item["leg_px"]["p95"] is None or item["leg_px"]["p95"] > 2:
            continue
        sl = slice(lo - a, hi - a + 1)
        center, rays = camera_rays(np.array(item["camera"]), xy[sl])
        xyz = r["xyz"][sl]
        out = inverse(center, rays, xyz[:, 4:], *body_lengths(xyz))
        out[~np.isfinite(xy[sl, 4:]).all(axis=2)] = np.nan
        exact[sl] = out
    return {"image_only": estimated, "exact_ankles_and_lengths": exact}


def errors(r, tag, xy, pooled):
    residual = np.linalg.norm(xy - r["projected"], axis=2)
    result = {}
    for region, mask in (("active", r["ref_mask"] != 0), ("other", r["ref_mask"] == 0)):
        result[region] = {}
        for i, name in enumerate(JOINTS):
            values = residual[mask, 2 * i : 2 * i + 2].ravel()
            result[region][name] = quantiles(values)
            pooled[tag, region, name].append(values)
    return result


def phone_result(r, xy, sizes, rules):
    decisions = {}
    signed = []
    for w, h in sizes:
        observed = np.where(
            ((xy >= 0) & (xy < [w, h])).all(axis=2)[:, :, None], xy, np.nan
        )
        d = camera_decision(
            image_inverse(observed, (w, h)), r["time"], r["ref_mask"], rules
        )
        decisions[f"{w}x{h}"] = d["decision"]
        signed.append(marked_sides(d["windows_ms"], r["time"]))
    votes = set(decisions.values())
    decision = votes.pop() if len(votes) == 1 else "unknown"
    common = np.zeros(len(xy), int)
    if signed:
        sides = np.stack(signed)
        common = np.where((sides == sides[0]).all(axis=0), sides[0], 0)
    pred = {
        "decision": decision,
        "windows_ms": signed_runs(
            np.where(common, common * rules.squat_symmetry_fail_min_deg, np.nan),
            r["time"],
            rules,
        ),
    }
    return {
        **pred,
        **signed_comparison(pred, r["ref_mask"], r["time"], rules),
        "size_votes": decisions,
    }


def paired_inputs(extension, rules):
    records = real_inputs(extension, rules)
    geometry = {
        n: (w[:, OPTICAL_IDS], uv[:, OPTICAL_IDS]) for n, w, uv, _ in recordings()
    }
    for r in records:
        r["basis"] = basis(r["observed_xy"])
        if r["source"] == "REHAB24":
            a, b = r["frames"]
            xyz, uv = geometry[r["recording"]]
            r["xyz"], r["projected"] = xyz[a : b + 1], uv[a : b + 1]
    return records


def run(extension, out):
    if out.exists():
        raise FileExistsError(out)
    rules = load_config(RULES).rules
    records = paired_inputs(extension, rules)
    cameras = read(CALIBRATION)["cameras"]
    rgb = [r for r in records if r["source"] == "REHAB24"]
    phone_sizes = {}
    grounded = read(EVIDENCE / "ankle_grounded_knees/summary.json")
    phone_path = EVIDENCE / "ankle_grounded_knees/repetitions.jsonl"
    if sha256(phone_path) != grounded["repetitions_sha256"]:
        raise ValueError("Published phone size eligibility changed")
    for item in map(json.loads, phone_path.read_bytes().splitlines()):
        if item["panel"] == "Capital_phone":
            phone_sizes["Capital/" + item["person"], tuple(item["frames"])] = item[
                "compatible_sizes"
            ]
    folds, rows, pooled = {}, [], defaultdict(list)
    for r in records:
        name = r["recording"]
        person = r["person"]
        is_rgb = r["source"] == "REHAB24"
        row = {k: r[k] for k in ("source", "person", "recording", "frames", "truth")}
        row["methods"] = {}
        row["pixel_error_px"] = {}
        inputs = {}
        if is_rgb:
            measured, reference = r["observed_xy"], r["projected"]
            eligible = np.isfinite(measured).all(axis=2) & np.isfinite(reference).all(
                axis=2
            )
            for count in range(4):
                for use in combinations(range(3), count):
                    idx = np.repeat([i in use for i in range(3)], 2)
                    values = np.where(idx[None, :, None], reference, measured)
                    tag = (
                        "replace_" + "_".join(JOINTS[i] for i in use) if use else "raw"
                    )
                    inputs[tag] = np.where(eligible[:, :, None], values, np.nan)
            row["pixel_error_px"]["raw"] = errors(r, "raw", inputs["raw"], pooled)
        else:
            inputs["raw"] = r["observed_xy"]
        for method in ("shoulders", "feet_depth") if is_rgb else ("shoulders",):
            held = person if is_rgb else "all_rgb"
            key = (held, method)
            if key not in folds:
                folds[key] = ridge_fit(
                    [
                        (s["person"], s["inputs"][method], offsets(s))
                        for s in rgb
                        if s["person"] != held
                    ],
                    False,
                )
            model, counts = folds[key]
            if person in counts:
                raise ValueError("Query person entered the pixel correction fit")
            tag = "learned_" + method
            inputs[tag] = corrected(r, model, method)
            if is_rgb:
                inputs[tag] = np.where(eligible[:, :, None], inputs[tag], np.nan)
                row["pixel_error_px"][tag] = errors(r, tag, inputs[tag], pooled)
        for tag, xy in inputs.items():
            if is_rgb:
                for mode, v in both_angles(r, xy, cameras[name]).items():
                    row["methods"][tag + "/" + mode] = camera_decision(
                        v, r["time"], r["ref_mask"], rules
                    )
            else:
                row["methods"][tag + "/image_only"] = phone_result(
                    r, xy, phone_sizes[person, tuple(r["frames"])], rules
                )
        rows.append(row)
    summary = {}
    for source in ("REHAB24", "Capital"):
        panel = [r for r in rows if r["source"] == source]
        ref = "original" if source == "REHAB24" else "anatomical"
        summary[source] = {}
        for method in panel[0]["methods"]:
            stats = summarize(
                [
                    (
                        r["truth"][ref],
                        r["methods"][method]["decision"],
                        (r["frames"][1] - r["frames"][0]) / 30,
                        r["person"],
                    )
                    for r in panel
                ]
            )
            pos = [r["methods"][method] for r in panel if r["truth"][ref] == "fail"]
            summary[source][method] = {
                "metrics": stats,
                "same_side_frames": sum(d["same_side_frames"] for d in pos),
                "sustained_sided_detections": sum(
                    d["sustained_same_side"] and d["decision"] == "fail" for d in pos
                ),
            }
            print(
                source,
                method,
                stats["macro_f1"],
                stats["confusion"],
                summary[source][method]["same_side_frames"],
            )
    out.mkdir(parents=True)
    path = out / "repetitions.jsonl"
    write_jsonl(path, rows)
    write_json(
        out / "summary.json",
        {
            "plan_sha256": sha256(PLAN),
            "rows_sha256": sha256(path),
            "scores": summary,
            "pooled_pixel_errors": {
                "/".join(k): quantiles(np.concatenate(v))
                for k, v in sorted(pooled.items())
            },
            "fit_frames_per_person": {
                "/".join(k): v[1] for k, v in sorted(folds.items())
            },
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capital-extension", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    run(args.capital_extension, args.out)
