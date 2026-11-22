"""Check if an earlier completed floor repetition corroborates a current posture cue."""

import argparse
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from capture_c_floor_contours import all_segments
from diagnose_c_held_cues import SUBTYPES, cutoff_ceiling
from report_c_effectiveness import subject_interval, summarize
from study_c_external_floor_panels import EVIDENCE, LABEL, PHASE, floor
from study_c_upper_arm import CONFIG

PLAN = floor.ROOT / "configs/c_floor_causal_posture.json"
FROZEN = EVIDENCE / "held_cue_limits.json"
METHODS = ("student", "pose")


def joints(frame, points, side):
    pt = [points.get(j + side) for j in (11, 23, 27)]
    if any(p is None or p[2] < 0.6 or p[3] is None or p[3] < 0.5 for p in pt):
        return None
    xy = np.array(pt)[:, :2]
    return (
        xy * frame[2:4]
        if np.isfinite(xy).all() and ((0 <= xy) & (xy <= 1)).all()
        else None
    )


def endpoints():
    earlier = floor.read(PHASE)["panels"]
    # These two panels score through the next closing event. Use only native pose
    # endpoints for history, retaining the published exposure duration for metrics.
    clocks = {
        (r["clip"], *r["frames"]): r["time_ms"]
        for panel in ("original", "unused")
        for r in earlier[panel]["rows"]
    }
    prior = {(r["clip"], *r["frames"]): r for r in floor.read(FROZEN)["floor"]["rows"]}
    rules = floor.load_config(CONFIG).rules
    groups = defaultdict(list)
    for panel, k, clip, frames, person in all_segments():
        a, b = frames[0], frames[-1]
        frozen = prior.pop((k, a[0], b[0]))
        start, close = clocks.pop((k, a[0], b[0]), (a[1], b[1]))
        if (
            frozen["person"] != person
            or start != a[1]
            or close < b[1]
            or (close - start) / 1000 != frozen["duration_seconds"]
        ):
            raise ValueError("Baseline subject or native interval changed")
        side, _, observed = floor.side_and_turn(frames, clip, rules)
        groups[k].append(
            {
                **{
                    key: frozen[key]
                    for key in (
                        "clip",
                        "person",
                        "label",
                        "held_18",
                        "frames",
                        "duration_seconds",
                        *METHODS,
                    )
                },
                "panel": panel,
                "times": [a[1], b[1]],
                "side": side,
                "xy": (joints(a, observed[0], side), joints(b, observed[-1], side)),
                "roi": tuple(clip["roi"]),
                "size": tuple(a[2:4]),
            }
        )
    if prior or clocks:
        raise ValueError("Missing reviewed cycles")
    return groups


def continuity(earlier, current, max_gap):
    if earlier is None:
        return "first"
    if any(earlier[k] != current[k] for k in ("clip", "person", "side", "size", "roi")):
        return "view_or_context"
    gap = current["times"][0] - earlier["times"][1]
    if current["frames"][0] < earlier["frames"][1] or gap < 0:
        return "overlap"
    if gap > max_gap:
        return "time_gap"
    start, end = current["xy"][0], earlier["xy"][1]
    if start is None or end is None:
        return "tracking"
    scale = (np.linalg.norm(start[2] - start[0]) + np.linalg.norm(end[2] - end[0])) / 2
    displacement = np.median(np.linalg.norm(start - end, axis=1))
    if scale < 5 or displacement > 0.15 * scale:
        return "endpoint_displacement"
    return "linked"


def corroborate(history, method):
    result = {}
    for subtype in SUBTYPES:
        scores = [r[method][subtype] for r in history]
        result[subtype] = (
            min(scores) if scores and all(v is not None for v in scores) else None
        )
    return result


def records(groups):
    result = []
    for _, reps in sorted(groups.items()):
        reps.sort(key=lambda r: tuple(r["frames"]))
        history = {g: [] for g in (100, 500)}
        largest_end = -1
        for i, rep in enumerate(reps):
            row = {k: v for k, v in rep.items() if k not in ("xy", "roi", "size")}
            row["links"], row["scores"] = {}, {}
            for max_gap, chain in history.items():
                prev = reps[i - 1] if i else None
                reason = continuity(prev, rep, max_gap)
                if largest_end > rep["frames"][0]:
                    reason = "overlap"
                if reason != "linked":
                    chain.clear()
                row["links"][str(max_gap)] = {
                    "reason": reason,
                    "preceding": [r["frames"] for r in chain],
                    "gap_ms": rep["times"][0] - prev["times"][1]
                    if prev is not None
                    else None,
                }
                for n in (1, 2):
                    available = [*chain[-n:], rep] if len(chain) >= n else []
                    for method in METHODS:
                        row["scores"][f"{method}/{max_gap}/{n}"] = corroborate(
                            available, method
                        )
                chain.append(rep)
                del chain[:-2]
            largest_end = max(largest_end, rep["frames"][1])
            result.append(row)
    return result


def summarize_policy(rows, key, cutoff, interval=False):
    series = []
    corrected, added = 0, 0
    actions = Counter()
    for r in rows:
        votes = [
            k for k, v in r["scores"][key].items() if v is not None and v >= cutoff
        ]
        pred = "fail" if votes else r["held_18"]
        actions["both_qualify"] += len(votes) == 2
        actions["sag_only"] += votes == ["sag"]
        actions["pike_only"] += votes == ["pike"]
        truth = LABEL[r["label"]]
        corrected += bool(votes and truth == "fail" and r["held_18"] == "pass")
        added += bool(votes and truth == "pass" and r["held_18"] != "fail")
        series.append((truth, pred, r["duration_seconds"], r["person"]))
    measured = summarize(series)
    if interval:
        measured["person_resampled_metric"] = subject_interval(series)
    return {
        **measured,
        "corrected_wrong_passes": corrected,
        "added_false_positives": added,
        "qualifying_cues": dict(actions),
    }


def evaluate(rows):
    primary = "student/500/1"
    all_keys = tuple(rows[0]["scores"])
    result = {
        "baseline": summarize(
            [
                (LABEL[r["label"]], r["held_18"], r["duration_seconds"], r["person"])
                for r in rows
            ]
        ),
        "policies": {},
        "reference_selected_ceilings": {},
        "continuity": {},
    }
    for gap in (100, 500):
        result["continuity"][str(gap)] = dict(
            Counter(r["links"][str(gap)]["reason"] for r in rows)
        )
    for key in all_keys:
        result["policies"][key] = {
            f"{c:.2f}": summarize_policy(
                rows, key, c, interval=(key == primary and c == 0.8)
            )
            for c in (0.6, 0.8)
        }
        data = [{**r, "candidate": r["scores"][key]} for r in rows]
        result["reference_selected_ceilings"][key] = cutoff_ceiling(data, "candidate")
    result["per_person_primary"] = {
        g: summarize_policy([r for r in rows if r["person"] == g], primary, 0.8)
        for g in sorted({r["person"] for r in rows})
    }
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    if args.out.exists():
        raise FileExistsError(args.out)
    raw = records(endpoints())
    scored = evaluate(raw)
    floor.write_json(
        args.out,
        {
            "plan_sha256": floor.sha256(PLAN),
            "previous_sha256": floor.sha256(FROZEN),
            "summary": scored,
            "rows": raw,
        },
    )
    for k, v in scored["policies"].items():
        m = v["0.80"]
        print(
            k,
            m["macro_f1"],
            m["false_positive"],
            m["rejected_known"],
            scored["reference_selected_ceilings"][k]["reference_selected"]["macro_f1"],
        )
