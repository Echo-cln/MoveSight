"""Find further Vicon-confirmed squat asymmetries in preselected, previously unpaired trials."""

from argparse import ArgumentParser
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from compare_c_optical_knees import marker_measurements, write_traces
from fetch_c_optical_transfer import ARCHIVES, CACHE, discover, obtain
from study_c_side_pushups import ROOT, load_config, read, sha256, write_json
from study_c_stance_conflict import conflict_result
from study_c_stance_reference import trial

PLAN = ROOT / "configs/c_optical_enrichment_plan.json"
PUBLIC = ROOT / "docs/C/evidence/stance_followup/enrichment"
CACHE_DIR = CACHE / "optical_enrichment"
FORM = "incorrect"


def member(person, rep, sensor="Vicon", kind="Positions"):
    return f"{ARCHIVES[FORM][0]}/{sensor}/{kind}/m01_{person}_e{rep:02}_{kind.lower()}_inc.txt"


def run(args):
    plan = read(PLAN)
    rules = load_config(ROOT / "configs/experimental_shoulder_travel.json").rules
    catalog = {}
    if args.discover:
        candidates = [
            member(person, n, sensor, kind)
            for person in plan["people"]
            for batch in plan["episode_batches"]
            for n in batch
            for sensor, kind in (("Vicon", "Positions"), ("Kinect", "Positions"), ("Kinect", "Angles"))
        ]
        catalog = discover(FORM, candidates)
    else:
        catalog = read(PUBLIC / "sources.json")
    seen = {}

    def acquire(names):
        new = [name for name in names if name not in seen]
        if (
            sum(s["bytes"] for s in seen.values()) + sum(catalog[n]["bytes"] for n in new)
            > plan["max_source_bytes"]
        ):
            raise ValueError("Complete batch exceeds fixed sample budget")
        if args.fetch:
            with ThreadPoolExecutor(max_workers=6) as pool:
                seen.update(pool.map(lambda n: obtain(CACHE_DIR, FORM, n, catalog[n]), new))
        else:
            for n in new:
                expected = catalog[n]
                if sha256(CACHE_DIR / n) != expected["sha256"]:
                    raise ValueError("Raw source changed: " + n)
                seen[n] = expected

    rows = []
    positives = set()
    for batch in plan["episode_batches"]:
        keys = [(person, n) for person in plan["people"] for n in batch]
        acquire([member(*key) for key in keys])
        for person, n in keys:
            optical, _ = marker_measurements(CACHE_DIR / member(person, n), rules)
            if optical["sustained_difference"] is None:
                band = "unobserved"
            elif optical["sustained_difference"]:
                band = "error"
                positives.add(person)
            elif optical["max_difference_deg"] <= rules.squat_symmetry_pass_max_deg:
                band = "small"
            else:
                band = "intermediate"
            rows.append({"person": person, "rep": n, "band": band, "optical": optical})
        print("Completed optical batch", batch, "positive people", sorted(positives), flush=True)
        if len(positives) >= plan["stop_after_distinct_positive_people"]:
            break
    selected = []
    for person in sorted(positives):
        for band in ("error", "small"):
            subset = [r for r in rows if r["person"] == person and r["band"] == band]
            if subset:
                selected.append(min(subset, key=lambda r: r["rep"]))
    acquire(
        [
            member(r["person"], r["rep"], "Kinect", kind)
            for r in selected
            for kind in ("Positions", "Angles")
        ]
    )
    contrasts, traces = [], []
    for row in selected:
        person, n = row["person"], row["rep"]
        pos, rot = [
            np.loadtxt(CACHE_DIR / member(person, n, "Kinect", kind), delimiter=",")
            for kind in ("Positions", "Angles")
        ]
        optical_path = CACHE_DIR / member(person, n)
        paired = trial(FORM, person, n, pos, rot, optical_path, rules)
        if paired["optical"] != row["optical"] or paired["optical_band"] != row["band"]:
            raise ValueError("Raw pairing changed the independent reference")
        paired["confirmed_conflict"] = conflict_result(paired)
        paired["includes_unresolved"] = conflict_result(paired, include_uncertain=True)
        contrasts.append(paired)
        traces.append(((person, FORM, n), marker_measurements(optical_path, rules)[1]))
    args.out.mkdir(parents=True, exist_ok=False)
    write_json(args.out / "sources.json", seen)
    write_json(
        args.out / "report.json",
        {
            "counts": dict(Counter(r["band"] for r in rows)),
            "positive_people": sorted(positives),
            "source_bytes": sum(s["bytes"] for s in seen.values()),
            "screening": rows,
            "paired": contrasts,
        },
    )
    if traces:
        write_traces(args.out / "paired_traces.csv.gz", traces)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--fetch", action="store_true", help="Fetch missing selected members only")
    parser.add_argument(
        "--discover",
        action="store_true",
        help="Use the versioned archive index instead of the frozen manifest",
    )
    args = parser.parse_args()
    if args.out.exists():
        parser.error("Choose a new output directory")
    run(args)
