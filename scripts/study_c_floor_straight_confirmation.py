"""Check whether two independently computed indications of a straight trunk can resolve false cues."""

import argparse
from collections import Counter
from pathlib import Path

from capture_c_floor_relative_depth import (
    external_identity,
    external_inputs,
    load_depths,
)
from report_c_effectiveness import subject_interval, summarize
from study_c_external_floor_panels import EVIDENCE, LABEL, floor
from study_c_floor_bilateral_depth import PRIOR
from study_c_floor_matched_depth import dataset
from study_c_floor_trajectory_neighbors import query, train, trajectory
from study_c_floor_view_offset import BASELINE
from study_c_upper_arm import CONFIG

PLAN = floor.ROOT / "configs/c_floor_straight_confirmation.json"
NEIGHBORS = EVIDENCE / "floor_trajectory_neighbors.json"


def key(r):
    return (r["clip"], *r["frames"])


def inputs():
    sources = floor.read(BASELINE)["rows"]
    neighbors = floor.read(NEIGHBORS)["rows"]
    previous = floor.read(PRIOR)["rows"]
    for panel, rs in sources.items():
        votes = {key(r): r for r in neighbors[panel]}
        if panel == "ucf_target":
            probs = {
                key(r): r["probabilities"]
                for r in floor.read(EVIDENCE / "ucf_hip_group_scores.json")["rows"]
            }
        else:
            probs = {key(r): r["xyz"]["probabilities"] for r in previous[panel]}
        rows = []
        for r in rs:
            n = votes.pop(key(r))
            if (n["person"], n["label"], n["base"]) != (
                r["person"],
                r["label"],
                r["predictions"]["depth"]["decision"],
            ):
                raise ValueError("Donor-vote and sustained-peak cohorts differ")
            rows.append(
                {
                    **{
                        k: n[k]
                        for k in (
                            "person",
                            "label",
                            "base",
                            "clip",
                            "frames",
                            "duration_seconds",
                            "overlap",
                        )
                    },
                    "votes": n["state"],
                    "straight": probs.pop(key(r))["straight"],
                    "sustained_cues": r["predictions"]["depth"]["cues"],
                    "both_measured": all(
                        s is not None for s in r["peaks"]["depth"].values()
                    ),
                }
            )
        if votes or probs:
            raise ValueError("Unmatched predictions")
        yield panel, rows
    training = dataset("mendeley", previous["mendeley"], trajectory)
    fitted = train(training, None)
    review, poses, depths = (
        EVIDENCE / ("kaggle_new_" + f)
        for f in ("review.json", "poses.jsonl.gz", "depths.jsonl.gz")
    )
    zz = load_depths(depths, external_identity(review, poses))
    rules = floor.load_config(CONFIG).rules
    scored = {
        key(r): r for r in floor.read(EVIDENCE / "kaggle_new_scores.json")["rows"]
    }
    found = []
    for _, k, c, frames, _ in external_inputs(review, poses):
        r = scored.pop((k, frames[0][0], frames[-1][0]))
        vote, _ = query(trajectory(k, c, frames, zz, rules), fitted)
        found.append(
            {
                "person": r["scene"],
                "label": r["trunk_subtype"],
                "base": r["trunk_sustained"],
                "clip": k,
                "frames": r["frames"],
                "duration_seconds": r["duration_seconds"],
                "overlap": r["prior_pilot_scene"],
                "votes": vote,
                "straight": r["probabilities"]["straight"],
                "sustained_cues": r["sustained_cues"],
                "both_measured": all(s is not None for s in r["peaks"].values()),
            }
        )
    if scored:
        raise ValueError("Missing new film")
    yield "kaggle", found


def policies(r):
    enabled = r["base"] == "fail" and r["both_measured"] and not r["sustained_cues"]
    p = enabled and r["straight"] is not None and r["straight"] >= 0.9
    n = enabled and r["votes"] == "straight"
    return {
        "both_unknown": "unknown" if p and n else r["base"],
        "both_pass": "pass" if p and n else r["base"],
        "probability_only_unknown": "unknown" if p else r["base"],
        "neighbors_only_unknown": "unknown" if n else r["base"],
    }


def run(out):
    records, tables, diagnostics = {}, {}, {}
    for panel, rows in inputs():
        for r in rows:
            r["decisions"] = policies(r)
        records[panel] = rows
        tables[panel] = {}
        diagnostic = Counter()
        for r in rows:
            if r["base"] == "fail" and r["label"] == "straight":
                diagnostic["all_false_alarms"] += 1
                if r["both_measured"] and not r["sustained_cues"]:
                    diagnostic["measured_without_peak_cue"] += 1
                for method, d in r["decisions"].items():
                    diagnostic[method] += int(d != r["base"])
        diagnostics[panel] = dict(diagnostic)
        groups = (
            {"all": rows}
            if panel == "kaggle"
            else {"retained": [r for r in rows if not r["overlap"]]}
        )
        if panel == "kaggle":
            groups["new_scenes"] = [r for r in rows if not r["overlap"]]
        for scope, selected in groups.items():
            tab = {}
            for method in rows[0]["decisions"]:
                obs = [
                    (
                        LABEL[r["label"]],
                        r["decisions"][method],
                        r["duration_seconds"],
                        r["person"],
                    )
                    for r in selected
                ]
                t = summarize(obs)
                if panel == "mendeley" and method == "both_unknown":
                    t["interval"] = subject_interval(obs)
                tab[method] = t
            tables[panel][scope] = tab
        print(panel, diagnostic, [(m, v["macro_f1"]) for m, v in tab.items()])
    floor.write_json(
        out,
        {
            "plan_sha256": floor.sha256(PLAN),
            "baseline_sha256": floor.sha256(BASELINE),
            "neighbors_sha256": floor.sha256(NEIGHBORS),
            "rows": records,
            "tables": tables,
            "retrospective_false_alarm_counts": diagnostics,
        },
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    if args.out.exists():
        raise FileExistsError(args.out)
    run(args.out)
