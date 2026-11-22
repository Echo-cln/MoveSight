"""Refit signed frontal knee decisions on the expanded real, paired camera cohort."""

import argparse
from collections import defaultdict
from pathlib import Path

import numpy as np

from c_squat_optical_pelvis import capture_reference
from confirm_c_capital10_phone_knees import phone
from confirm_c_external_squat import optical_data
from fetch_c_external_motion import EVIDENCE
from study_c_dual_squat import DIMS
from study_c_frontal_knee_alignment import RULES, signed_runs
from study_c_paired_leg_training import score
from study_c_profile_knee_transfer import clock, pixel_joints
from study_c_projected_knee_motion import design
from study_c_side_pushups import ROOT, load_config, read, sha256, write_json
from study_c_signed_knee_state import (
    balanced_samples,
    decide,
    fit_classifiers,
    observations,
    probabilities,
)
from study_c_temporal_optical_knees import signed_comparison

PLAN = ROOT / "configs/c_expanded_camera_knees.json"


def stance_relative(x):
    if x.ndim != 2 or x.shape[1] != 50:
        raise ValueError("Need the registered frontal time series")
    n = max(1, int(np.ceil(len(x) / 8)))
    start, end = x[:n, :10], x[-n:, :10]
    start = start[np.isfinite(start).all(axis=1)]
    end = end[np.isfinite(end).all(axis=1)]
    if not len(start) or not len(end) or len(start) + len(end) < n:
        return np.full_like(x, np.nan)
    baseline = np.median(np.vstack((start, end)), axis=0)
    transformed = x.copy()
    transformed[:, :10] -= baseline
    transformed[:, 10:20] = transformed[:, :10] * x[:, 40:]
    return transformed


def additional(cache, rules):
    result = []
    for cohort in ("new", "late", "additional"):
        tag = "capital_" + cohort
        optics = EVIDENCE / (
            tag + ("_optical_sources.json" if cohort == "new" else "_optical.json")
        )
        phones = EVIDENCE / (
            tag + ("_phone_sources.json" if cohort == "new" else "_phones.json")
        )
        pairs = read(EVIDENCE / (tag + "_pairs.json"))
        source, front = read(optics), read(phones)
        if sha256(phones) != pairs["front_manifest_sha256"]:
            raise ValueError("Phone manifest changed")
        seconds = source.get("seconds", 30)
        for who, info in front["members"].items():
            path = cache / info["member"]
            if sha256(path) != info["sha256"]:
                raise ValueError("Phone file changed")
            raw = phone(path, who, "front", seconds)
            signals, _ = optical_data(cache, source["members"][who], seconds)
            for row in pairs["rows"]:
                if row["person"] != "Capital/" + who:
                    continue
                a, b = row["frames"]
                lo, hi = row["optical_frames"]
                ref, marked, _ = capture_reference(signals, lo, hi, 120, rules)
                if (
                    ref["anatomical"]["agreement"]["verdict"] != row["reference"]
                    or len(marked) != (b - a + 1) * 4
                ):
                    raise ValueError("New anatomical reference or clock changed")
                mask = marked[::4]
                both = np.stack(
                    [signals[k][lo : hi + 1 : 4] for k in ("bell", "harrington")]
                )
                normal = (np.abs(both) <= rules.squat_symmetry_pass_max_deg).all(axis=0)
                y = np.where(mask != 0, mask, np.where(normal, 0.0, np.nan))
                if row["reference"] == "unknown":
                    y[:] = np.nan
                xy, valid = pixel_joints(raw[a : b + 1], DIMS[-1], False)
                result.append(
                    dict(
                        person=row["person"],
                        source="Capital",
                        cohort="Capital/" + cohort,
                        frames=[a, b],
                        time=clock(a, b),
                        reference=row["reference"],
                        ref_mask=mask,
                        x=design(np.where(valid[:, :, None], xy, np.nan)),
                        y=y,
                    )
                )
    return result


def window_support(r, rules):
    marked, observed = r["ref_mask"], np.isfinite(r["x"]).all(axis=1)
    active = marked != 0

    def sustained(mask):
        signal = np.where(mask, marked * rules.squat_symmetry_fail_min_deg, np.nan)
        return bool(signed_runs(signal, r["time"], rules))

    return dict(
        positive_frames=int(active.sum()),
        observed_positive_frames=int((active & observed).sum()),
        possible_sustained=sustained(active),
        observed_sustained=sustained(active & observed),
    )


def run(cache, old_optics, old_phones, out, support_only=False):
    rules = load_config(RULES).rules
    old = observations(old_optics, old_phones, rules)
    for r in old:
        r["cohort"] = r["source"] + "/earlier"
    rows = old + additional(cache, rules)
    unique = set()
    for r in rows:
        key = (r["person"], *r["frames"])
        if key in unique:
            raise ValueError("Duplicate source repetition")
        unique.add(key)
        r["relative"] = stance_relative(r["x"])
    if support_only:
        checked = [
            {
                **{
                    k: r[k]
                    for k in ("person", "source", "cohort", "frames", "reference")
                },
                **window_support(r, rules),
            }
            for r in rows
        ]
        cohorts = {}
        for name in sorted({r["cohort"] for r in checked}):
            group = [
                r for r in checked if r["cohort"] == name and r["reference"] == "fail"
            ]
            cohorts[name] = {
                "reference_errors": len(group),
                **{
                    k: sum(r[k] for r in group)
                    for k in (
                        "positive_frames",
                        "observed_positive_frames",
                        "possible_sustained",
                        "observed_sustained",
                    )
                },
            }
        write_json(out, dict(plan_sha256=sha256(PLAN), cohorts=cohorts, rows=checked))
        return
    output, folds = [], {}
    for person in sorted({r["person"] for r in rows}):
        fits = {}
        folds[person] = {}
        for pool, donors in (("previous", old), ("expanded", rows)):
            train = [r for r in donors if r["person"] != person]
            for feat in ("x", "relative"):
                training = [{**r, "x": r[feat]} for r in train]
                x, y, w, ledger = balanced_samples(training)
                tag = pool + "/" + feat
                fits[tag] = fit_classifiers(x, y, w, ("fourier",))["fourier"]
                folds[person][tag] = ledger
        for r in (r for r in rows if r["person"] == person):
            rec = {
                k: r[k] for k in ("person", "source", "cohort", "frames", "reference")
            }
            rec["methods"] = {}
            for tag, clf in fits.items():
                probs = probabilities(clf, r[tag.split("/")[1]])
                for threshold in (0.60, 0.80):
                    obs = decide(probs, r["time"], threshold, rules)
                    rec["methods"][f"{tag}/{threshold:.2f}"] = {
                        **obs,
                        **signed_comparison(obs, r["ref_mask"], r["time"], rules),
                    }
            output.append(rec)
    tables = {}
    for field in ("cohort", "person", "source"):
        groups = defaultdict(list)
        for r in output:
            groups[r[field]].append({**r, **r["methods"]})
        tables[field] = {}
        for g, group in sorted(groups.items()):
            table = {name: score(group, name) for name in group[0]["methods"]}
            for name, v in table.items():
                v["errors_with_emitted_same_side_run"] = sum(
                    r["reference"] == "fail"
                    and r[name]["decision"] == "fail"
                    and r[name]["sustained_same_side"]
                    for r in group
                )
            tables[field][g] = table
            if field == "cohort":
                v = table["expanded/relative/0.60"]
                print(
                    g,
                    len(group),
                    v["macro_f1"],
                    v["false_positive"],
                    v["rejected_known"],
                    v["same_side_frames"],
                    v["native_reference_active_camera_frames"],
                    flush=True,
                )
    write_json(
        out, dict(plan_sha256=sha256(PLAN), folds=folds, rows=output, tables=tables)
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for option in ("cache", "previous-optical", "previous-phones", "out"):
        p.add_argument("--" + option, type=Path, required=True)
    p.add_argument("--window-support", action="store_true")
    args = p.parse_args()
    if args.out.exists():
        raise FileExistsError(args.out)
    run(
        args.cache,
        args.previous_optical,
        args.previous_phones,
        args.out,
        args.window_support,
    )
