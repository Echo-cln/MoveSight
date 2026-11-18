"""Check whether a stance-sensitive cue should be withdrawn on separate optical subjects."""

import json
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path

import numpy as np
from fetch_c_optical_transfer import ARCHIVES, CACHE, ROOT, obtain
from study_c_stance_reference import (
    CONTACT_FRACTION,
    load_config,
    trial,
    verify,
    write_json,
    write_jsonl,
)

EVIDENCE = ROOT / "docs/C/evidence/stance_followup"
PLAN = ROOT / "configs/c_stance_conflict_plan.json"


def conflict_result(row, *, include_uncertain=False):
    current = row["current"]["verdict"]
    stance = row["stance"]
    if current != "fail" or "endpoint_drift_ratio" not in stance:
        return current
    moved = (
        stance["endpoint_drift_ratio"] <= CONTACT_FRACTION
        and stance["foot_motion_p90_ratio"] > CONTACT_FRACTION
        and stance["maximum_unconfirmed_gap_ms"] > 100
    )
    alternate = row["fixed_feet"]["verdict"]
    if moved and (alternate == "pass" or (include_uncertain and alternate == "unknown")):
        return "unknown"
    return current


def confirmation(fetch):
    selection = json.loads(PLAN.read_text(encoding="utf8"))["confirmation"]
    prior = json.loads((ROOT / "docs/C/evidence/v090/ui_sources.json").read_text(encoding="utf8"))
    locked = json.loads((EVIDENCE / "conflict_sources.json").read_text(encoding="utf8"))["members"]
    cfg = load_config(ROOT / "configs/experimental_shoulder_travel.json").rules
    for form, (folder, _) in ARCHIVES.items():
        suffix = "_inc" if form == "incorrect" else ""
        directory = CACHE / "stance_confirmation"
        for person in selection["persons"]:
            for rep in selection["episodes"][form]:
                stem = f"m01_{person}_e{rep:02}_"
                name = f"{folder}/Vicon/Positions/{stem}positions{suffix}.txt"
                if fetch and not (directory / name).is_file():
                    obtain(directory, form, name, locked[form][name])
                optical = verify(directory / name, locked[form][name]["sha256"])
                tables = []
                for kind in ("Positions", "Angles"):
                    k = f"{folder}/Kinect/{kind}/{stem}{kind.lower()}{suffix}.txt"
                    tables.append(
                        np.loadtxt(verify(CACHE / ("ui_" + form) / k, prior[k]["sha256"]), delimiter=",")
                    )
                yield trial(form, person, rep, *tables, optical, cfg)


def run(out, fetch):
    results = []
    for panel in ("reviewed", "new", "camera", "confirmation"):
        if panel == "confirmation":
            records = confirmation(fetch)
        else:
            records = (
                json.loads(l)
                for l in (EVIDENCE / panel / "repetitions.jsonl").read_text(encoding="utf8").splitlines()
            )
        for row in records:
            results.append(
                {
                    "panel": panel,
                    "person": row["person"],
                    "rep": row["rep"],
                    "recording": row.get("recording"),
                    "author_form": row.get("author_form"),
                    "optical_band": row["optical_band"],
                    "current": row["current"]["verdict"],
                    "confirmed_conflict": conflict_result(row),
                    "includes_unresolved": conflict_result(row, include_uncertain=True),
                    "stance": row["stance"],
                    "fixed_feet": row["fixed_feet"],
                    "optical": row.get("optical"),
                }
            )
    summary = {}
    for panel in sorted({r["panel"] for r in results}):
        group = [r for r in results if r["panel"] == panel]
        summary[panel] = {}
        for field in ("current", "confirmed_conflict", "includes_unresolved"):
            by_band = {}
            for band in ("small", "intermediate", "error", "unobserved"):
                counts = Counter(r[field] for r in group if r["optical_band"] == band)
                by_band[band] = {k: counts[k] for k in ("pass", "unknown", "fail")}
            summary[panel][field] = by_band
    out.mkdir(parents=True, exist_ok=False)
    write_jsonl(out / "repetitions.jsonl", results)
    write_json(out / "report.json", summary)
    print(json.dumps(summary["confirmation"]))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    run(args.out, args.fetch)
