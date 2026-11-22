"""Replay fixed external hip weights on every reviewed floor cycle using the archived camera tracks."""

import argparse
from collections import Counter
from pathlib import Path

from prepare_c_floor_unused_windows import EVIDENCE, floor
from report_c_effectiveness import subject_interval, summarize
from study_c_floor_arm_reach import POSES
from study_c_floor_support_line_range import evidence_rows
from study_c_floor_tail_confirmation import locked_panel
from study_c_remaining_floor import HOME, panel, reviewed_tracks

PLAN = floor.ROOT / "configs/c_floor_external_four_panels.json"
ORIGINAL = EVIDENCE / "external_floor_hips.json"
PHASE = EVIDENCE / "floor_phase_public.json"
TAIL = EVIDENCE / "floor_tail_confirmation.json"
REMAINING = HOME / "results.json"
LABEL = {"straight": "pass", "sag": "fail", "pike": "fail", "unknown": "unknown"}
METHODS = (
    "held_18",
    "external",
    "fallback_17",
    "fallback_18",
    "override_18",
    "calibrated_18",
)


def inputs(*, with_closing=False):
    for name, key, clip, track, a, b, base, reference in evidence_rows():
        if name != "mmfit":
            if base:
                raise ValueError("Expected original source frame numbering")
            yield name, key, clip, track[a : b + 1 + with_closing], reference["person"]
    clips, sources, people = locked_panel()
    tracks = floor.load_poses(POSES, clips, sources)
    remaining_clips, remaining_people = panel()
    for name, catalog, owners, observations in (
        ("tail", clips, people, tracks),
        (
            "remaining",
            remaining_clips,
            remaining_people,
            reviewed_tracks(remaining_clips)[0],
        ),
    ):
        for key, clip in sorted(catalog.items()):
            for rep in clip["reps"]:
                a, b = rep["first"], rep["last"]
                yield name, key, clip, observations[key][a : b + 1 + with_closing], owners[key]


def prior_results():
    result = {}
    for name, p in floor.read(PHASE)["panels"].items():
        if name == "mmfit":
            continue
        for r in p["rows"]:
            a, b = r["time_ms"]
            result[name, r["clip"], *r["frames"]] = (
                r["person"],
                r["label"],
                r["held_17"],
                r["held_18"],
                (b - a) / 1000,
            )
    for path in (TAIL, REMAINING):
        for r in floor.read(path)["rows"]:
            t = r["trunk"]
            result[r["panel"], r["clip"], *r["frames"]] = (
                r["person"],
                t["subtype"],
                t["held_17"],
                t["held_18"],
                r["duration_seconds"],
            )
    return result


def qualifies(r, cutoff):
    return bool(
        cutoff is not None
        and r["guard_passed"]
        and r["external"] == "fail"
        and r["p_error"] >= cutoff
    )


def other_control_threshold(controls):
    if not controls:
        raise ValueError("No other-person normal controls")
    for cutoff in (0.50, 0.65, 0.80, 0.90, 0.95, None):
        count = sum(qualifies(r, cutoff) for r in controls)
        if 20 * count <= len(controls):
            return cutoff, count
    raise AssertionError("Disabled proposal must preserve all controls")


def metrics(rows, with_interval):
    report = {}
    for name in METHODS:
        series = [
            (LABEL[r["label"]], r[name], r["duration_seconds"], r["person"])
            for r in rows
        ]
        score = summarize(series)
        score["subtypes"] = {
            k: dict(Counter(r[name] for r in rows if r["label"] == k)) for k in LABEL
        }
        if with_interval:
            score["person_resampled_metric"] = subject_interval(series)
        report[name] = score
    return report


def run(folder, out):
    from study_c_external_floor_hips import CONFIG, load_external, predict
    from study_c_external_floor_hips import PLAN as RELEASE

    if out.exists():
        raise FileExistsError(out)
    model = load_external(folder, False, floor.read(RELEASE))
    selected = model[2][:-1].get_feature_names_out()
    if not all(
        str(n).startswith(("scaler__hip_deviation_", "scaler__torso_angle_"))
        for n in selected
    ):
        raise ValueError("Compact observations do not support this release")
    original = {
        (r["clip"], r["first"], r["last"]): r for r in floor.read(ORIGINAL)["rows"]
    }
    prior = prior_results()
    rules = floor.load_config(CONFIG).rules
    rows = []
    for name, key, clip, selected_frames, person in inputs():
        a, b = selected_frames[0][0], selected_frames[-1][0]
        who, label, base17, base18, seconds = prior.pop((name, key, a, b))
        if person != who or len(selected_frames) != b - a + 1:
            raise ValueError("Person or source clock mismatch")
        side, turn, observed = floor.side_and_turn(selected_frames, clip, rules)
        r = predict(model, None, observed, selected_frames, side, turn, rules)
        fallback17 = (
            r["external"] if base17 == "unknown" and r["guard_passed"] else base17
        )
        fallback18 = (
            r["external"] if base18 == "unknown" and r["guard_passed"] else base18
        )
        if name == "original":
            old = original.pop((key, a, b))
            if (
                old["original"] != base17
                or old["supplement"] != fallback17
                or any(old[k] != v for k, v in r.items())
            ):
                raise ValueError(
                    "Published full-joint probabilities or decisions changed"
                )
        rows.append(
            {
                "person": person,
                "panel": name,
                "clip": key,
                "interval": [a, b],
                "label": label,
                "duration_seconds": seconds,
                "held_17": base17,
                "held_18": base18,
                **r,
                "fallback_17": fallback17,
                "fallback_18": fallback18,
                "override_18": "fail" if qualifies(r, 0.50) else fallback18,
            }
        )
    if (
        original
        or prior
        or len({(r["clip"], *r["interval"]) for r in rows}) != 260
        or len(rows) != 260
    ):
        raise ValueError("Four-panel comparison did not cover 260 unique intervals")
    people = sorted({r["person"] for r in rows})
    folds = {}
    for who in people:
        controls = [r for r in rows if r["person"] != who and r["label"] == "straight"]
        cutoff, count = other_control_threshold(controls)
        folds[who] = {
            "cutoff": cutoff,
            "eligible_controls": len(controls),
            "false_proposals": count,
            "guarded_controls": sum(r["guard_passed"] for r in controls),
            "control_people": sorted({r["person"] for r in controls}),
        }
        for r in rows:
            if r["person"] == who:
                r["calibrated_18"] = "fail" if qualifies(r, cutoff) else r["held_18"]
    results = {
        n: metrics([r for r in rows if r["panel"] == n], False)
        for n in ("original", "unused", "tail", "remaining")
    }
    results["all"] = metrics(rows, True)
    for name, values in results.items():
        print(
            name,
            [
                (m, round(s["macro_f1"], 3), s["false_positive"], s["rejected_known"])
                for m, s in values.items()
            ],
        )
    floor.write_json(
        out,
        {
            "input_sha256": {
                p.name: floor.sha256(p)
                for p in (PLAN, RELEASE, ORIGINAL, PHASE, TAIL, REMAINING)
            },
            "weight_sha256": floor.read(RELEASE)["weight_sha256"],
            "full_capture_parity_repetitions": 132,
            "threshold_folds": folds,
            "panels": results,
            "rows": rows,
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--external",
        type=Path,
        required=True,
        help="Existing verified PosePro release cache",
    )
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    run(args.external, args.out)
