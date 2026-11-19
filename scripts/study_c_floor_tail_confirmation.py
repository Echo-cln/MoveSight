"""Replay the preregistered held-person floor range test on untouched native video tails."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from prepare_c_floor_tail_windows import INDEX, PLAN, REVIEW, floor


def locked_panel():
    index, review = floor.read(INDEX), floor.read(REVIEW)
    if (
        index["plan_sha256"] != floor.sha256(PLAN)
        or review["index_sha256"] != floor.sha256(INDEX)
        or review["plan_sha256"] != index["plan_sha256"]
    ):
        raise ValueError("Unmatched blind review, source index or selection plan")
    clips, sources, subjects = {}, {}, {}
    for s, rep in zip(index["rows"], review["rows"], strict=True):
        if s["alias"] != rep["alias"]:
            raise ValueError("Blind review did not cover the registered windows")
        a, b, c = (rep[k] for k in ("first", "bottom", "last"))
        if a is None:
            if (
                b is not None
                or c is not None
                or rep["range_frames"]
                or rep["trunk_frames"]
            ):
                raise ValueError("An excluded window contains a scored repetition")
            continue
        evidence = set([a, b, c] + rep["range_frames"] + rep["trunk_frames"])
        if not s["prior_last"] < a < b < c or not evidence.issubset(s["shown"]):
            raise ValueError("Review used an unshown frame or an earlier pose interval")
        key = s["clip"]
        clip = clips.setdefault(
            key,
            {
                "source_sha256": s["sha256"],
                "roi": s["roi"],
                "head_side": s["head_side"],
                "variant": "palms_toes_floor",
                "reps": [],
            },
        )
        clip["reps"].append(rep)
        sources[key] = {"representative": key, "sha256": s["sha256"]}
        subjects[key] = s["group"]
    for clip in clips.values():
        clip["reps"].sort(key=lambda r: r["first"])
    return clips, sources, subjects


def capture(args, panel=locked_panel):
    clips, sources, _ = panel()
    with TemporaryDirectory() as folder:
        labels, source_list = (
            Path(folder) / "labels.json",
            Path(folder) / "sources.json",
        )
        floor.write_json(labels, {"clips": clips})
        floor.write_json(source_list, sources)
        floor.capture(args, labels_path=labels, sources_path=source_list)


def verify_prefixes(poses):
    from prepare_c_floor_unused_windows import inventory

    old, _ = inventory()
    compared = {}
    for key, track in poses.items():
        prior = old[key][2]
        if prior != track[: len(prior)]:
            raise ValueError("Previously frozen frames or landmarks changed: " + key)
        compared[key] = len(prior)
    return compared


def score_poses(clips, persons, poses, panel, extra_range=None):
    from statistics import median

    from replay_c_midpoint_trunk import PROFILE, make_context, runtime
    from report_c_effectiveness import summarize
    from study_c_floor_support_line_range import CONFIG, evaluate
    from study_c_floor_sustained_trunk import (
        BASE,
        OLD_FEATURES,
        fit_grouped,
        matched_baseline,
        public_verdict,
        rep_features,
    )
    from study_c_trunk_frame_transfer import actual_floors, fit

    from movesight.coaching._core.rules.side_view import _observe

    grouped = [r for r in floor.read(OLD_FEATURES) if r["cohort"] == "mendeley"]
    setup = floor.read(BASE)["folds"]
    original = actual_floors()
    cfg = floor.load_config(CONFIG)
    range_cfg = floor.load_config(
        floor.ROOT / "configs/experimental_grouped_floor_range.json"
    )
    trunk_cfg = floor.load_config(PROFILE)
    models, train_people, rows = {}, {}, []
    for p in sorted(set(persons.values())):
        training = [r for r in grouped if r["group"] != p]
        base = {t: fit_grouped(training, t, setup[t][p][0]) for t in ("range", "trunk")}
        midpoint, used = fit([r for r in original if r["person"] != p])
        train_people[p] = {
            "grouped_eligible_pool": sorted({r["group"] for r in training}),
            "midpoint": sorted(used),
        }
        if p in used or p in train_people[p]["grouped_eligible_pool"]:
            raise ValueError("Test person in training")
        models[p] = base, midpoint
    for key, clip in sorted(clips.items()):
        p, frames = persons[key], poses[key]
        base, midpoint = models[p]
        for ref in clip["reps"]:
            a, b = ref["first"], ref["last"]
            feats = rep_features(key, p, clip, frames, ref, cfg)
            previous = matched_baseline(feats, base, setup)
            row = evaluate(
                panel,
                key,
                clip,
                frames,
                a,
                b,
                0,
                {**feats, "range_held": previous["range"]},
                cfg,
            )
            # The other exploratory support-line overrides were not registered for this confirmation.
            del row["both_axes"], row["vertical_only"]
            row["alias"] = ref["alias"]
            row["public_full_fit"] = public_verdict(
                key, clip, frames, ref, range_cfg, "range"
            )
            row["public_strict"] = (
                "fail"
                if row["public_full_fit"] == "unknown"
                and row["base"] == "unknown"
                and row["corroborated_shallow"]
                else row["public_full_fit"]
            )
            ctx = make_context(key, cfg)
            _, pairs, close = floor.rep_inputs(frames, clip, a, b, ctx, cfg, 1)
            if extra_range:
                extra_range(row, pairs, close, cfg.rules)
            geometry = floor.evaluate_checks(pairs, close, ctx, cfg.rules)[1]
            selected = runtime.midpoint_features(
                pairs, close, trunk_cfg.rules, _observe
            )
            probability = (
                median(midpoint(x) for _, x in selected[0]) if selected else None
            )
            held_trunk = previous["trunk"]
            if (
                held_trunk == "unknown"
                and geometry.reason_code == "UNRESOLVED_DOWNWARD_HIP_OFFSET"
                and probability is not None
                and probability >= 0.5
            ):
                held_trunk = "fail"
            row["trunk"] = {
                "subtype": ref["trunk"],
                "truth": {
                    "straight": "pass",
                    "sag": "fail",
                    "pike": "fail",
                    "unknown": "unknown",
                }[ref["trunk"]],
                "held_17": previous["trunk"],
                "held_18": held_trunk,
                "public_18": public_verdict(key, clip, frames, ref, trunk_cfg, "trunk"),
            }
            rows.append(row)
    tables = {
        m: summarize(
            [(r["truth"], r[m], r["duration_seconds"], r["person"]) for r in rows]
        )
        for m in (
            "prior",
            "previously_rejected_only",
            "public_full_fit",
            "public_strict",
        )
    }
    trunk = {
        m: summarize(
            [
                (r["trunk"]["truth"], r["trunk"][m], r["duration_seconds"], r["person"])
                for r in rows
            ]
        )
        for m in ("held_17", "held_18", "public_18")
    }
    return {"training": train_people, "range": tables, "trunk": trunk, "rows": rows}


def study(poses_file, out):
    from study_c_floor_sustained_trunk import BASE, OLD_FEATURES

    if out.exists():
        raise FileExistsError(out)
    clips, sources, persons = locked_panel()
    poses = floor.load_poses(poses_file, clips, sources)
    prefix = verify_prefixes(poses)
    results = score_poses(clips, persons, poses, "tail")
    floor.write_json(
        out,
        {
            "hashes": {
                f.name: floor.sha256(f)
                for f in (PLAN, INDEX, REVIEW, poses_file, BASE, OLD_FEATURES)
            },
            "prior_prefix_frames_reproduced": prefix,
            **results,
        },
    )
    for name, metrics in {**results["range"], **results["trunk"]}.items():
        print(name, metrics["macro_f1"], metrics["confusion"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_subparsers(dest="action", required=True)
    acq = action.add_parser("capture")
    acq.add_argument("--model", type=Path, required=True)
    acq.add_argument("--out", type=Path, required=True)
    check = action.add_parser("study")
    check.add_argument("--poses", type=Path, required=True)
    check.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.action == "capture":
        capture(args)
    else:
        study(args.poses, args.out)
