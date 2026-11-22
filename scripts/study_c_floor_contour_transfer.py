"""Test silhouette evidence and transfer it to a classifier using only public pose landmarks."""

import argparse
from collections import Counter
from pathlib import Path

import numpy as np
from capture_c_floor_contours import PLAN, TRACKS, all_segments, read_contours
from study_c_external_floor_panels import LABEL, floor, prior_results
from study_c_floor_evidence_frame_transfer import supported_cue
from study_c_floor_support_chain import posture, report
from study_c_floor_support_line_range import INDEX as GAP_INDEX
from study_c_floor_support_line_range import REVIEW as GAP_REVIEW
from study_c_trunk_frame_transfer import vector
from study_c_uncounted_floor import SCORES
from study_c_upper_arm import CONFIG

CUTOFFS = (0.60, 0.80)


def collect(path):
    header, contours = read_contours(path)
    gaps = {r["alias"]: r["clip"] for r in floor.read(GAP_INDEX)["rows"]}
    unseen = {
        (gaps[r["alias"]], r["first"], r["last"]): r
        for r in floor.read(GAP_REVIEW)["rows"]
        if r["first"] is not None
    }
    baselines = prior_results()
    for r in floor.read(SCORES)["rows"]:
        trunk = r["trunk"]
        baselines["uncounted", r["clip"], *r["frames"]] = (
            r["person"],
            trunk["subtype"],
            None,
            trunk["held_18"],
            r["duration_seconds"],
        )
    rules = floor.load_config(CONFIG).rules
    rows, visited = [], set()
    for panel, key, clip, track, who in all_segments():
        a, b = track[0][0], track[-1][0]
        times = np.array([f[1] for f in track])
        if [f[0] for f in track] != list(range(a, b + 1)) or (
            np.diff(times) <= 0
        ).any():
            raise ValueError("Invalid source frame sequence")
        person, label, _, base, seconds = baselines.pop((panel, key, a, b))
        if panel == "unused":
            ref = unseen.pop((key, a, b))
        else:
            (ref,) = [r for r in clip["reps"] if (r["first"], r["last"]) == (a, b)]
        meta = header["movies"][key]
        if (who, label, clip["source_sha256"], clip["roi"]) != (
            person,
            ref["trunk"],
            meta["sha256"],
            meta["roi"],
        ):
            raise ValueError("A source, crop, subject, or visual label changed")
        support = times[[i - a for i in ref["trunk_frames"]]]
        near = np.min(abs(times[:, None] - support), axis=1) <= 100
        side, _, observed = floor.side_and_turn(track, clip, rules)
        pose = np.full((len(track), 12), np.nan)
        edges = np.full((len(track), 12), np.nan)
        reasons = Counter()
        for off, (f, points) in enumerate(zip(track, observed, strict=True)):
            i, t, w, h, _ = f
            stamp, matched, values = contours[key, i]
            if stamp != t:
                raise ValueError("Silhouette and pose clocks differ")
            visited.add((key, i))
            v = vector([points.get(j + side) for j in (11, 23, 27)], (w, h))
            u = posture(points, side, (w, h), False)
            if v is not None and u is not None:
                pose[off] = v + u
            edge = values[side]
            if isinstance(edge, list):
                if not matched or not points:
                    raise ValueError("Silhouette has no matching foreground pose")
                edges[off] = np.asarray(edge) * header["distance_unit"]
                reasons["measured"] += 1
            else:
                reasons[edge] += 1
        rows.append(
            {
                "panel": panel,
                "person": person,
                "clip": key,
                "frames": [a, b],
                "label": label,
                "held_18": base,
                "duration_seconds": seconds,
                "pose": pose,
                "teacher": np.column_stack((pose, edges)),
                "times": times,
                "use_for_label": np.ones(len(track), bool)
                if label == "straight"
                else near,
                "contour_frames": dict(reasons),
                "predictions": {},
            }
        )
    if baselines or unseen or visited != set(contours) or len(rows) != 276:
        raise ValueError("Incomplete five-panel floor evaluation")
    captures = {
        "movies": len(header["movies"]),
        "unique_frames": len(visited),
        "landmarks_match": sum(v[1] for v in contours.values()),
        "any_side_measured": sum(
            any(isinstance(s, list) for s in v[2]) for v in contours.values()
        ),
    }
    return rows, captures


def samples(donors, field):
    chunks = []
    for r in donors:
        x = r[field]
        keep = np.isfinite(x).all(axis=1) & r["use_for_label"]
        if r["label"] != "unknown" and keep.any():
            chunks.append((r["person"], r["label"], x[keep]))
    reps = Counter((p, c) for p, c, _ in chunks)
    people = Counter(c for _, c in reps)
    if set(people) != {"straight", "sag", "pike"}:
        raise ValueError("Missing a donor posture")
    x = np.vstack([f for _, _, f in chunks])
    y = np.concatenate([np.full(len(f), c) for _, c, f in chunks])
    weights = np.concatenate(
        [np.full(len(f), 1 / (people[c] * reps[p, c] * len(f))) for p, c, f in chunks]
    )
    return (
        x,
        y,
        weights * len(weights) / weights.sum(),
        {
            "people": sorted({p for p, _ in reps}),
            "people_per_class": dict(people),
            "frames": dict(Counter(str(c) for c in y)),
        },
    )


def fit(x, y, weights, soft=None):
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler

    scale = StandardScaler().fit(x, sample_weight=weights)
    z = scale.transform(x)
    classes = np.unique(y)
    if soft is not None:
        if soft.shape != (len(y), len(classes)) or not np.allclose(soft.sum(axis=1), 1):
            raise ValueError("Invalid teaching probabilities")
        weights = (weights[:, None] * soft).ravel()
        z = np.repeat(z, len(classes), axis=0)
        y = np.tile(classes, len(y))
    clf = LogisticRegression(C=1.0, max_iter=600).fit(z, y, sample_weight=weights)
    return scale, clf


def fit_models(donors):
    plain, y, w, control_rows = samples(donors, "pose")
    hard = fit(plain, y, w)
    paired, y, w, teacher_rows = samples(donors, "teacher")
    teacher = fit(paired, y, w)
    soft = teacher[1].predict_proba(teacher[0].transform(paired))
    mixed = (soft + (y[:, None] == teacher[1].classes_)) / 2
    student = fit(paired[:, :12], y, w, mixed)
    return {"pose": hard, "teacher": teacher, "student": student}, {
        "pose": control_rows,
        "teacher_and_student": teacher_rows,
    }


def classify(probs, classes, t, first, cutoff):
    good = np.flatnonzero(np.isfinite(probs).all(axis=1))
    gap = int(np.diff(np.r_[t[0], t[good], t[-1]]).max())
    if len(good) < 0.75 * len(t) or gap > 200:
        return "unknown", None, "temporal_support"
    cue = supported_cue(good, t, probs[good], classes, cutoff)
    if cue:
        positions = cue["native_offset"]
        return (
            cue["type"],
            {"source_frames": [first + i for i in positions], "ms": cue["interval_ms"]},
            None,
        )
    if np.median(probs[good, list(classes).index("straight")]) >= 0.50:
        return "straight", None, None
    return "unknown", None, "insufficient_class_evidence"


def evaluate(batch, name, pooled):
    results = {}
    for field in ("direct", "supplement"):
        v = report(batch, name, field, pooled)
        v["previous_wrong_passes_corrected"] = sum(
            r["label"] in ("sag", "pike")
            and r["held_18"] == "pass"
            and r["predictions"][name][field] == "fail"
            for r in batch
        )
        v["additional_false_corrections"] = sum(
            r["label"] == "straight"
            and r["held_18"] != "fail"
            and r["predictions"][name][field] == "fail"
            for r in batch
        )
        results[field] = v
    return results


def study(path, out):
    if out.exists():
        raise FileExistsError(out)
    rows, capture = collect(path)
    folds = {}
    for who in sorted({r["person"] for r in rows}):
        donors = [r for r in rows if r["person"] != who and r["panel"] != "uncounted"]
        models, details = fit_models(donors)
        if any(who in d["people"] for d in details.values()):
            raise ValueError("Held participant in fitting")
        folds[who] = details
        for r in (r for r in rows if r["person"] == who):
            for name, (scale, clf) in models.items():
                x = r["teacher"] if name == "teacher" else r["pose"]
                ok = np.isfinite(x).all(axis=1)
                probs = np.full((len(x), 3), np.nan)
                if ok.any():
                    probs[ok] = clf.predict_proba(scale.transform(x[ok]))
                for cutoff in CUTOFFS:
                    pred, window, reason = classify(
                        probs, clf.classes_, r["times"], r["frames"][0], cutoff
                    )
                    r["predictions"][f"{name}/{cutoff:.2f}"] = {
                        "subtype": pred,
                        "direct": LABEL[pred],
                        "supplement": "fail" if LABEL[pred] == "fail" else r["held_18"],
                        "window": window,
                        "reason": reason,
                        "observed_frames": int(ok.sum()),
                    }
    panels = {}
    for group in [*sorted({r["panel"] for r in rows}), "all"]:
        subset = rows if group == "all" else [r for r in rows if r["panel"] == group]
        panels[group] = {
            name: evaluate(subset, name, group == "all")
            for name in rows[0]["predictions"]
        }
        print(
            group,
            [
                (
                    k,
                    v["supplement"]["macro_f1"],
                    v["supplement"]["false_positive"],
                    v["supplement"]["rejected_known"],
                )
                for k, v in panels[group].items()
            ],
        )
    for r in rows:
        for key in ("pose", "teacher", "times", "use_for_label"):
            del r[key]
    floor.write_json(
        out,
        {
            "plan_sha256": floor.sha256(PLAN),
            "contours_sha256": floor.sha256(path),
            "capture": capture,
            "training": folds,
            "panels": panels,
            "rows": rows,
        },
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--tracks", type=Path, default=TRACKS)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    study(args.tracks, args.out)
