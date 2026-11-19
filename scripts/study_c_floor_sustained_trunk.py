"""Evaluate fixed trunk candidates on person-held repetitions and blinded unused intervals."""

import argparse
from collections import Counter
from pathlib import Path
from statistics import median

import numpy as np
from c_floor_group_features import features
from c_floor_sustained_trunk import classify, fit_head, grade, observed_windows
from prepare_c_floor_unused_windows import EVIDENCE, PLAN, inventory, manifest
from replay_c_grouped_range import public_final
from study_c_floor_supplement import supplement
from study_c_fms_trunk_keyframes import angle
from study_c_grouped_floor import fit as fit_grouped
from study_c_grouped_floor import predict, score, truth_binary
from study_c_trunk_frame_transfer import PHASES, decision, vector
from study_c_trunk_frame_transfer import fit as fit_frame
from study_c_upper_arm import CONFIG, clips, floor

INDEX = EVIDENCE / "floor_unused_index.json"
REVIEW = EVIDENCE / "floor_unused_review.json"
BASE = EVIDENCE / "floor_supplement.json"
NESTED = EVIDENCE / "fms_trunk_nested.json"
PHOTOS = EVIDENCE / "fms_trunk_frames.json"
POSES = EVIDENCE / "fms_trunk_frame_pose.json"
OLD_FEATURES = EVIDENCE / "floor_predictions.json"
FIELDS = (
    "original",
    "midpoint",
    "anchored",
    "unanchored",
    "anchored_only",
    "unanchored_only",
)


def rep_features(clip_id, person, clip, frames, ref, cfg):
    first, last = ref["first"], ref["last"]
    ctx = floor.SetContext(
        clip_id,
        "set",
        1,
        "pushup",
        "manual",
        "pushup_side_v1",
        floor.CHECKS,
        cfg.digest(),
        "offline",
    )
    detail, pairs, close = floor.rep_inputs(frames, clip, first, last, ctx, cfg, 1)
    side = floor.SIDES.index(detail["side"])
    times = np.array([p.meta.t_ms for p, _ in pairs])
    spatial = []
    for p, _ in pairs:
        joints = [p.landmarks[j + side] for j in (11, 23, 27)]
        points = [
            (j.x, j.y, j.visibility, j.presence) if j is not None else None
            for j in joints
        ]
        spatial.append(vector(points, (p.meta.width, p.meta.height)))
    midpoints = []
    for phase in PHASES:
        ids = [i for i, (_, m) in enumerate(pairs) if m.phase == phase]
        if ids:
            mid = median(times[ids])
            midpoints.append(spatial[min(ids, key=lambda i: abs(times[i] - mid))])
        else:
            midpoints.append(None)
    arm, trunk = floor.evaluate_checks(pairs, close, ctx, cfg.rules)
    return {
        "person": person,
        "clip": clip_id,
        "frames": [first, last],
        "label": ref["trunk"],
        "range": ref["range"],
        "times": times,
        "support_ms": [frames[i][1] for i in ref["trunk_frames"]],
        "features": midpoints,
        "windows": observed_windows(times, spatial),
        "grouped": {
            "features": features(pairs, cfg.rules),
            "baseline_trunk": trunk.verdict,
            "baseline_range": "shallow" if arm.verdict == "fail" else arm.verdict,
        },
    }


def public_verdict(clip_id, clip, frames, ref, cfg, task):
    ctx = floor.SetContext(
        clip_id,
        "set",
        1,
        "pushup",
        "manual",
        "pushup_side_v1",
        floor.CHECKS,
        cfg.digest(),
        "offline",
    )
    _, pairs, close = floor.rep_inputs(
        frames, clip, ref["first"], ref["last"], ctx, cfg, 1
    )
    check_id = "pushup_trunk_control" if task == "trunk" else "pushup_range"
    return public_final(ctx, pairs, close, cfg, check_id).verdict


def load_rows():
    cfg = floor.load_config(CONFIG)
    old = []
    for panel, clip_id, person, clip, frames, reps, offset in clips():
        if panel != "mmfit":
            if offset:
                raise ValueError("Cannot use a shifted native index")
            old.extend(
                rep_features(clip_id, f"mendeley/{person}", clip, frames, r, cfg)
                for r in reps
            )
    idx, review = floor.read(INDEX), floor.read(REVIEW)
    if idx != {"plan_sha256": floor.sha256(PLAN), "rows": manifest()} or review[
        "index_sha256"
    ] != floor.sha256(INDEX):
        raise ValueError("Changed blind panel")
    lookup = {r["alias"]: r for r in idx["rows"]}
    sources, used = inventory()
    new = []
    public_cfgs = {
        t: floor.load_config(
            floor.ROOT / f"configs/experimental_grouped_floor_{t}.json"
        )
        for t in ("trunk", "range")
    }
    for ref in review["rows"]:
        source = lookup.pop(ref["alias"])
        clip_id = source["clip"]
        if ref["first"] is None:
            if (
                ref["bottom"] is not None
                or ref["last"] is not None
                or ref["trunk_frames"]
            ):
                raise ValueError("Conflicting exclusion")
            continue
        a, b, c = (ref[k] for k in ("first", "bottom", "last"))
        if not a < b < c or not {a, b, c, *ref["trunk_frames"]} <= set(source["shown"]):
            raise ValueError("Invalid reviewed repetition")
        if any(a <= y and x <= c for x, y in used[clip_id]):
            raise ValueError("New window overlaps a previously graded repetition")
        clip, person, frames = sources[clip_id]
        row = rep_features(clip_id, f"mendeley/{person}", clip, frames, ref, cfg)
        row["alias"] = ref["alias"]
        row["released_full_fit"] = {
            task: public_verdict(clip_id, clip, frames, ref, config, task)
            for task, config in public_cfgs.items()
        }
        new.append(row)
    if lookup or len(old) != 132 or len(new) != 28:
        raise ValueError("Incomplete evaluation")
    return old, new


def matched_baseline(row, models, settings):
    result = {}
    for task, model in models.items():
        label, prob = predict(row["grouped"], task, model)
        cutoff = settings[task][row["person"]][1]
        chosen = label if cutoff < 1 and prob >= cutoff else "unknown"
        result[task] = supplement(row["grouped"], task, chosen)
    return result


def evaluate(row, heads, midpoint, cutoff, baseline):
    original = baseline["trunk"]
    result = {k: row[k] for k in ("person", "clip", "frames", "label", "range")}
    if "alias" in row:
        result.update(alias=row["alias"], released_full_fit=row["released_full_fit"])
    result.update(
        original=original, range_held=baseline["range"], support_ms=row["support_ms"]
    )
    probs = [midpoint(v) for v in row["features"]]
    mid = decision(median(probs), cutoff) if None not in probs else "unknown"
    result["midpoint_only"] = mid
    result["midpoint"] = mid if original == "unknown" else original
    result["valid_centres"] = 0 if row["windows"] is None else len(row["windows"][0])
    for name, model in heads.items():
        out = classify(row, model)
        result[name + "_details"] = out
        result[name + "_only"] = out["verdict"]
        result[name] = out["verdict"] if original == "unknown" else original
        if row["label"] in ("pike", "sag") and out["verdict"] == "fail":
            a, b = out["peak_ms"]
            out["distance_to_visual_support_ms"] = min(
                max(a - t, t - b, 0) for t in row["support_ms"]
            )
    return result


def panels(rows):
    def metrics(subset):
        truth = truth_binary([r["label"] for r in subset], "straight")
        return {
            name: score(truth, [r[name] for r in subset], ("pass", "fail"))
            for name in (*FIELDS, "midpoint_only")
        }

    changes = {}
    for person in sorted({r["person"] for r in rows}):
        items = [r for r in rows if r["person"] == person and r["label"] != "unknown"]
        differences = {}
        for name in ("midpoint", "anchored", "unanchored"):
            counts = Counter()
            for r in items:
                if r[name] != r["original"]:
                    counts[f"{r['label']}/{r['original']}/{r[name]}"] += 1
            differences[name] = dict(counts)
        changes[person] = differences
    return {
        "metrics": metrics(rows),
        "without_021": metrics([r for r in rows if r["person"] != "mendeley/21"]),
        "subtypes": {
            name: {
                lab: dict(Counter(r[name] for r in rows if r["label"] == lab))
                for lab in ("sag", "pike", "straight", "unknown")
            }
            for name in FIELDS
        },
        "changes_by_person": changes,
        "range": score(
            truth_binary([r["range"] for r in rows], "pass"),
            [r["range_held"] for r in rows],
            ("pass", "fail"),
        ),
        "rows": rows,
    }


def fit_heads(rows, anchored):
    return {subtype: fit_head(rows, subtype, anchored) for subtype in ("sag", "pike")}


def photos(old):
    heads = fit_heads(old, True)
    lookup = {r["image"]: r for r in floor.read(POSES)["rows"]}
    rows = []
    for r in floor.read(PHOTOS)["rows"]:
        src = lookup.pop(r["image"])
        if src["image_sha256"] != r["image_sha256"]:
            raise ValueError("Changed expert frame")
        points, size, side = (
            src["joints_xy_visibility_presence"],
            src["width_height"],
            r["primary_side"],
        )
        knee_points = dict(points)
        knee_points[str(27 + side)] = points.get(str(25 + side))
        degrees, _ = angle(knee_points, side, size)
        knee = (
            "unknown"
            if degrees is None
            else "pass"
            if degrees >= 165
            else "fail"
            if degrees <= 150
            else "unknown"
        )
        x = vector([points.get(str(j + side)) for j in (11, 23, 27)], size)
        probabilities = (
            {k: h.probability(np.asarray([x])) for k, h in heads.items()}
            if x is not None
            else {}
        )
        mark = r["visual"]
        allowed = (
            mark["view"] == "side"
            and mark["support"] == "palms_toes"
            and mark["clear_points"]
        )
        rows.append(
            {
                "person": r["person"],
                "reference": r["reference"],
                "ankle": r["view_and_support"],
                "knee_angle_deg": degrees,
                "knee": knee if allowed else "unknown",
                "frame": grade(probabilities)
                if allowed and probabilities
                else "unknown",
                "probabilities": probabilities,
            }
        )
    if lookup:
        raise ValueError("Missing expert photos")
    return {
        "rows": rows,
        "metrics": {
            k: score(
                [r["reference"] for r in rows], [r[k] for r in rows], ("pass", "fail")
            )
            for k in ("ankle", "knee", "frame")
        },
    }


def run(out):
    if out.exists():
        raise FileExistsError(out)
    old, new = load_rows()
    frozen = floor.read(BASE)
    nested = floor.read(NESTED)["methods"]["three_classes"]["floor"]
    frozen_old = {
        (r["clip"], r["first"]): r for r in frozen["rows"] if r["cohort"] == "mendeley"
    }
    frozen_mid = {(r["clip"], r["frames"][0]): r for r in nested["rows"]}
    grouped = [r for r in floor.read(OLD_FEATURES) if r["cohort"] == "mendeley"]
    output = {"original": [], "unused": []}
    folds = {}
    for person in sorted({r["person"] for r in old}):
        train = [r for r in old if r["person"] != person]
        group_train = [r for r in grouped if r["group"] != person]
        midpoint, used = fit_frame(train)
        cutoff = nested["folds"][person]["cutoff"]
        if set(used) != set(nested["folds"][person]["trained_people"]):
            raise ValueError("Midpoint training people changed")
        heads = {
            k: fit_heads(train, k == "anchored") for k in ("anchored", "unanchored")
        }
        folds[person] = {
            k: {
                s: {"people": h.people, "repetitions": h.repetitions}
                for s, h in hs.items()
            }
            for k, hs in heads.items()
        }
        if any(person in h.people for hs in heads.values() for h in hs.values()):
            raise ValueError("Held person entered bag fit")
        models = {
            t: fit_grouped(group_train, t, frozen["folds"][t][person][0])
            for t in ("range", "trunk")
        }
        for key, all_rows in (("original", old), ("unused", new)):
            for r in (r for r in all_rows if r["person"] == person):
                baseline = matched_baseline(r, models, frozen["folds"])
                result = evaluate(r, heads, midpoint, cutoff, baseline)
                if key == "original":
                    idx = r["clip"], r["frames"][0]
                    expected = frozen_old.pop(idx)
                    if any(baseline[t] != expected[t + "_final"] for t in models):
                        raise ValueError("Failed to reproduce historical baseline")
                    if result["midpoint"] != frozen_mid.pop(idx)["supplement"]:
                        raise ValueError("Failed to reproduce historical midpoint")
                output[key].append(result)
    if frozen_mid or frozen_old:
        raise ValueError("Incomplete historical replay")
    stats = {k: panels(rows) for k, rows in output.items()}
    result = {
        "sha256": {
            p.name: floor.sha256(p)
            for p in (PLAN, INDEX, REVIEW, BASE, NESTED, OLD_FEATURES, PHOTOS, POSES)
        },
        "folds": folds,
        "panels": stats,
        "fms_single_frames": photos(old),
    }
    floor.write_json(out, result)
    for k, v in stats.items():
        print(k, {m: round(s["macro_f1"], 3) for m, s in v["metrics"].items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    run(parser.parse_args().out)
