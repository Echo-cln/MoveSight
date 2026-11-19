"""Test image-derived temporal knee differences on two independent optical cohorts."""

import argparse
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from c_squat_optical_pelvis import capture_reference, optical_inventory
from report_c_effectiveness import summarize
from study_c_continuous_leg_optics import (
    frontal_features,
    frontal_trials,
    smooth_supported,
)
from study_c_dual_squat import DIMS
from study_c_frontal_knee_alignment import RULES, marked_sides, signed_runs
from study_c_frontal_rgb import EVIDENCE as RGB_EVIDENCE
from study_c_frontal_rgb import load_capture
from study_c_grouped_symmetry import capital_trials
from study_c_profile_knee_transfer import (
    clock,
    gap,
    pixel_joints,
    profile_angles,
    screen,
)
from study_c_side_camera_squat import EVIDENCE, OLD, WINDOWS, camera, source_files
from study_c_side_pushups import (
    ROOT,
    load_config,
    read,
    sha256,
    write_json,
    write_jsonl,
)

PLAN = ROOT / "configs/c_pelvis_temporal_symmetry.json"


def feature_sets(x):
    change = x[:, 0] - x[:, 1]
    static = np.column_stack((change, change * x.mean(axis=1)))
    n = len(x)
    vel, acc = np.full_like(change, np.nan), np.full_like(change, np.nan)
    for i in range(n):
        radius = min(i, n - i - 1, 3)
        part = change[i - radius : i + radius + 1]
        if not np.isfinite(part).all():
            continue
        if radius:
            vel[i] = (part[-1] - part[0]) / (2 * radius)
            acc[i] = (part[-1] + part[0] - 2 * change[i]) / radius**2
        else:
            vel[i], acc[i] = 0, 0
    return {"static": static, "temporal": np.column_stack((static, vel, acc))}


def fit(training, method, fail_gap):
    from sklearn.linear_model import Ridge

    groups = defaultdict(list)
    for r in training:
        x, y = r["features"][method], r["target"]
        valid = np.isfinite(x).all(axis=1) & np.isfinite(y)
        if valid.any():
            groups[r["person"]].append(np.column_stack((x[valid], y[valid])))
    if not groups:
        return None, {}
    design, targets, weights = [], [], []
    counts = {}
    for person, chunks in sorted(groups.items()):
        data = np.concatenate(chunks)
        x, y = data[:, :-1], data[:, -1]
        active = abs(y) >= fail_gap
        w = np.empty(len(y))
        for category in np.unique(active):
            mask = active == category
            w[mask] = 1.0 / mask.sum()
        counts[person] = {
            "above_threshold": int(active.sum()),
            "other": int((~active).sum()),
        }
        design.append(x)
        targets.append(y)
        weights.append(w / w.sum())
    x, y, w = np.concatenate(design), np.concatenate(targets), np.concatenate(weights)
    scale = np.sqrt(np.average(x**2, weights=w, axis=0))
    scale[scale < 1e-8] = 1.0
    estimator = Ridge(alpha=0.1, fit_intercept=False, solver="svd").fit(
        x / scale, y, sample_weight=w
    )
    return estimator.coef_ / scale, counts


def phone_matches():
    initial, extra = (
        read(OLD / "dual_results.json"),
        read(OLD / "dual_error_screen.json")["confirmation"],
    )
    matched = {}
    for panel in (initial, extra):
        clock_lags = {
            p["person"]: p["clock"]["lag_frames"]
            for p in panel["subjects"]
            if p["clock"]["accepted"]
        }
        for r in panel["matched_reps"]:
            person, a, b = r["person"], r["camera_first"], r["camera_last"]
            lo, hi = r["optical_first"], r["optical_last"]
            lag = clock_lags[person]
            if (lo, hi) != (4 * (a + lag), 4 * (b + lag + 1) - 1):
                raise ValueError(f"Front / optical clock mismatch for {person}")
            key = person, a, b
            if key in matched:
                raise ValueError(f"Duplicate front / optical pairing {key}")
            matched[key] = (lo, hi)
    return matched


def camera_trials(capital, rules):
    trials = []
    recorded, _ = frontal_trials(rules, retain_points=True)
    captures = load_capture(RGB_EVIDENCE / "frontal_poses.jsonl.gz")
    for r in (r for r in recorded if "rgb" in r["sources"]):
        a, b = r["frames"]
        conf = np.stack([captures[r["recording"]][i][:, 3] for i in range(a, b + 1)])
        x = frontal_features(r["image"], r["image_observed"] & (conf >= 0.75))
        target = gap(r["target"])
        windows = signed_runs(target, r["t"], rules)
        trials.append(
            {
                "source": "REHAB24",
                "person": "REHAB24/" + r["person"],
                "recording": r["recording"],
                "frames": [a, b],
                "time": r["t"],
                "features": feature_sets(x),
                "motion": x.mean(axis=1)[:, [4, 5, 9]],
                "target": target,
                "truth": {"original": r["truth"]},
                "ref_mask": marked_sides(windows, r["t"]),
                "optical_interval": {"hz": 30, "frames": [a, b], "windows_ms": windows},
            }
        )
    paired = phone_matches()
    for person, (a, b), raw, truth, _ in capital_trials():
        lo, hi = paired.pop((person, a, b))
        ref, marked, target = capture_reference(capital[person], lo, hi, 120, rules)
        if ref["old"]["consensus"] != truth:
            raise ValueError("Front-phone original optical label changed")
        x = frontal_features(*pixel_joints(raw, DIMS[-1], False))
        trials.append(
            {
                "source": "Capital",
                "person": "Capital/" + person,
                "recording": person + "_front_Squat",
                "frames": [a, b],
                "time": clock(a, b),
                "features": feature_sets(x),
                "motion": x.mean(axis=1)[:, [4, 5, 9]],
                "target": target[::4],
                "truth": {
                    "original": truth,
                    "anatomical": ref["anatomical"]["agreement"]["verdict"],
                },
                "ref_mask": marked[::4],
                "optical_interval": {"hz": 120, "frames": [lo, hi], **ref},
            }
        )
    if paired:
        raise ValueError("Matched front-phone data omitted")
    return trials


def signed_comparison(prediction, marked, t, rules):
    b = marked_sides(prediction["windows_ms"], t)
    same = (marked == b) & (b != 0)
    return {
        "native_reference_active_camera_frames": int((marked != 0).sum()),
        "opposite_side_frames": int((b * marked < 0).sum()),
        "same_side_frames": int(same.sum()),
        "sustained_same_side": bool(
            signed_runs(
                np.where(same, b * rules.squat_symmetry_fail_min_deg, np.nan), t, rules
            )
        ),
    }


def side_check(capital, rules):
    result = []
    frozen = read(EVIDENCE / "side_final.json")
    for person in WINDOWS:
        cam = camera(source_files(person, False)[0], person, WINDOWS[person])
        for r in (r for r in frozen["repetitions"] if r["group"] == person):
            a, b = r["first"], r["last"]
            lo, hi = r["optical_frames"]
            ref, marked, _ = capture_reference(capital[person], lo, hi, 120, rules)
            if len(marked) != 4 * (b - a + 1):
                raise ValueError("Side/optical clock changed")
            time = clock(a, b)
            angles = profile_angles(
                *pixel_joints(cam[a : b + 1, 11:17], DIMS[-1], False)
            )
            checks = {}
            for tag, values in zip(("all", "separated"), angles, strict=True):
                diff = gap(smooth_supported(values))
                pred = screen(diff, time, rules)
                checks[tag] = {
                    **pred,
                    **signed_comparison(pred, marked[::4], time, rules),
                }
            result.append(
                {
                    "person": person,
                    "frames": [a, b],
                    "optical_frames": [lo, hi],
                    "optical": ref,
                    "side_camera": checks,
                }
            )
    return result


def score_trials(records, rules):
    rows, folds = [], {}
    for r in records:
        time, t_source, person = r["time"], r["source"], r["person"]
        row = {
            k: r[k]
            for k in (
                "source",
                "person",
                "recording",
                "frames",
                "truth",
                "optical_interval",
            )
        }
        if "calibration" in r:
            row["calibration"] = r["calibration"]
        row["methods"] = {}
        for split in ("person", "source"):
            held = person if split == "person" else t_source
            training = [other for other in records if other[split] != held]
            if any(other["person"] == person for other in training):
                raise ValueError("Query person in training")
            for method in ("static", "temporal"):
                key = split, held, method
                if key not in folds:
                    folds[key] = fit(
                        training, method, rules.squat_symmetry_fail_min_deg
                    )
                coef, counts = folds[key]
                if person in counts:
                    raise ValueError("Fitted counts include query person")
                delta = (
                    np.full(len(time), np.nan)
                    if coef is None
                    else smooth_supported((r["features"][method] @ coef)[:, None])[:, 0]
                )
                pred = screen(delta, time, rules)
                valid = np.isfinite(delta) & np.isfinite(r["target"])
                row["methods"][split + "_" + method] = {
                    **pred,
                    **signed_comparison(pred, r["ref_mask"], time, rules),
                    "mae_gap_deg": round(
                        float(abs(delta[valid] - r["target"][valid]).mean()), 3
                    )
                    if valid.any()
                    else None,
                }
        rows.append(row)
    tables = {}
    for name in sorted({r["source"] for r in rows}):
        panel = [r for r in rows if r["source"] == name]
        tables[name] = {}
        for ref in panel[0]["truth"]:
            methods = {}
            for method in panel[0]["methods"]:
                methods[method] = summarize(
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
            tables[name][ref] = methods
    fitted = {" / ".join(key): item[1] for key, item in sorted(folds.items())}
    return rows, tables, fitted


def run(extension, out):
    if out.exists():
        raise FileExistsError(out)
    rules = load_config(RULES).rules
    optical, capital = optical_inventory(extension, rules)
    records = camera_trials(capital, rules)
    side = side_check(capital, rules)
    rows, tables, fitted = score_trials(records, rules)
    inventory = {}
    for source in sorted({r["source"] for r in optical}):
        part = [r for r in optical if r["source"] == source]
        inventory[source] = {
            "people": sorted({r["person"] for r in part}),
            "repetitions": len(part),
            "new_counts": dict(
                Counter(r["anatomical"]["agreement"]["verdict"] for r in part)
            ),
            "positive_people": dict(
                Counter(
                    r["person"]
                    for r in part
                    if r["anatomical"]["agreement"]["verdict"] == "fail"
                )
            ),
            "old_counts": dict(Counter(r["old"]["consensus"] for r in part)),
        }
    out.mkdir(parents=True)
    hashes = {}
    for file, data in (("optical", optical), ("side", side), ("frontal", rows)):
        path = out / (file + ".jsonl")
        write_jsonl(path, data)
        hashes[path.name] = sha256(path)
    write_json(
        out / "summary.json",
        {
            "plan_sha256": sha256(PLAN),
            "file_sha256": hashes,
            "optical_inventory": inventory,
            "fitted_samples": fitted,
            "frontal": tables,
        },
    )
    for source, refs in tables.items():
        for ref, methods in refs.items():
            for method, m in methods.items():
                print(source, ref, method, m["macro_f1"], m["confusion"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capital-extension", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    run(args.capital_extension, args.out)
