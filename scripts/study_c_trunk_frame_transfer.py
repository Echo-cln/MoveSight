"""Train from the original floor cohort and transfer spatial features to expert-rated FMS photos."""

import argparse
from collections import Counter, defaultdict
from math import hypot, isfinite, log
from pathlib import Path
from statistics import median

import numpy as np
from fetch_c_fms_timed_pilot import EVIDENCE
from study_c_grouped_floor import score
from study_c_side_pushups import ROOT, read, sha256, write_json
from study_c_upper_arm import CONFIG, clips, floor

PLAN = ROOT / "configs/c_fms_trunk_frame_transfer.json"
PHASES = ("lowering", "turning", "rising")


def vector(points, size):
    if any(p is None for p in points):
        return None
    for x, y, vis, pres in points:
        if not (
            0 <= x <= 1
            and 0 <= y <= 1
            and 0.6 <= vis <= 1
            and (pres is None or 0.5 <= pres <= 1)
        ):
            return None
    head, hip, feet = np.asarray([[p[0] * size[0], p[1] * size[1]] for p in points])
    axis = head - feet
    trunk = head - hip
    leg = hip - feet
    span, upper, lower = (hypot(*v) for v in (axis, trunk, leg))
    if min(span, upper, lower) < 5 or axis[0] == 0:
        return None
    direction = np.sign(axis[0])
    values = [
        direction * (axis[0] * leg[1] - axis[1] * leg[0]) / (span * span),
        leg @ axis / (span * span),
        axis[1] / span,
        trunk[1] / upper,
        leg[1] / lower,
        (-leg) @ trunk / (upper * lower),
        log(upper / lower),
    ]
    return list(map(float, values)) if all(map(isfinite, values)) else None


def actual_floors():
    cfg = floor.load_config(CONFIG)
    canonical = read(EVIDENCE / "floor_supplement.json")
    frozen = {
        (r["clip"], r["first"], r["last"]): r
        for r in canonical["rows"]
        if r["cohort"] == "mendeley"
    }
    rows = []
    for panel, key, _, clip, frames, reps, base in clips():
        if panel == "mmfit":
            continue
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
        for i, ref in enumerate(reps, 1):
            r = frozen.pop((key, ref["first"], ref["last"]))
            data, pairs, _ = floor.rep_inputs(
                frames, clip, ref["first"] - base, ref["last"] - base, ctx, cfg, i
            )
            side = floor.SIDES.index(data["side"])
            features = []
            for phase in PHASES:
                part = [p for p, m in pairs if m.phase == phase]
                if not part:
                    features.append(None)
                    continue
                center = median(p.meta.t_ms for p in part)
                p = min(part, key=lambda x: abs(x.meta.t_ms - center))
                joints = [p.landmarks[j + side] for j in (11, 23, 27)]
                points = [
                    (j.x, j.y, j.visibility, j.presence) if j is not None else None
                    for j in joints
                ]
                features.append(vector(points, (p.meta.width, p.meta.height)))
            rows.append(
                {
                    "person": r["group"],
                    "clip": key,
                    "frames": [r["first"], r["last"]],
                    "label": r["trunk"],
                    "reference": "unknown"
                    if r["trunk"] == "unknown"
                    else "pass"
                    if r["trunk"] == "straight"
                    else "fail",
                    "original": r["trunk_final"],
                    "features": features,
                }
            )
    if frozen or len(rows) != 132:
        raise ValueError("Incomplete training source")
    return rows


def fit_parameters(rows, *, binary=False):
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler

    classes = defaultdict(set)
    chunks = []
    for r in rows:
        f = [v for v in r["features"] if v is not None]
        if f and r["label"] in ("straight", "sag", "pike"):
            label = "misaligned" if binary and r["label"] != "straight" else r["label"]
            chunks.append((r["person"], label, f))
            classes[label].add(r["person"])
    group_counts = Counter((g, c) for g, c, _ in chunks)
    x = []
    y = []
    weights = []
    for person, label, frames in chunks:
        x.extend(frames)
        y.extend([label] * len(frames))
        weight = 1 / (len(classes[label]) * group_counts[person, label] * len(frames))
        weights.extend([weight] * len(frames))
    weights = np.array(weights)
    weights *= len(weights) / weights.sum()
    scale = StandardScaler().fit(x, sample_weight=weights)
    model = LogisticRegression(C=1.0, max_iter=600).fit(
        scale.transform(x), y, sample_weight=weights
    )
    return scale, model, sorted({g for g, _, _ in chunks})


def fit(rows, *, binary=False):
    scale, model, people = fit_parameters(rows, binary=binary)
    straight = list(model.classes_).index("straight")

    def prob(feature):
        if feature is None:
            return None
        return float(1 - model.predict_proba(scale.transform([feature]))[0, straight])

    return prob, people


def decision(prob, cutoff=0.6):
    if prob is None:
        return "unknown"
    if prob >= cutoff:
        return "fail"
    if prob <= 1 - cutoff:
        return "pass"
    return "unknown"


def metrics(rows, fields):
    return {
        k: score([r["reference"] for r in rows], [r[k] for r in rows], ("pass", "fail"))
        for k in fields
    }


def run(out):
    if out.exists():
        raise FileExistsError(out)
    all_rows = actual_floors()
    folds = {}
    floor_rows = []
    for person in sorted({r["person"] for r in all_rows}):
        prob, folds[person] = fit([r for r in all_rows if r["person"] != person])
        if person in folds[person]:
            raise ValueError("Held person in training")
        for r in (r for r in all_rows if r["person"] == person):
            probs = [prob(v) for v in r["features"]]
            candidate = decision(median(probs)) if None not in probs else "unknown"
            floor_rows.append(
                {k: v for k, v in r.items() if k != "features"}
                | {
                    "probabilities": probs,
                    "frame_model": candidate,
                    "supplement": candidate
                    if r["original"] == "unknown"
                    else r["original"],
                }
            )
    photos = EVIDENCE / "fms_trunk_frames.json"
    source = EVIDENCE / "fms_trunk_frame_pose.json"
    poses = {r["image"]: r for r in read(source)["rows"]}
    prob, people = fit(all_rows)
    tests = []
    for r in read(photos)["rows"]:
        p = poses.pop(r["image"])
        s = r["primary_side"]
        if p["image_sha256"] != r["image_sha256"]:
            raise ValueError("Expert pose mismatch")
        xyz = p["joints_xy_visibility_presence"]
        v = vector([xyz.get(str(j + s)) for j in (11, 23, 27)], p["width_height"])
        chance = prob(v)
        mark = r["visual"]
        allowed = (
            mark["view"] == "side"
            and mark["support"] == "palms_toes"
            and mark["clear_points"]
        )
        tests.append(
            {
                "person": r["person"],
                "image": r["image"],
                "reference": r["reference"],
                "geometry": r["view_and_support"],
                "features": v,
                "p_error": chance,
                "frame_model": decision(chance) if allowed else "unknown",
            }
        )
    if poses or len(tests) != 8:
        raise ValueError("All expert photos must be retained")
    f = metrics(floor_rows, ("original", "frame_model", "supplement"))
    t = metrics(tests, ("geometry", "frame_model"))
    write_json(
        out,
        {
            "plan_sha256": sha256(PLAN),
            "photos_sha256": sha256(photos),
            "pose_sha256": sha256(source),
            "floor": {"metrics": f, "folds": folds, "rows": floor_rows},
            "fms": {"training_people": people, "metrics": t, "rows": tests},
        },
    )
    for name, stats in (("floor", f), ("fms", t)):
        print(
            name,
            [(k, round(v["macro_f1"], 4), v["confusion"]) for k, v in stats.items()],
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    run(p.parse_args().out)
