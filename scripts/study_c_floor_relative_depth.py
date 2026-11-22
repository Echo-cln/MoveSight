"""Compare image-plane and monocular depth posture on whole held people and external movies."""

import argparse
from collections import Counter
from pathlib import Path

import numpy as np

from capture_c_floor_contours import all_segments
from capture_c_floor_relative_depth import (
    PLAN,
    external_identity,
    external_inputs,
    load_depths,
)
from report_c_effectiveness import summarize
from study_c_external_floor_panels import EVIDENCE, LABEL, floor
from study_c_floor_causal_posture import FROZEN, joints
from study_c_upper_arm import CONFIG

SUBTYPES = {"straight", "sag", "pike"}


def geometry(xyz):
    """Horizontal projection fraction, signed hip displacement and segment inclinations."""
    s, h, a = xyz
    horizontal = [0] if xyz.shape[1] == 2 else [0, 2]
    axis = (a - s)[horizontal]
    length = np.linalg.norm(axis)
    if length < 40:
        return None
    fraction = (h - s)[horizontal] @ axis / length**2
    first, second = h - s, a - h
    return [
        (h[1] - s[1] - fraction * (a[1] - s[1])) / length,
        fraction,
        np.arctan2(first[1], np.linalg.norm(first[horizontal])),
        np.arctan2(second[1], np.linalg.norm(second[horizontal])),
    ]


def aggregate(values, times):
    feature = np.array([v if v is not None else [np.nan] * 4 for v in values])
    good = np.isfinite(feature).all(axis=1)
    phase = (times - times[0]) / max(1, times[-1] - times[0])
    mid = (phase >= 0.25) & (phase <= 0.75)
    if (
        good.mean() < 0.6
        or not (good & mid).any()
        or not (good & (phase < 0.25)).any()
        or not (good & (phase > 0.75)).any()
    ):
        return None
    levels = np.quantile(feature[good], [0.2, 0.5, 0.8], axis=0)
    movement = np.median(feature[good & mid], axis=0) - np.median(
        feature[good & ~mid], axis=0
    )
    return np.r_[levels.ravel(), movement]


def predictors(segments, depths, refs):
    rules = floor.load_config(CONFIG).rules
    rows = []
    for panel, key, clip, frames, person in segments:
        ix = (key, frames[0][0], frames[-1][0])
        ref = refs.pop(ix)
        if ref["person"] != person:
            raise ValueError("Visual review and tested person differ")
        side, _, observed = floor.side_and_turn(frames, clip, rules)
        screen, spatial = [], []
        for f, pts in zip(frames, observed, strict=True):
            stamp, zz = depths[key, f[0]]
            if stamp != f[1]:
                raise ValueError("Original and depth observations use different frames")
            xy = joints(f, pts, side)
            screen.append(geometry(xy) if xy is not None else None)
            ids = [j + side for j in (11, 23, 27)]
            spatial.append(
                geometry(np.column_stack((xy, [zz[j] for j in ids])))
                if xy is not None and all(j in zz for j in ids)
                else None
            )
        times = np.array([f[1] for f in frames])
        xy, xyz = aggregate(screen, times), aggregate(spatial, times)
        rows.append(
            {
                **ref,
                "panel": panel,
                "clip": key,
                "frames": list(ix[1:]),
                "xy": xy,
                "xyz": np.r_[xy, xyz] if xy is not None and xyz is not None else None,
            }
        )
    if refs:
        raise ValueError("Reviewed cycles missing from the evaluation")
    return rows


def fit(rows, field, *, fourier=False):
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler

    donors = [r for r in rows if r["label"] in SUBTYPES and r[field] is not None]
    counts = Counter((r["label"], r["person"]) for r in donors)
    groups = Counter(c for c, _ in counts)
    if set(groups) != SUBTYPES:
        raise ValueError("Insufficient subtype support in the training fold")
    weights = np.array(
        [1 / (groups[r["label"]] * counts[r["label"], r["person"]]) for r in donors]
    )
    weights *= len(donors) / weights.sum()
    x = np.array([r[field] for r in donors])
    scaler = StandardScaler().fit(x, sample_weight=weights)
    if fourier:
        from sklearn.kernel_approximation import RBFSampler
        from sklearn.pipeline import make_pipeline

        mapping = RBFSampler(gamma=1 / x.shape[1], n_components=256, random_state=31)
        mapping.fit(scaler.transform(x))
        scaler = make_pipeline(scaler, mapping)
    clf = LogisticRegression(C=1, max_iter=1500)
    clf.fit(scaler.transform(x), [r["label"] for r in donors], sample_weight=weights)
    return scaler, clf, sorted({r["person"] for r in donors})


def predict(row, field, fitted):
    scaler, clf, _ = fitted
    states = dict.fromkeys(("sag", "pike", "straight"))
    if row[field] is not None:
        values = clf.predict_proba(scaler.transform(row[field][None, :]))[0]
        states = dict(zip(clf.classes_, map(float, values), strict=True))
    standalone = (
        "unknown" if states["sag"] is None else LABEL[max(states, key=states.get)]
    )
    choices = {"standalone": standalone}
    for cutoff in (0.6, 0.8):
        alert = (
            states["sag"] is not None and max(states["sag"], states["pike"]) >= cutoff
        )
        choices[f"add/{cutoff:.2f}"] = "fail" if alert else row["held_18"]
    return {"probabilities": states, "decisions": choices}


def scores(rows):
    def table(prediction):
        return summarize(
            [
                (LABEL[r["label"]], prediction(r), r["duration_seconds"], r["person"])
                for r in rows
            ]
        )

    result = {"held_18": table(lambda r: r["held_18"])}
    for feat in ("xy", "xyz"):
        for strategy in ("standalone", "add/0.60", "add/0.80"):
            result[feat + "/" + strategy] = table(
                lambda r: r[feat]["decisions"][strategy]
            )
    return result


def run(home, out):
    fields = ("person", "label", "held_18", "duration_seconds")
    refs = {
        (r["clip"], *r["frames"]): {k: r[k] for k in fields}
        for r in floor.read(FROZEN)["floor"]["rows"]
    }
    baseline = predictors(
        all_segments(), load_depths(home / "floor_relative_depths.jsonl.gz"), refs
    )
    datasets = {"mendeley": baseline}
    for source in ("ucf", "hmdb"):
        review, poses = (
            home / (source + k)
            for k in ("_blind_review.json", "_external_poses.jsonl.gz")
        )
        scored = floor.read(home / (source + "_external_scores.json"))["rows"]
        refs = {
            (r["group"], *r["frames"]): dict(
                person=r["group"],
                label=r["trunk"]["subtype"],
                held_18=r["trunk"]["decision"],
                duration_seconds=r["duration_seconds"],
                previous_ucf_scene=r.get("previous_ucf_scene"),
            )
            for r in scored
        }
        zz = load_depths(
            home / (source + "_relative_depths.jsonl.gz"),
            external_identity(review, poses),
        )
        datasets[source] = predictors(external_inputs(review, poses), zz, refs)
    methods = ("xy", "xyz")
    fitted, folds, evidence, tables = {}, {}, {}, {}
    for name, rows in datasets.items():
        output = []
        for r in rows:
            held = r["person"] if name == "mendeley" else None
            if held not in fitted:
                training = [d for d in baseline if d["person"] != held]
                fitted[held] = {k: fit(training, k) for k in methods}
                folds[held or "all_training_people"] = {
                    k: v[2] for k, v in fitted[held].items()
                }
            result = {k: v for k, v in r.items() if k not in methods}
            result.update({k: predict(r, k, fitted[held][k]) for k in methods})
            output.append(result)
        evidence[name] = output
        kept = [r for r in output if not r.get("previous_ucf_scene")]
        tables[name] = scores(kept)
        print(
            name,
            len(kept),
            [
                (
                    k,
                    tables[name][k]["macro_f1"],
                    tables[name][k]["false_positive"],
                    tables[name][k]["rejected_known"],
                )
                for k in ("held_18", "xy/add/0.80", "xyz/add/0.80")
            ],
        )
    floor.write_json(
        out,
        dict(plan_sha256=floor.sha256(PLAN), folds=folds, tables=tables, rows=evidence),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--evidence", type=Path, default=EVIDENCE)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    if args.out.exists():
        raise FileExistsError(args.out)
    run(args.evidence, args.out)
