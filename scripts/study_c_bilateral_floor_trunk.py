"""Participant-held-out generic floor trunk correction using signed angles and bilateral hip observations."""

import argparse
from collections import Counter
from functools import cache
from itertools import groupby
from math import atan2, degrees
from pathlib import Path

import numpy as np
from c_floor_group_features import supported
from study_c_grouped_floor import score
from study_c_side_pushups import write_json
from study_c_upper_arm import CONFIG, clips, floor, landmarks_valid

from movesight.coaching._core.geometry import pixel_point, projected_hip_drop
from movesight.coaching._core.rules.side_view import _observe


def frame_features(p, m, i, s, rules):
    if _observe(i, p, m, "pushup_trunk_control", rules).hip_drop is None:
        return None, None
    near = None
    sides = []
    for j in (s, 1 - s):
        points = [p.landmarks[k + j] for k in (11, 23, 27)]
        if not landmarks_valid(points, rules):
            sides.append(None)
            continue
        sh, hip, an = np.asarray(
            [pixel_point(a, p.meta.width, p.meta.height) for a in points]
        )
        dip = projected_hip_drop(sh, hip, an, rules.min_reference_length_px)
        if dip is None:
            sides.append(None)
            continue
        sides.append(dip)
        if j == s:
            d = an - sh
            u, v = hip - sh, an - hip
            sign = 1 if d[0] > 0 else -1
            turn = degrees(atan2(sign * (u[1] * v[0] - u[0] * v[1]), np.dot(u, v)))
            near = [
                dip,
                turn,
                float(np.dot(u, d) / np.dot(d, d)),
                degrees(atan2(d[1], abs(d[0]))),
            ]
    both = None if None in sides else [sides[1], sides[0] - sides[1]]
    return near, both


def vectors(pairs, rules):
    if (
        not pairs
        or len({(p.view, p.meta.width, p.meta.height) for p, _ in pairs}) != 1
        or pairs[0][0].view not in floor.SIDES
    ):
        return None, None
    s = floor.SIDES.index(pairs[0][0].view)
    phases = [
        (key, list(group))
        for key, group in groupby(range(len(pairs)), key=lambda i: pairs[i][1].phase)
    ]
    if [key for key, _ in phases] != ["lowering", "turning", "rising"]:
        return None, None
    observed = [frame_features(p, m, i, s, rules) for i, (p, m) in enumerate(pairs)]
    features = []
    for channel in (0, 1):
        batches = [
            supported(
                [observed[i][channel] for i in ids],
                [pairs[i][0].meta.t_ms for i in ids],
                rules,
            )
            for _, ids in phases
        ]
        if any(a is None for a in batches):
            features.append(None)
        else:
            pooled = np.concatenate(batches)
            x = np.concatenate(
                [
                    *(np.median(b, axis=0) for b in batches),
                    np.quantile(pooled, 0.1, axis=0),
                    np.quantile(pooled, 0.9, axis=0),
                ]
            )
            features.append(x.round(8).tolist())
    near, both = features
    return near, near + both if near is not None and both is not None else None


def collect():
    cfg = floor.load_config(CONFIG)
    rows = []
    for panel, key, group, clip, frames, reps, offset in clips():
        cohort = "mmfit" if panel == "mmfit" else "mendeley"
        ctx = floor.SetContext(
            key,
            "set",
            1,
            "pushup",
            "manual",
            "pushup_side_v1",
            floor.CHECKS,
            cfg.digest(),
            "offline",
        )
        for n, r in enumerate(reps, 1):
            _, pairs, rep = floor.rep_inputs(
                frames, clip, r["first"] - offset, r["last"] - offset, ctx, cfg, n
            )
            _, base = floor.evaluate_checks(pairs, rep, ctx, cfg.rules)
            near, both = vectors(pairs, cfg.rules)
            rows.append(
                {
                    "cohort": cohort,
                    "group": f"{cohort}/{group}",
                    "clip": key,
                    "first": r["first"],
                    "subtype": r["trunk"],
                    "truth": {
                        "straight": "pass",
                        "sag": "fail",
                        "pike": "fail",
                        "unknown": "unknown",
                    }[r["trunk"]],
                    "baseline": base.verdict,
                    "near": near,
                    "both": both,
                }
            )
    return rows


def fitted(rows, kind, channel):
    from sklearn.ensemble import ExtraTreesClassifier
    from sklearn.linear_model import LogisticRegression

    usable = [r for r in rows if r["truth"] != "unknown" and r[channel] is not None]
    counts = Counter((r["truth"], r["group"]) for r in usable)
    sides = Counter(k[0] for k in counts)
    if len(sides) < 2:
        return None
    w = np.array(
        [1 / (sides[r["truth"]] * counts[r["truth"], r["group"]]) for r in usable]
    )
    w *= len(w) / sum(w)
    x = np.asarray([r[channel] for r in usable])
    center = np.median(x, axis=0)
    scale = np.quantile(x, 0.75, axis=0) - np.quantile(x, 0.25, axis=0)
    scale = np.where(scale > 1.0e-7, scale, 1.0)
    model = (
        LogisticRegression(C=1.0, max_iter=500, tol=1.0e-7)
        if kind == "logistic"
        else ExtraTreesClassifier(
            n_estimators=150, max_depth=3, min_samples_leaf=4, random_state=19, n_jobs=1
        )
    )
    model.fit((x - center) / scale, [r["truth"] for r in usable], sample_weight=w)
    return model, center, scale


def run(out):
    if out.exists():
        raise FileExistsError(out)
    rows = collect()
    subjects = sorted({r["group"] for r in rows if r["cohort"] == "mendeley"})
    kinds = ("logistic", "trees")
    cuts = (0.5, 0.65, 0.8, 0.9, 0.95, 1.0)

    @cache
    def predictions(excluded, kind):
        train = [
            r for r in rows if r["group"] in subjects and r["group"] not in excluded
        ]
        held = [
            (i, r)
            for i, r in enumerate(rows)
            if r["group"] in excluded or (not excluded and r["cohort"] != "mendeley")
        ]
        scores = {}
        for channel in ("both", "near"):
            fit = fitted(train, kind, channel)
            if fit is None:
                continue
            eligible = [
                (i, r[channel])
                for i, r in held
                if r[channel] is not None and i not in scores
            ]
            if not eligible:
                continue
            m, center, scale = fit
            probs = m.predict_proba(
                (np.asarray([x for _, x in eligible]) - center) / scale
            )
            for (i, _), p in zip(eligible, probs, strict=True):
                j = int(np.argmax(p))
                scores[i] = (str(m.classes_[j]), float(p[j]))
        return scores

    def decision(r, candidate, cut):
        return (
            r["baseline"]
            if r["baseline"] != "unknown"
            else candidate[0]
            if cut < 1.0 and candidate[1] >= cut
            else "unknown"
        )

    folds = {}
    for outer in [*subjects, None]:
        inner = [
            (i, r)
            for i, r in enumerate(rows)
            if r["group"] in subjects and r["group"] != outer
        ]
        ref = [r["truth"] for _, r in inner]
        trials = []
        for kind in kinds:
            raw = [
                predictions(
                    tuple(sorted({g for g in (outer, r["group"]) if g is not None})),
                    kind,
                ).get(i, ("unknown", 0.0))
                for i, r in inner
            ]
            for cut in cuts:
                pred = [
                    decision(r, v, cut) for (_, r), v in zip(inner, raw, strict=True)
                ]
                s = score(ref, pred, ("pass", "fail"))
                trials.append(
                    (
                        (
                            s["macro_f1"],
                            -s["classes"]["fail"]["fp"],
                            s["coverage"],
                            cut,
                            kind == "logistic",
                        ),
                        kind,
                        cut,
                    )
                )
        _, kind, cut = max(trials)
        folds[outer or "external"] = [kind, cut]
        raw = predictions((outer,) if outer else (), kind)
        for i, r in enumerate(rows):
            if (outer and r["group"] == outer) or (
                not outer and r["cohort"] != "mendeley"
            ):
                v = raw.get(i, ("unknown", 0.0))
                r.update(
                    prediction=decision(r, v, cut), candidate=v[0], probability=v[1]
                )

    def report(batch):
        return score(
            [r["truth"] for r in batch],
            [r["prediction"] for r in batch],
            ("pass", "fail"),
        )

    report_by = {
        c: report([r for r in rows if r["cohort"] == c]) for c in ("mendeley", "mmfit")
    }
    write_json(
        out,
        {
            "folds": folds,
            "cohorts": report_by,
            "groups": {
                g: report([r for r in rows if r["group"] == g])
                for g in sorted({r["group"] for r in rows})
            },
            "rows": rows,
        },
    )
    print(report_by["mendeley"]["confusion"], report_by["mendeley"]["macro_f1"])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    run(p.parse_args().out)
