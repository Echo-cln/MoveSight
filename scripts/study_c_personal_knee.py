"""One exposed hypothesis from the V0.6 misses: personalized bottom knee spacing.

Use two same-person, same-camera author-confirmed correct repetitions as a
reference. Reserve them before evaluation. Choose a single fail threshold on
Petra/Terka, using the cue alone, then test it as an additional fail condition
on the other three previously examined people. It never adds a pass verdict.
"""
import argparse
from collections import defaultdict
import csv
from itertools import combinations
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from movesight.coaching.io import write_json
from movesight.coaching.public_sample import sha256
from review_c_source_windows import load_json
from run_c_candidate_study import CALIBRATION, metrics

OLD = ROOT / "docs/C/evidence/v060/knee_candidates"
GRID = [i / 1000 for i in range(50, 451, 25)]
ELIGIBLE = {None, "UNRESOLVED_ALIGNMENT_DEVIATION", "BORDERLINE_OR_UNSTABLE_EVIDENCE",
            "EXPERIMENTAL_PROJECTION_DEVIATION"}


def bottom_spacing(points, width, first):
    import numpy as np

    if len(points) < 5:
        return None, None
    hips, ankles = points[:, (23, 24), :], points[:, (27, 28), :]
    # Maximize hip descent relative to the ankle line, independently of
    # knee spacing. Censor this fixed five-frame window if it is not usable.
    height = hips[:, :, 1].mean(axis=1) - ankles[:, :, 1].mean(axis=1)
    if not np.isfinite(height).all():
        return None, None
    index = int(np.argmax(np.convolve(height, np.ones(5) / 5, mode="valid")))
    legs = points[:, 23:29, :]
    valid = (np.isfinite(legs).all(axis=(1, 2)) & (legs[:, :, 3] >= .6).all(axis=1)
             & ((legs[:, :, :2] >= 0) & (legs[:, :, :2] <= 1)).all(axis=(1, 2)))
    ankle_span = np.abs(ankles[:, 0, 0] - ankles[:, 1, 0])
    valid &= ankle_span >= max(5 / width, .02)
    window = slice(index, index + 5)
    if valid.mean() < .75 or not valid[window].all():
        return None, first + index
    knee_span = np.abs(points[window, 25, 0] - points[window, 26, 0])
    return float(np.median(knee_span / ankle_span[window])), first + index


def reference_queries(members, pair):
    """Exclude the reference pair from its own comparison, even in the stress test."""
    ids = {r["rep_id"] for r in pair}
    value = sum(r["bottom_knee_to_ankle_spacing"] for r in pair) / 2 if len(pair) == 2 else None
    query = []
    for row in members:
        if row["rep_id"] in ids:
            continue
        measured = row["bottom_knee_to_ankle_spacing"]
        shortfall = 1 - measured / value if measured is not None and value and value > 0 else None
        query.append(dict(row, shortfall=shortfall))
    return value, query


def observable(row):
    return row["shortfall"] is not None and row["reason"] in ELIGIBLE


def classify(row, threshold):
    if observable(row) and row["shortfall"] >= threshold:
        return "fail"
    return row["baseline"]


def sensitivity(groups, threshold):
    """Retrospectively vary only the two correct references, leaving the threshold fixed."""
    report = []
    for (person, camera), members in sorted(groups.items()):
        if person in CALIBRATION:
            continue
        correct = [r for r in members if r["truth"] == "pass" and r["bottom_knee_to_ankle_spacing"] is not None]
        scores = []
        for pair in combinations(correct, 2):
            _, query = reference_queries(members, pair)
            scores.append(metrics(query, [classify(r, threshold) for r in query]))
        if not scores:
            raise ValueError(f"No confirmed reference pair for {person} camera {camera}")
        report.append({"person": person, "camera": camera, "pairs": len(scores),
                       "query_reps_per_pair": scores[0]["n"], "author_errors": scores[0]["gt_fail"],
                       "ranges": {key: [min(s[key] for s in scores), max(s[key] for s in scores)]
                                  for key in ("tp", "fp", "fn_pass", "unknown")}})
    return report


def compare(out):
    import numpy as np

    prior = load_json(OLD.parent / "evidence_sha256.json")["files"]
    for path in (OLD / "sources.json", OLD / "features.json"):
        if sha256(path) != prior[path.relative_to(ROOT).as_posix()]:
            raise ValueError("The previous study inputs have changed")
    sources = {r["pose_file"]: r for r in load_json(OLD / "sources.json")}
    labels = ROOT / "data/public/rehab26/Segmentation.csv"
    labels_digest = sha256(labels)
    if {r["labels_sha256"] for r in sources.values()} != {labels_digest}:
        raise ValueError("The author's repetition annotations have changed")
    with labels.open(encoding="utf-8-sig", newline="") as handle:
        authors = {(r["person"], r["person_orientation"], int(r["first_frame"]), int(r["last_frame"])): r
                   for r in csv.DictReader(handle, delimiter=";") if r["exercise_id"] == "6"}
    arrays = {}
    rows = []
    groups = defaultdict(list)
    for old in load_json(OLD / "features.json"):
        row = {k: old[k] for k in ("person", "camera", "rep_id", "first", "last", "truth", "baseline", "reason")}
        annotation = authors[row["person"], {1: "0", 3: "90"}[row["camera"]], row["first"], row["last"]]
        errors = {s.strip() for s in (annotation["error_description"] + "," + annotation["additional_errors"]).split(",") if s.strip()}
        if row["truth"] == "fail":
            matched = "ERR_KNEES_INSIDE" in errors
        else:
            matched = row["truth"] == "pass" and annotation["correctness_score"] == "1" and not errors
        if not matched:
            raise ValueError(f"Source label mismatch for {row['rep_id']}")
        name = f"ex6_{row['person']}_cam{row['camera']}_2d.npy"
        descriptor = sources[name]
        if name not in arrays:
            path = ROOT / "data/public/rehab26/poses/mediapipe/ex6" / name
            if sha256(path) != descriptor["pose_sha256"] or descriptor["coordinate_mode"] != "normalized":
                raise ValueError("Unexpected pose source or coordinates")
            arrays[name] = np.load(path, allow_pickle=False, mmap_mode="r")
        points = arrays[name][row["first"]:row["last"] + 1]
        ratio, start = bottom_spacing(points, descriptor["dimensions"]["width"], row["first"])
        row.update(bottom_knee_to_ankle_spacing=ratio, window_start_frame=start)
        groups[(row["person"], row["camera"])].append(row)
        rows.append(row)
    references = []
    query = []
    for (person, camera), members in sorted(groups.items()):
        correct = sorted((r for r in members if r["truth"] == "pass" and r["bottom_knee_to_ankle_spacing"] is not None),
                         key=lambda r: r["first"])
        selected = correct[:2]
        value, group_query = reference_queries(members, selected)
        references.append({"person": person, "camera": camera, "reference_rep_ids": [r["rep_id"] for r in selected],
                           "reference_spacing": value})
        if selected and any(r["first"] <= selected[-1]["last"] for r in group_query):
            raise ValueError("The primary comparison requires both reference repetitions before every query")
        query.extend(group_query)
    train = [r for r in query if r["person"] in CALIBRATION]
    held = [r for r in query if r["person"] not in CALIBRATION]

    usable_train = [r for r in train if observable(r)]
    if {r["truth"] for r in usable_train} != {"pass", "fail"}:
        raise ValueError("Need observable correct and erroneous calibration repetitions")
    trials = []
    for threshold in GRID:
        predictions = ["unknown" if not observable(r) else "fail" if r["shortfall"] >= threshold else "pass"
                       for r in train]
        margin = min(abs(r["shortfall"] - threshold) for r in usable_train)
        trials.append({"threshold": threshold, "margin": margin, **metrics(train, predictions)})
    # Tie-break by distance to the closest calibration observation, then the
    # more conservative cut. The comparison people never select the threshold.
    best = max(trials, key=lambda item: (-item["fp"], item["tp"], item["margin"], item["threshold"]))
    for row in query:
        row["candidate"] = classify(row, best["threshold"])

    def comparison(items):
        return {key: metrics(items, [r[key] for r in items]) for key in ("baseline", "candidate")}

    out.mkdir(parents=True, exist_ok=False)
    write_json(out / "personal_knee.json", {
        "status": "post-hoc candidate, exposed people, matched reference labels required",
        "source_rows": len(rows), "author_csv_sha256": labels_digest,
        "calibration_people": list(CALIBRATION), "grid": trials,
        "selected_threshold": best["threshold"], "selection": "cue alone: fewest calibration false fails, most detected failures, largest margin, higher threshold",
        "references": references, "calibration": comparison(train), "reused_comparison": comparison(held),
        "by_comparison_person": {p: comparison([r for r in held if r["person"] == p]) for p in sorted({r["person"] for r in held})},
        "reference_pair_sensitivity": sensitivity(groups, best["threshold"]),
        "sensitivity_scope": "Retrospective reuse: each possible correct reference pair within a comparison block. Exclude its two members from that run. Pairs share queries and may use later references.",
        "query_rows": query, "asset": "offline research with author rep intervals and two confirmed correct references per camera/person",
    })


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    compare(parser.parse_args().out)
