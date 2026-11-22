"""Test whether localized labels from other participants improve held-person trunk corrections."""

import argparse
from collections import Counter
from pathlib import Path

import numpy as np
from prepare_c_floor_unused_windows import EVIDENCE, floor
from report_c_effectiveness import summarize
from study_c_floor_arm_reach import POSES, TAIL
from study_c_floor_tail_confirmation import locked_panel
from study_c_remaining_floor import HOME, panel, reviewed_tracks
from study_c_trunk_frame_transfer import fit_parameters

PLAN = floor.ROOT / "configs/c_floor_evidence_frame_transfer.json"
BASE = EVIDENCE / "floor_phase_public.json"


def rows():
    from study_c_floor_sustained_trunk import CONFIG, load_rows, rep_features

    original, unused = load_rows()
    groups = {"original": original, "unused": unused}
    tail_clips, sources, tail_people = locked_panel()
    remaining_clips, remaining_people = panel()
    cfg = floor.load_config(CONFIG)
    for name, clips, people, poses in (
        ("tail", tail_clips, tail_people, floor.load_poses(POSES, tail_clips, sources)),
        (
            "remaining",
            remaining_clips,
            remaining_people,
            reviewed_tracks(remaining_clips)[0],
        ),
    ):
        groups[name] = [
            rep_features(k, people[k], c, poses[k], ref, cfg)
            for k, c in clips.items()
            for ref in c["reps"]
        ]
    prior = floor.read(BASE)
    flat = {}
    for name in ("original", "unused"):
        for r in prior["panels"][name]["rows"]:
            start, end = r["time_ms"]
            flat[name, r["clip"], *r["frames"]] = r["held_18"], (end - start) / 1000
    for name, path in (("remaining", HOME / "results.json"), ("tail", TAIL)):
        for r in floor.read(path)["rows"]:
            flat[name, r["clip"], *r["frames"]] = (
                r["trunk"]["held_18"],
                r["duration_seconds"],
            )
    seen = set()
    for name, data in groups.items():
        for r in data:
            key = (r["clip"], *r["frames"])
            if key in seen:
                raise ValueError("Identical repetition in two panels")
            seen.add(key)
            r["panel"] = name
            r["prior"], r["duration_seconds"] = flat.pop((name, *key))
    if flat or len(seen) != 260:
        raise ValueError("Incomplete published comparison")
    return [r for group in groups.values() for r in group]


def train_rows(data):
    output = []
    for r in data:
        if r["windows"] is None or r["label"] == "unknown":
            continue
        centers, v = r["windows"]
        if r["label"] != "straight":
            times = r["times"][centers]
            v = v[(abs(times[:, None] - np.array(r["support_ms"])).min(axis=1) <= 100)]
        if len(v):
            output.append(
                {
                    "person": r["person"],
                    "panel": r["panel"],
                    "label": r["label"],
                    "features": list(v),
                }
            )
    return output


def supported_cue(centers, times, probabilities, classes, cutoff=0.60):
    """Accept continuous native frame indices within a single high-probability subtype."""
    previous = previous_label = first = None
    for frame, scores in zip(centers, probabilities, strict=True):
        best = int(np.argmax(scores))
        label = str(classes[best])
        if label not in ("sag", "pike") or scores[best] < cutoff:
            previous = previous_label = None
            continue
        if (
            label != previous_label
            or previous is None
            or frame != previous + 1
            or times[frame] - times[previous] > 100
        ):
            first = frame
        if times[frame] - times[first] >= 100:
            return {
                "type": label,
                "native_offset": [int(first), int(frame)],
                "interval_ms": [int(times[first]), int(times[frame])],
            }
        previous, previous_label = frame, label
    return None


def run(out):
    if out.exists():
        raise FileExistsError(out)
    data = rows()
    training = train_rows(data)
    folds, records = {}, []
    for who in sorted({r["person"] for r in data}):
        held = [r for r in data if r["person"] == who]
        local = [
            {
                k: r[k]
                for k in (
                    "panel",
                    "clip",
                    "person",
                    "frames",
                    "label",
                    "prior",
                    "duration_seconds",
                )
            }
            | {"methods": {}}
            for r in held
        ]
        for mode in ("original", "all"):
            donors = [
                r
                for r in training
                if r["person"] != who and (mode == "all" or r["panel"] == "original")
            ]
            scale, model, people = fit_parameters(donors)
            if who in people:
                raise ValueError("Query person used in training")
            folds[who + "/" + mode] = {
                "training_people": people,
                "repetitions": len(donors),
                "counts": dict(Counter(r["label"] for r in donors)),
            }
            for r, pred in zip(held, local, strict=True):
                cue = None
                if r["windows"] is not None:
                    centers, features = r["windows"]
                    cue = supported_cue(
                        centers,
                        r["times"],
                        model.predict_proba(scale.transform(features)),
                        model.classes_,
                    )
                base = r["prior"]
                pred["methods"][mode] = {
                    "cue": cue,
                    "override": "fail" if cue else base,
                    "supplement": "fail" if cue and base == "unknown" else base,
                }
        records.extend(local)
    tables = {}
    for name in ("original", "unused", "tail", "remaining"):
        part = [r for r in records if r["panel"] == name]
        methods = {"prior": [r["prior"] for r in part]}
        for mode in ("original", "all"):
            for use in ("override", "supplement"):
                methods[mode + "/" + use] = [r["methods"][mode][use] for r in part]
        known = {
            "straight": "pass",
            "pike": "fail",
            "sag": "fail",
            "unknown": "unknown",
        }
        tables[name] = {
            k: summarize(
                [
                    (known[r["label"]], v, r["duration_seconds"], r["person"])
                    for r, v in zip(part, pred, strict=True)
                ]
            )
            for k, pred in methods.items()
        }
        print(
            name,
            [
                (k, round(v["macro_f1"], 3), v["false_positive"], v["rejected_known"])
                for k, v in tables[name].items()
            ],
        )
    floor.write_json(
        out,
        {
            "sha256": {
                p.name: floor.sha256(p)
                for p in (PLAN, BASE, TAIL, HOME / "results.json")
            },
            "tables": tables,
            "folds": folds,
            "rows": records,
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    run(parser.parse_args().out)
