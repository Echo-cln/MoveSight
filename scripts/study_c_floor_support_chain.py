"""Test whether wrist-to-toe support coordinates separate side-view floor posture across people."""

import argparse
from collections import Counter
from pathlib import Path

import numpy as np
from capture_c_floor_support_chain import MEMBERS, PLAN, read_tracks
from report_c_effectiveness import subject_interval, summarize
from study_c_external_floor_panels import LABEL, floor, inputs, prior_results
from study_c_upper_arm import CONFIG

VARIANTS = ("wrist_ankle", "wrist_toe")
MODELS = ("logistic", "forest")


def posture(points, side, size, extended):
    ids = (15, 31, 11, 23, 25, 27) if extended else (15, 27, 11, 23, 27)
    raw = [points.get(j + side) for j in ids]
    if any(
        p is None
        or not (
            0 <= p[0] <= 1 and 0 <= p[1] <= 1 and 0.6 <= p[2] <= 1 and 0.5 <= p[3] <= 1
        )
        for p in raw
    ):
        return None
    xy = np.array([p[:2] for p in raw]) * size
    wrist, foot = xy[:2]
    axis = foot - wrist
    length = np.linalg.norm(axis)
    if length < 20 or abs(axis[0]) <= abs(axis[1]):
        return None
    u = axis / length
    up = np.sign(u[0]) * np.array([u[1], -u[0]])
    coordinates = (xy[2:] - wrist) @ np.column_stack((u, up)) / length
    sh, hip, ankle = coordinates[0], coordinates[1], coordinates[-1]

    def residual(a, b, q):
        d = b - a
        norm = np.linalg.norm(d)
        if d[0] <= 0 or norm * length < 5:
            return None
        return (d[0] * (q[1] - a[1]) - d[1] * (q[0] - a[0])) / norm

    hip_deviation = residual(sh, ankle, hip)
    if hip_deviation is None:
        return None
    if not extended:
        return [sh[1], hip[1], sh[0], hip[0], hip_deviation]
    kn = coordinates[2]
    knee_deviation = residual(hip, ankle, kn)
    if knee_deviation is None:
        return None
    return [*coordinates[:, 1], sh[0], hip[0], kn[0], hip_deviation, knee_deviation]


def trajectory(times, values, turning, height_count):
    ids = [i for i, v in enumerate(values) if v is not None]
    times = np.asarray(times)
    if not len(times) or len(times) != len(values) or np.any(np.diff(times) <= 0):
        raise ValueError("Missing or non-monotonic camera clock")
    stamp = times[ids]
    gap = int(np.diff(np.r_[times[0], stamp, times[-1]]).max())
    coverage = {"valid": len(ids), "frames": len(values), "max_gap_ms": gap}
    if turning is None or len(ids) < 0.75 * len(values) or gap > 200:
        return None, coverage
    measured = np.array([values[i] for i in ids])
    phases = [
        measured[stamp < turning - 100],
        measured[abs(stamp - turning) <= 100],
        measured[stamp > turning + 100],
    ]
    if any(len(g) == 0 for g in phases):
        return None, coverage
    early, turn, late = (np.median(g, axis=0) for g in phases)
    lo, hi = np.quantile(measured, [0.10, 0.90], axis=0)
    return np.concatenate(
        (
            early,
            turn,
            late,
            lo,
            hi,
            (turn - early)[:height_count],
            (turn - late)[:height_count],
        )
    ), coverage


def measurements(path):
    header, tracks = read_tracks(path)
    prior = prior_results()
    rules = floor.load_config(CONFIG).rules
    result, visited = [], set()
    for panel, clip_id, clip, frames, person in inputs():
        first, last = frames[0][0], frames[-1][0]
        who, label, _, base, seconds = prior.pop((panel, clip_id, first, last))
        meta = header["movies"][clip_id]
        if who != person or (clip["source_sha256"], clip["roi"]) != (
            meta["sha256"],
            meta["roi"],
        ):
            raise ValueError(
                "Archived observations disagree on the person, movie or crop"
            )
        side, turn, points = floor.side_and_turn(frames, clip, rules)
        times = np.array([r[1] for r in frames])
        turning = None if turn is None else times[turn - first]
        collected = {mode: [] for mode in VARIANTS}
        for (i, t, w, h, _), joints in zip(frames, points, strict=True):
            k = (clip_id, i)
            pts, matched, extra = tracks[k]
            if pts != t:
                raise ValueError("Knee/toe clock differs from the existing DTO")
            visited.add(k)
            collected["wrist_ankle"].append(posture(joints, side, (w, h), False))
            collected["wrist_toe"].append(
                posture(joints | extra, side, (w, h), True)
                if joints and matched
                else None
            )
        features, quality = {}, {}
        for mode, num_heights in zip(VARIANTS, (2, 4), strict=True):
            features[mode], quality[mode] = trajectory(
                times, collected[mode], turning, num_heights
            )
            quality[mode]["eligible"] = features[mode] is not None
        result.append(
            {
                "person": person,
                "panel": panel,
                "clip": clip_id,
                "frames": [first, last],
                "label": label,
                "held_18": base,
                "duration_seconds": seconds,
                "observations": quality,
                "features": features,
                "predictions": {},
            }
        )
    if prior or visited != set(tracks) or len(result) != 260:
        raise ValueError("Missing or unreviewed support-chain rows")
    return result, {
        "unique_frames": len(tracks),
        "original_tracks_matched": sum(r[1] for r in tracks.values()),
        "extra_pose_available": sum(bool(r[2]) for r in tracks.values()),
        "unique_movies": len(header["movies"]),
    }


def fit(donors, mode):
    from sklearn.ensemble import ExtraTreesClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler

    valid = [
        r for r in donors if r["features"][mode] is not None and r["label"] != "unknown"
    ]
    counts = Counter((r["person"], r["label"]) for r in valid)
    people_per_class = Counter(label for _, label in counts)
    if set(people_per_class) != {"straight", "sag", "pike"}:
        raise ValueError("No observations for one training class")
    x = np.stack([r["features"][mode] for r in valid])
    y = [r["label"] for r in valid]
    w = np.array(
        [
            1.0 / (people_per_class[r["label"]] * counts[r["person"], r["label"]])
            for r in valid
        ]
    )
    w *= len(w) / w.sum()
    scale = StandardScaler().fit(x, sample_weight=w)
    x = scale.transform(x)
    models = {
        "logistic": LogisticRegression(C=1.0, max_iter=600),
        "forest": ExtraTreesClassifier(
            n_estimators=128, max_depth=4, min_samples_leaf=4, random_state=19, n_jobs=1
        ),
    }
    for model in models.values():
        model.fit(x, y, sample_weight=w)
    return (
        scale,
        models,
        {
            "people": sorted({p for p, _ in counts}),
            "counts": dict(Counter(y)),
            "people_per_class": dict(people_per_class),
        },
    )


def report(rows, name, field, pooled):
    decisions = [r["predictions"][name][field] for r in rows]
    series = [
        (LABEL[r["label"]], v, r["duration_seconds"], r["person"])
        for r, v in zip(rows, decisions, strict=True)
    ]
    stats = summarize(series)
    stats["on_subtype"] = {
        k: dict(
            Counter(v for r, v in zip(rows, decisions, strict=True) if r["label"] == k)
        )
        for k in LABEL
    }
    stats["direct_correct_subtype"] = sum(
        r["label"] in ("sag", "pike")
        and r["predictions"][name]["subtype"] == r["label"]
        for r in rows
    )
    if pooled:
        stats["person_resampled_metric"] = subject_interval(series)
    return stats


def run(path, out):
    if out.exists():
        raise FileExistsError(out)
    rows, capture = measurements(path)
    folds = {}
    for who in sorted({r["person"] for r in rows}):
        donors = [r for r in rows if r["person"] != who]
        query = [r for r in rows if r["person"] == who]
        for mode in VARIANTS:
            scale, models, detail = fit(donors, mode)
            if who in detail["people"]:
                raise ValueError("Query participant entered training")
            folds[who + "/" + mode] = detail
            for r in query:
                val = r["features"][mode]
                for kind, model in models.items():
                    label, confidence = "unknown", None
                    if val is not None:
                        p = model.predict_proba(scale.transform([val]))[0]
                        best = int(np.argmax(p))
                        confidence = float(p[best])
                        if confidence >= 0.50:
                            label = str(model.classes_[best])
                    decision = LABEL[label]
                    r["predictions"][mode + "/" + kind] = {
                        "subtype": label,
                        "probability": confidence,
                        "direct": decision,
                        "fallback_18": r["held_18"]
                        if decision == "unknown"
                        else decision,
                    }
    for r in rows:
        del r["features"]
    stats = {}
    for panel in ("original", "unused", "tail", "remaining", "all"):
        group = [r for r in rows if panel == "all" or r["panel"] == panel]
        stats[panel] = {
            name: {
                f: report(group, name, f, panel == "all")
                for f in ("direct", "fallback_18")
            }
            for name in rows[0]["predictions"]
        }
        print(
            panel,
            [
                (
                    k,
                    round(v["fallback_18"]["macro_f1"], 3),
                    v["fallback_18"]["false_positive"],
                    v["fallback_18"]["rejected_known"],
                )
                for k, v in stats[panel].items()
            ],
        )
    floor.write_json(
        out,
        {
            "plan_sha256": floor.sha256(PLAN),
            "tracks_sha256": floor.sha256(path),
            "membership_sha256": floor.sha256(MEMBERS),
            "capture": capture,
            "folds": folds,
            "panels": stats,
            "rows": rows,
        },
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--tracks", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    run(args.tracks, args.out)
