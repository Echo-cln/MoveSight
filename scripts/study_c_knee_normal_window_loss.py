"""Train frontal knee estimates against the most alarm-like window of each normal squat."""

import argparse
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

import numpy as np
from confirm_c_capital10_phone_knees import phone
from confirm_c_knee_clock_invariant_control import LOCK, PERSON
from fetch_c_external_motion import EVIDENCE
from study_c_continuous_leg_optics import temporal_support
from study_c_dual_squat import DIMS
from study_c_expanded_camera_knees import additional
from study_c_frontal_knee_alignment import RULES
from study_c_knee_matched_controls import cached_cases, source_id
from study_c_paired_leg_training import score
from study_c_profile_knee_transfer import clock, pixel_joints
from study_c_projected_knee_motion import design
from study_c_side_pushups import ROOT, load_config, read, sha256, write_json
from study_c_signed_knee_state import observations
from study_c_temporal_optical_knees import signed_comparison

PLAN = ROOT / "configs/c_knee_normal_window_loss.json"
PRIOR = EVIDENCE / "knee_matched_controls.json"
CONTROL = EVIDENCE / "knee_clock_invariant_control.json"
LOSSES = ("whole_normal", "mean_normal")
CUTOFFS = np.arange(-3, 3.25, 0.5)


def camera_windows(x, time):
    """Make one shortest complete 100-ms window per start, with both directional designs."""
    if x.shape != (len(time), 50) or not len(time) or np.any(np.diff(time) <= 0):
        raise ValueError("Expected 50 frontal channels on a strictly increasing clock")
    valid, coverage, longest = temporal_support(x, time)
    ends = np.searchsorted(time, time + 100)
    starts = np.flatnonzero(ends < len(time))
    ends = ends[starts]
    missing = np.r_[0, np.cumsum(~valid)]
    gaps = np.r_[0, np.cumsum(np.diff(time) > 50)]
    keep = (missing[ends + 1] == missing[starts]) & (gaps[ends] == gaps[starts])
    starts, ends = starts[keep], ends[keep]
    sums = np.vstack([np.zeros(50), np.cumsum(np.where(valid[:, None], x, 0), axis=0)])
    means = (sums[ends + 1] - sums[starts]) / (ends - starts + 1)[:, None]
    right = np.column_stack((means, abs(means[:, :10])))
    left = right.copy()
    left[:, :40] *= -1
    covered = np.zeros(len(time) + 1, dtype=int)
    np.add.at(covered, starts, 1)
    np.add.at(covered, ends + 1, -1)
    return {
        "features": np.stack([left, right], axis=1),
        "bounds": np.column_stack([starts, ends]),
        "time": time,
        "enough": longest is not None and coverage >= 0.75 and longest <= 100,
        "complete": bool(valid.all() and np.all(np.cumsum(covered)[:-1] > 0)),
    }


def attach_observations(row):
    cam = camera_windows(row["x"], row["time"])
    ref = row["ref_mask"]
    labels = np.array(
        [
            int(ref[a]) if ref[a] and np.all(ref[a : b + 1] == ref[a]) else 0
            for a, b in cam["bounds"]
        ],
        dtype=int,
    )
    return {**row, "camera": cam, "event": labels}


def equal_cycle_weights(people):
    counts = Counter(people)
    return np.array([1 / (len(counts) * counts[p]) for p in people])


def donors_data(donors):
    from sklearn.preprocessing import StandardScaler

    normal, errors = [], []
    for r in donors:
        x = r["camera"]["features"]
        if not len(x) or not r["camera"]["enough"]:
            continue
        if r["reference"] == "pass":
            normal.append((r["person"], x))
        elif r["reference"] == "fail":
            use = np.flatnonzero(r["event"])
            if len(use):
                true_side = (r["event"][use] == 1).astype(int)
                errors.append(
                    (
                        r["person"],
                        np.stack((x[use, true_side], x[use, 1 - true_side]), axis=1),
                    )
                )
    if not errors or not normal:
        raise ValueError("A donor fold has no confirmed event or no normal cycle")
    cycles = normal + errors
    shapes = [x.reshape(-1, x.shape[-1]) for _, x in cycles]
    weights = equal_cycle_weights([p for p, _ in cycles])
    all_rows = np.concatenate(shapes)
    all_weights = np.concatenate(
        [np.full(len(x), w / len(x)) for x, w in zip(shapes, weights, strict=True)]
    )
    scaler = StandardScaler().fit(all_rows, sample_weight=all_weights)
    # An almost constant measurement cannot support an arbitrarily large coefficient.
    scaler.scale_[scaler.scale_ < 1e-8] = 1
    norm = np.clip(scaler.transform(all_rows), -5, 5)
    chunks = np.split(norm, np.cumsum([len(x) for x in shapes])[:-1])
    n = len(normal)
    lengths = np.array([len(x) for x in chunks[:n]])
    positive = np.concatenate([x[::2] for x in chunks[n:]])
    opposite = np.concatenate([x[1::2] for x in chunks[n:]])
    error_weights = equal_cycle_weights([p for p, _ in errors])
    event_weights = np.concatenate(
        [
            np.full(len(x), w / len(x))
            for (_, x), w in zip(errors, error_weights, strict=True)
        ]
    )
    training = (
        positive,
        opposite,
        event_weights,
        np.concatenate(chunks[:n]),
        lengths,
        equal_cycle_weights([p for p, _ in normal]),
    )
    return (
        scaler,
        training,
        {
            "positive_repetitions": dict(sorted(Counter(p for p, _ in errors).items())),
            "normal_repetitions": dict(sorted(Counter(p for p, _ in normal).items())),
            "true_direction_windows": len(positive),
            "normal_two_direction_windows": int(lengths.sum()),
        },
    )


def objective(theta, training, mode):
    from scipy.special import expit

    pos, opp, wp, neg, sizes, wn = training
    w, b = theta[:-1], theta[-1]
    zp, zo, zn = pos @ w + b, opp @ w + b, neg @ w + b
    value = 0.50 * (wp @ np.logaddexp(0, -zp)) + 0.10 * (wp @ np.logaddexp(0, zo))
    dp, do = -0.50 * wp * expit(-zp), 0.10 * wp * expit(zo)
    if mode == "whole_normal":
        starts = np.r_[0, np.cumsum(sizes)[:-1]]
        maxima = np.maximum.reduceat(zn, starts)
        ex = np.exp((zn - np.repeat(maxima, sizes)) / 0.20)
        sums = np.add.reduceat(ex, starts)
        pooled = maxima + 0.20 * np.log(sums / sizes)
        value += 0.40 * (wn @ np.logaddexp(0, pooled))
        dn = np.repeat(0.40 * wn * expit(pooled) / sums, sizes) * ex
    elif mode == "mean_normal":
        weights = 0.40 * np.repeat(wn / sizes, sizes)
        value += weights @ np.logaddexp(0, zn)
        dn = weights * expit(zn)
    else:
        raise ValueError("Unknown normal-cycle loss")
    grad = pos.T @ dp + opp.T @ do + neg.T @ dn + 0.05 * w
    return float(value + 0.025 * (w @ w)), np.r_[grad, dp.sum() + do.sum() + dn.sum()]


def train(rows):
    from scipy.optimize import minimize

    scaler, training, info = donors_data(rows)
    models = {}
    for mode in LOSSES:
        result = minimize(
            objective,
            np.zeros(training[0].shape[1] + 1),
            args=(training, mode),
            method="L-BFGS-B",
            jac=True,
            options={"maxiter": 400, "gtol": 1e-7, "ftol": 1e-12},
        )
        if not result.success or np.max(abs(result.jac)) >= 1e-4:
            raise ValueError(
                f"Normal-cycle fit did not converge for {mode}: {result.message}"
            )
        models[mode] = scaler, result.x
    return models, info


def infer(model, camera):
    x = camera["features"]
    if not len(x):
        return np.empty((0, 2))
    scaler, theta = model
    z = np.clip(scaler.transform(x.reshape(-1, x.shape[-1])), -5, 5)
    return (z @ theta[:-1] + theta[-1]).reshape(-1, 2)


def disposition(camera, logits, cutoff):
    result = {"decision": "unknown", "windows_ms": []}
    if not camera["enough"] or not len(logits):
        return result
    above = logits.max(axis=1) > cutoff
    if not above.any():
        if camera["complete"]:
            result["decision"] = "pass"
        return result
    votes = np.sign(logits[above, 1] - logits[above, 0]).astype(int)
    if np.any(votes == 0):
        return result
    t = camera["time"]
    active = np.zeros((len(t) + 1, 2), dtype=int)
    intervals = camera["bounds"][above]
    columns = (votes == 1).astype(int)
    np.add.at(active, (intervals[:, 0], columns), 1)
    np.add.at(active, (intervals[:, 1] + 1, columns), -1)
    active = np.cumsum(active, axis=0)[:-1] > 0
    if np.any(active.all(axis=1)):
        return result
    for column, side in enumerate(("left", "right")):
        idx = np.flatnonzero(active[:, column])
        split = np.flatnonzero((np.diff(idx) > 1) | (np.diff(t[idx]) > 50)) + 1
        for block in np.split(idx, split):
            if not len(block):
                continue
            a, b = t[block[0]], t[block[-1]]
            confirm = t[np.searchsorted(t, a + 100)]
            if confirm > b:
                raise ValueError("Shortened a qualified camera window")
            result["windows_ms"].append(
                {"ms": list(map(int, (a, confirm, b))), "more_flexed": side}
            )
    result["windows_ms"].sort(key=lambda v: v["ms"][0])
    result["decision"] = "fail"
    return result


def grade(r, logits, cutoff, rules):
    out = disposition(r["camera"], logits, cutoff)
    return {**out, **signed_comparison(out, r["ref_mask"], r["time"], rules)}


def threshold_counts(r, logits, rules):
    # Unknown optical references never choose the cutoff.
    outcome = np.zeros((len(CUTOFFS), 3, 2), dtype=int)
    if r["reference"] == "unknown":
        return outcome
    actual = int(r["reference"] == "fail")
    for i, cutoff in enumerate(CUTOFFS):
        d = grade(r, logits, cutoff, rules)
        if d["decision"] == "pass":
            outcome[i, 0, actual] = 1
        elif d["decision"] == "fail":
            outcome[i, 1, actual] = 1
            outcome[i, 2, actual] = int(actual and d["sustained_same_side"])
    return outcome


def cutoffs(counts, references):
    if set(references) != {"fail", "pass"}:
        raise ValueError("Threshold calibration needs both known optical classes")
    options = []
    for c, tally in zip(CUTOFFS, counts, strict=True):
        yes_pass, yes_fail, localized = tally
        pass_f1 = 2 * yes_pass[0] / (references["pass"] + sum(yes_pass))
        denominator = references["fail"] + sum(yes_fail)
        options.append(
            {
                "cutoff": float(c),
                "false_positive": int(yes_fail[0]),
                "ordinary": float((pass_f1 + 2 * yes_fail[1] / denominator) / 2),
                "localized": float((pass_f1 + 2 * localized[1] / denominator) / 2),
            }
        )
    selected = {
        k: max(options, key=lambda r: (r[k], -r["false_positive"], r["cutoff"]))[
            "cutoff"
        ]
        for k in ("ordinary", "localized")
    }
    return {"fixed": 0.0, **selected}, options


def control_rows(dual):
    record = read(CONTROL)
    member = "03_markerless_data/01/front/Squat.csv"
    digest = record["sources"][member]["sha256"]
    if digest != read(LOCK)[member]["sha256"] or digest != sha256(dual / member):
        raise ValueError("Independent control phone changed")
    front = phone(dual / member, "01", "front", 30)
    cases = []
    for row in record["rows"]:
        a, b = row["frames"]
        xy, valid = pixel_joints(front[a : b + 1], DIMS[-1], False)
        cases.append(
            {
                **row,
                "source": "Capital",
                "time": clock(a, b),
                "x": design(np.where(valid[:, :, None], xy, np.nan)),
                "ref_mask": np.zeros(b - a + 1, dtype=int),
            }
        )
    return cases


def assess(rows, models, selected, rules):
    records = []
    for r in rows:
        entry = {k: r[k] for k in ("person", "frames", "reference")}
        entry["source"] = r["person"].split("/")[0]
        entry["camera_windows"] = len(r["camera"]["bounds"])
        entry["optical_sustained_camera_windows"] = int(np.count_nonzero(r["event"]))
        entry["methods"] = {}
        for mode, model in models.items():
            logits = infer(model, r["camera"])
            for k, c in selected[mode].items():
                entry["methods"][f"{mode}/{k}"] = grade(r, logits, c, rules)
        records.append(entry)
    return records


def tables(rows):
    merged = [{**r, **r["methods"]} for r in rows]
    return {method: score(merged, method) for method in rows[0]["methods"]}


def run(cache, optical, phones, dual, out):
    rules = load_config(RULES).rules
    raw = observations(optical, phones, rules) + additional(cache, rules)
    data = [attach_observations(r) for r in raw]
    previous = {source_id(r): r["reference"] for r in read(PRIOR)["rows"]}
    panel = {source_id(r): r["reference"] for r in data}
    if (
        previous != panel
        or len(data) != len(panel)
        or PERSON in {r["person"] for r in data}
    ):
        raise ValueError("Paired cohort mismatch")
    tails = [
        attach_observations(r) for r in cached_cases(cache, optical, phones, rules)
    ]
    controls = [attach_observations(r) for r in control_rows(dual)]
    if panel.keys() & {source_id(r) for r in tails + controls}:
        raise ValueError("Temporal or control repetition overlaps the learning panel")
    by_person = defaultdict(list)
    for r in data:
        by_person[r["person"]].append(r)
    people = sorted(by_person)
    bins = {
        p: {m: np.zeros((len(CUTOFFS), 3, 2), dtype=int) for m in LOSSES}
        for p in [*people, PERSON]
    }
    for a, b in combinations(people, 2):
        models, _ = train([r for r in data if r["person"] not in (a, b)])
        for test, donor in ((a, b), (b, a)):
            for r in by_person[donor]:
                for m in LOSSES:
                    bins[test][m] += threshold_counts(
                        r, infer(models[m], r["camera"]), rules
                    )
    output, late, outside, folds = [], [], [], {}
    for p in [*people, PERSON]:
        training = [r for r in data if r["person"] != p]
        models, info = train(training)
        counts = Counter(
            r["reference"] for r in training if r["reference"] in ("pass", "fail")
        )
        selected, grid = {}, {}
        for m in LOSSES:
            selected[m], grid[m] = cutoffs(bins[p][m], counts)
            if p != PERSON:
                for r in by_person[p]:
                    bins[PERSON][m] += threshold_counts(
                        r, infer(models[m], r["camera"]), rules
                    )
        folds[p] = {
            "donors": sorted({r["person"] for r in training}),
            "training": info,
            "inner_known": dict(counts),
            "cutoffs": selected,
            "inner_scores": grid,
        }
        if p == PERSON:
            outside = assess(controls, models, selected, rules)
        else:
            output.extend(assess(by_person[p], models, selected, rules))
            late.extend(
                assess([r for r in tails if r["person"] == p], models, selected, rules)
            )
    if len(late) != len(tails):
        raise ValueError("Missing cached temporal cases")
    groups = {"all": output, "cached_tail": late, "clock_control": outside}
    groups.update(
        {
            k: [r for r in output if k in (r["person"], r["source"])]
            for k in ["REHAB24", "Capital", *people]
        }
    )
    results = {k: tables(rows) for k, rows in groups.items()}
    write_json(
        out,
        {
            "plan_sha256": sha256(PLAN),
            "panel_sha256": sha256(PRIOR),
            "control_sha256": sha256(CONTROL),
            "source_bytes_added": 0,
            "folds": folds,
            "tables": results,
            "rows": output,
            "cached_rows": late,
            "control_rows": outside,
        },
    )
    for group in ("all", "cached_tail", "clock_control"):
        print(
            group,
            {
                m: (
                    s["macro_f1"],
                    s["false_positive"],
                    s["wrong_pass"],
                    s["rejected_known"],
                    s["sustained_same_side"],
                )
                for m, s in results[group].items()
            },
            flush=True,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("cache", "previous-optical", "previous-phones", "out"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument(
        "--dual", type=Path, default=ROOT / "data/public/c_camera_followup/dual"
    )
    args = parser.parse_args()
    if args.out.exists():
        raise FileExistsError(args.out)
    run(args.cache, args.previous_optical, args.previous_phones, args.dual, args.out)
