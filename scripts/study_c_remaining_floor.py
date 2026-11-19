"""Replay the frozen range and trunk rules on all remaining eligible RGB-reviewed cycles."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from prepare_c_floor_unused_windows import inventory
from prepare_c_remaining_floor import (
    GAP_INDEX,
    HOME,
    INDEX,
    PLAN,
    PRIOR,
    REVIEW,
    TAIL_INDEX,
    floor,
)
from report_c_effectiveness import summarize
from study_c_floor_arm_reach import POSES
from study_c_floor_forearm_bound import forearm_measure, supplement, verdict
from study_c_floor_tail_confirmation import capture, locked_panel, score_poses

EXTENSION = HOME / "extension.json"


def panel():
    index, review = floor.read(INDEX), floor.read(REVIEW)
    if (
        index["inputs"]
        != {p.name: floor.sha256(p) for p in (PLAN, GAP_INDEX, TAIL_INDEX, PRIOR)}
        or review["plan_sha256"] != floor.sha256(PLAN)
        or review["index_sha256"] != floor.sha256(INDEX)
    ):
        raise ValueError(
            "Changed selection plan, frozen candidate, or reviewed interval index"
        )
    clips, groups = {}, {}
    for w, record in zip(index["rows"], review["rows"], strict=True):
        if (
            record["alias"] != w["alias"]
            or not record["reps"]
            and not record.get("reason")
        ):
            raise ValueError("Missing or unidentified interval review")
        seen = set(w["shown"])
        key = w["clip"]
        previous = -1
        for i, r in enumerate(record["reps"], start=1):
            a, m, b = r["first"], r["bottom"], r["last"]
            if (
                r["alias"] != f"{w['alias']}-{i}"
                or not previous <= a < m < b
                or r["range"] not in ("pass", "shallow", "unknown")
                or r["trunk"] not in ("straight", "pike", "sag", "unknown")
                or not r["range_frames"]
                or not r["trunk_frames"]
                or not {a, m, b, *r["range_frames"], *r["trunk_frames"]}.issubset(seen)
                or any(x < a or x > b for x in r["range_frames"] + r["trunk_frames"])
            ):
                raise ValueError(
                    "Invalid reviewed boundaries or evidence in " + w["alias"]
                )
            if any(
                a <= right and b >= left
                for left, right in index["inventory"][key]["excluded_intervals"]
            ):
                raise ValueError("Review overlaps a previous window")
            clip = clips.setdefault(
                key,
                {
                    "source_sha256": w["sha256"],
                    "roi": w["roi"],
                    "head_side": w["head_side"],
                    "variant": "palms_toes_floor",
                    "reps": [],
                },
            )
            clip["reps"].append(r)
            groups[key] = w["group"]
            previous = b
    for clip in clips.values():
        clip["reps"].sort(key=lambda r: r["first"])
    return clips, groups


def base_tracks(clips):
    old, _ = inventory()
    t_clips, t_sources, _ = locked_panel()
    tails = floor.load_poses(POSES, t_clips, t_sources)
    tracks = {}
    for k, clip in clips.items():
        prior, _, track = old[k]
        if any(
            clip[field] != prior[field]
            for field in ("source_sha256", "head_side", "roi")
        ):
            raise ValueError("Mismatched prior movie or crop")
        extra = tails.get(k, [])
        n = min(len(track), len(extra))
        if track[:n] != extra[:n]:
            raise ValueError("Previously published overlapping pose tracks differ")
        tracks[k] = max((track, extra), key=len)
    return tracks


def required(clip):
    return clip["reps"][-1]["last"] + 2


def capture_missing(model, out):
    if out.exists():
        raise FileExistsError(out)
    clips, groups = panel()
    tracks = base_tracks(clips)
    missing = {
        k: {**c, "reps": c["reps"][-1:]}
        for k, c in clips.items()
        if required(c) > len(tracks[k])
    }
    sources = {
        k: {"representative": k, "sha256": c["source_sha256"]}
        for k, c in missing.items()
    }
    records = {}
    with TemporaryDirectory() as temp:
        path = Path(temp) / "new_tracks.gz"
        if missing:
            capture(
                SimpleNamespace(model=model, out=path),
                lambda: (missing, sources, groups),
            )
            for k, track in floor.load_poses(path, missing, sources).items():
                n = len(tracks[k])
                if track[:n] != tracks[k]:
                    raise ValueError("Reextracted coordinates or timestamps differ")
                records[k] = {
                    "source_sha256": sources[k]["sha256"],
                    "matched_prefix_frames": n,
                    "frames": [
                        [i, t, w, h, [p[j] for j in floor.JOINTS] if p else []]
                        for i, t, w, h, p in track[n:]
                    ],
                }
    floor.write_json(
        out,
        {
            "review_sha256": floor.sha256(REVIEW),
            "model_sha256": floor.sha256(model),
            "joints": list(floor.JOINTS),
            "extensions": records,
        },
    )


def reviewed_tracks(clips, extension=EXTENSION):
    tracks = base_tracks(clips)
    additions = floor.read(extension)
    if (
        additions["review_sha256"] != floor.sha256(REVIEW)
        or additions["joints"] != list(floor.JOINTS)
        or additions["model_sha256"] != floor.MODEL_SHA
    ):
        raise ValueError("Unexpected extraction or source review")
    extra = dict(additions["extensions"])
    counts = {}
    for k, c in clips.items():
        n = required(c)
        prior = tracks[k][:n]
        counts[k] = {"reused_frames": len(prior), "new_frames": n - len(prior)}
        if len(prior) < n:
            add = extra.pop(k)
            if add["source_sha256"] != c["source_sha256"] or add[
                "matched_prefix_frames"
            ] != len(prior):
                raise ValueError("Changed source or prefix")
            for i, t, w, h, pts in add["frames"]:
                if (
                    i != len(prior)
                    or t <= prior[-1][1]
                    or (w, h) != tuple(prior[-1][2:4])
                    or len(pts) not in (0, len(floor.JOINTS))
                ):
                    raise ValueError("Invalid native extension frame")
                prior.append((i, t, w, h, dict(zip(floor.JOINTS, pts))))
            if len(prior) != n:
                raise ValueError("Missing native successor")
        tracks[k] = prior
    if extra:
        raise ValueError("Unexpected surplus clip")
    return tracks, counts


def score(out, extension):
    if out.exists():
        raise FileExistsError(out)
    clips, groups = panel()
    tracks, counts = reviewed_tracks(clips, extension)

    def with_forearm(row, pairs, close, rules):
        status, values = forearm_measure(pairs, close, rules)
        geom = verdict(
            {
                **values,
                "observation": status,
                "corroborated_shallow": row["corroborated_shallow"],
            }
        )
        row["forearm"] = {
            "observation": status,
            **values,
            "geometry": geom,
            "held": supplement(row["base"], row["prior"], geom),
            "public_base_with_research_rule": supplement(
                row["base"], row["public_full_fit"], geom
            ),
        }

    batch = score_poses(clips, groups, tracks, "remaining", with_forearm)
    batch["range"] = {
        k: v for k, v in batch["range"].items() if k in ("prior", "public_full_fit")
    }
    for mode in ("held", "public_base_with_research_rule"):
        batch["range"]["forearm_" + mode] = summarize(
            [
                (r["truth"], r["forearm"][mode], r["duration_seconds"], r["person"])
                for r in batch["rows"]
            ]
        )
    for row in batch["rows"]:
        del row["previously_rejected_only"], row["public_strict"]
    floor.write_json(
        out,
        {
            "hashes": {
                p.name: floor.sha256(p)
                for p in (INDEX, REVIEW, PLAN, PRIOR, extension, POSES)
            },
            "native_frame_counts": counts,
            **batch,
        },
    )
    for k in ("range", "trunk"):
        for name, s in batch[k].items():
            print(k, name, s["macro_f1"], s["confusion"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="action", required=True)
    extract = subs.add_parser("capture")
    extract.add_argument("--model", required=True, type=Path)
    extract.add_argument("--out", required=True, type=Path)
    check = subs.add_parser("study")
    check.add_argument("--extension", type=Path, default=EXTENSION)
    check.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    if args.action == "capture":
        capture_missing(args.model, args.out)
    else:
        score(args.out, args.extension)
