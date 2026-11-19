"""Score predeclared agreements between external hip and held-person support-line models."""

import argparse
from itertools import product
from pathlib import Path

from report_c_effectiveness import subject_interval, summarize
from study_c_external_floor_panels import EVIDENCE, LABEL, floor

PLAN = floor.ROOT / "configs/c_floor_agreeing_posture.json"
EXTERNAL = EVIDENCE / "floor_external_four_panels.json"
SUPPORT = EVIDENCE / "floor_support_chain.json"


def agreed(external, guarded, support_labels):
    if not guarded or external == "unknown" or len(set(support_labels)) != 1:
        return "unknown"
    label = support_labels[0]
    return label if LABEL[label] == external else "unknown"


def decision(baseline, proposal, errors_only):
    change = LABEL[proposal]
    if change == "fail" or (not errors_only and change == "pass"):
        return change
    return baseline


def ceiling(baseline, proposals, truth, errors_only):
    if truth != "unknown" and any(
        decision(baseline, p, errors_only) == truth for p in proposals
    ):
        return truth
    return baseline


def known_score(rows, outcomes, pooled):
    series = [
        (LABEL[r["label"]], outcome, r["duration_seconds"], r["person"])
        for r, outcome in zip(rows, outcomes, strict=True)
    ]
    result = summarize(series)
    if pooled:
        result["person_resampled_metric"] = subject_interval(series)
    return result


def run(out):
    if out.exists():
        raise FileExistsError(out)
    external = {(r["clip"], *r["interval"]): r for r in floor.read(EXTERNAL)["rows"]}
    rows = []
    configs = ("wrist_ankle", "wrist_toe", "both_supports")
    for s in floor.read(SUPPORT)["rows"]:
        e = external.pop((s["clip"], *s["frames"]))
        if any(
            s[k] != e[k]
            for k in ("panel", "person", "label", "held_18", "duration_seconds")
        ):
            raise ValueError("Mismatched subject, reference, baseline or timing")
        proposals = {}
        for anchor, family in product(configs, ("logistic", "forest")):
            sensors = configs[:2] if anchor == "both_supports" else (anchor,)
            labels = [
                s["predictions"][sensor + "/" + family]["subtype"] for sensor in sensors
            ]
            proposals[anchor + "/" + family] = agreed(
                e["external"], e["guard_passed"], labels
            )
        rows.append(
            {
                **{
                    k: s[k]
                    for k in (
                        "panel",
                        "person",
                        "clip",
                        "frames",
                        "label",
                        "held_18",
                        "duration_seconds",
                    )
                },
                "external": e["external"],
                "guarded": e["guard_passed"],
                "proposals": proposals,
            }
        )
    if external or len(rows) != 260:
        raise ValueError("Incomplete set of 260 unique reviewed actions")
    panels = {}
    for name in ("original", "unused", "tail", "remaining", "all"):
        group = [r for r in rows if name == "all" or r["panel"] == name]
        pooled = name == "all"
        results = {
            "baseline": known_score(group, [r["held_18"] for r in group], pooled)
        }
        for method in group[0]["proposals"]:
            for mode, errors_only in (("errors_only", True), ("both_decisions", False)):
                actual = [
                    decision(r["held_18"], r["proposals"][method], errors_only)
                    for r in group
                ]
                best = [
                    ceiling(
                        r["held_18"],
                        [r["proposals"][method]],
                        LABEL[r["label"]],
                        errors_only,
                    )
                    for r in group
                ]
                results[method + "/" + mode] = {
                    "frozen": known_score(group, actual, pooled),
                    "oracle_ceiling": known_score(group, best, False),
                }
        for mode, errors_only in (("errors_only", True), ("both_decisions", False)):
            best = [
                ceiling(
                    r["held_18"],
                    r["proposals"].values(),
                    LABEL[r["label"]],
                    errors_only,
                )
                for r in group
            ]
            results["union_ceiling/" + mode] = known_score(group, best, False)
        panels[name] = results
    floor.write_json(
        out,
        {
            "input_sha256": {
                p.name: floor.sha256(p) for p in (PLAN, SUPPORT, EXTERNAL)
            },
            "panels": panels,
            "rows": rows,
        },
    )
    print("All 260 cycles, all actual policies and reference-assisted ceilings")
    for method, s in panels["all"].items():
        v = s.get("frozen", s)
        print(
            method,
            round(v["macro_f1"], 3),
            v["confusion"]["fail"].get("fail", 0),
            v["false_positive"],
            v["rejected_known"],
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    run(parser.parse_args().out)
