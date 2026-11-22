"""Compare hip position at matching shoulder elevations during descent and ascent."""

import argparse
from collections import Counter
from itertools import pairwise
from pathlib import Path

import numpy as np
from study_c_external_floor_panels import LABEL, floor, inputs, prior_results
from study_c_floor_support_chain import posture, report
from study_c_upper_arm import CONFIG

PLAN = floor.ROOT / "configs/c_floor_equal_shoulder_height.json"
FEATURES = ("static", "dynamic")
MODELS = ("logistic", "rbf")


def crossing(ordered, times, measurements, level):
    for a, b in pairwise(ordered):
        before, after = measurements[a], measurements[b]
        if abs(times[b] - times[a]) > 135 or after[0] <= before[0]:
            continue
        if before[0] <= level <= after[0]:
            fraction = (level - before[0]) / (after[0] - before[0])
            p = before + fraction * (after - before)
            return np.array([p[1], p[3] - p[2], p[4]]), [int(a), int(b)]
    return None, None


def equal_height(times, values, turn):
    times = np.asarray(times)
    if len(times) != len(values) or not len(times) or np.any(np.diff(times) <= 0):
        raise ValueError("Missing or non-increasing native times")
    good = np.array([v is not None for v in values])
    ids = np.flatnonzero(good)
    gap = int(np.diff(np.r_[times[0], times[good], times[-1]]).max())
    info = {
        "usable": len(ids),
        "frames": len(times),
        "max_gap_ms": gap,
        "crossings": [],
    }
    if turn is None or len(ids) < 0.75 * len(times) or gap > 200:
        return None, {**info, "reason": "turn_or_temporal_support"}
    y = np.array([v if v is not None else [np.nan] * 5 for v in values], dtype=float)
    groups = [
        ids[np.abs(times[ids] - turn) <= 100],
        ids[times[ids] <= times[0] + 150],
        ids[times[ids] >= times[-1] - 150],
    ]
    if any(not len(g) for g in groups):
        return None, {**info, "reason": "missing_endpoint_or_turn_height"}
    low, first, last = (float(np.median(y[g, 0])) for g in groups)
    high = min(first, last)
    info["shoulder_heights"] = [first, low, last]
    if high - low < 0.04:
        return None, {**info, "reason": "insufficient_shared_excursion"}
    descent, ascent = ids[times[ids] <= turn][::-1], ids[times[ids] >= turn]
    averages, changes = [], []
    for proportion in (0.2, 0.4, 0.6, 0.8):
        level = low + proportion * (high - low)
        down, d = crossing(descent, times, y, level)
        up, u = crossing(ascent, times, y, level)
        info["crossings"].append(
            {"level": float(level), "descent_indices": d, "ascent_indices": u}
        )
        if down is None or up is None:
            return None, {**info, "reason": "missing_paired_crossing"}
        averages.extend((up + down) / 2)
        changes.extend(up - down)
    static = np.r_[averages, low, high]
    return {"static": static, "dynamic": np.r_[averages, changes, low, high]}, {
        **info,
        "reason": None,
    }


def sample(panel, key, clip, track, person, label, held, seconds, rules):
    side, turn_frame, points = floor.side_and_turn(track, clip, rules)
    a, b = track[0][0], track[-1][0]
    if len(track) != b - a + 1:
        raise ValueError("Non-contiguous repetition frames")
    times = np.array([r[1] for r in track])
    values = [
        posture(p, side, (frame[2], frame[3]), False)
        for frame, p in zip(track, points, strict=True)
    ]
    turn = None if turn_frame is None else times[turn_frame - a]
    feats, detail = equal_height(times, values, turn)
    return {
        "panel": panel,
        "clip": key,
        "frames": [a, b],
        "person": person,
        "label": label,
        "held_18": held,
        "duration_seconds": seconds,
        "camera_turn_frame": turn_frame,
        "features": feats,
        "measurement": detail,
        "predictions": {},
    }


def earlier_rows():
    prior = prior_results()
    rules = floor.load_config(CONFIG).rules
    rows = []
    for panel, key, clip, track, person in inputs():
        who, label, _, base, seconds = prior.pop(
            (panel, key, track[0][0], track[-1][0])
        )
        if person != who:
            raise ValueError("Archived subject identity differs")
        rows.append(
            sample(panel, key, clip, track, person, label, base, seconds, rules)
        )
    if prior or len(rows) != 260:
        raise ValueError("Incomplete earlier population")
    return rows


def models(donors, view):
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler
    from sklearn.svm import SVC

    valid = [r for r in donors if r["features"] is not None and r["label"] != "unknown"]
    count = Counter((r["person"], r["label"]) for r in valid)
    people = Counter(label for _, label in count)
    if set(people) != {"straight", "sag", "pike"}:
        raise ValueError("Insufficient eligible donor classes")
    x = np.stack([r["features"][view] for r in valid])
    y = [r["label"] for r in valid]
    weights = np.array(
        [1 / (people[r["label"]] * count[r["person"], r["label"]]) for r in valid]
    )
    weights *= len(weights) / weights.sum()
    scaler = StandardScaler().fit(x, sample_weight=weights)
    z = scaler.transform(x)
    estimators = {
        "logistic": LogisticRegression(C=1.0, max_iter=600),
        "rbf": SVC(kernel="rbf", C=1.0, gamma=1 / x.shape[1]),
    }
    for model in estimators.values():
        model.fit(z, y, sample_weight=weights)
    detail = {
        "people": sorted({r["person"] for r in valid}),
        "class_counts": dict(Counter(y)),
        "people_per_class": dict(people),
    }
    return scaler, estimators, detail


def predict(donors, queries):
    folds = {}
    for person in sorted({r["person"] for r in queries}):
        training = [r for r in donors if r["person"] != person]
        current = [r for r in queries if r["person"] == person]
        for view in FEATURES:
            scaler, estimators, meta = models(training, view)
            if person in meta["people"]:
                raise ValueError("Query person entered fitting")
            folds[person + "/" + view] = meta
            usable = [r for r in current if r["features"] is not None]
            z = (
                scaler.transform(np.stack([r["features"][view] for r in usable]))
                if usable
                else None
            )
            for name, model in estimators.items():
                labels = iter(model.predict(z) if z is not None else ())
                for r in current:
                    subtype = (
                        str(next(labels)) if r["features"] is not None else "unknown"
                    )
                    direct = LABEL[subtype]
                    r["predictions"][view + "/" + name] = {
                        "subtype": subtype,
                        "direct": direct,
                        "fallback_18": r["held_18"] if direct == "unknown" else direct,
                    }
    return folds


def evaluate(rows, pooled):
    return {
        f"{view}/{model}": {
            scope: report(rows, f"{view}/{model}", scope, pooled)
            for scope in ("direct", "fallback_18")
        }
        for view in FEATURES
        for model in MODELS
    }


def save_study(out, rows, folds, provenance):
    panels = {
        p: evaluate([r for r in rows if r["panel"] == p], False)
        for p in sorted({r["panel"] for r in rows})
    }
    panels["all"] = evaluate(rows, True)
    for r in rows:
        f = r["features"]
        r["features"] = {k: v.tolist() for k, v in f.items()} if f is not None else None
    floor.write_json(
        out,
        {
            "plan_sha256": floor.sha256(PLAN),
            **provenance,
            "panels": panels,
            "folds": folds,
            "rows": rows,
        },
    )
    for panel, table in panels.items():
        print(
            panel,
            [
                (
                    n,
                    round(v["fallback_18"]["macro_f1"], 3)
                    if v["fallback_18"]["macro_f1"] is not None
                    else None,
                    v["fallback_18"]["false_positive"],
                    v["fallback_18"]["rejected_known"],
                )
                for n, v in table.items()
            ],
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    if args.out.exists():
        raise FileExistsError(args.out)
    train = earlier_rows()
    folds = predict(train, train)
    save_study(
        args.out,
        train,
        folds,
        {"training_scope": "other participants in the 260-cycle archive"},
    )
