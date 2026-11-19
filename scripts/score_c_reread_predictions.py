"""Score the same person-held-out predictions under each blinded floor reading."""

import argparse
import hashlib
import json
from pathlib import Path

from report_c_effectiveness import BASE, read, summarize
from score_c_floor_reader import CLIPS, LABELS, compare, read_review


def binary(label, normal):
    if label == "unknown":
        return "unknown"
    return "pass" if label == normal else "fail"


def evaluate(sheet, predictions):
    first_read = read(LABELS)["clips"]
    second_read = compare(read_review(sheet))
    eligible = [r for r in read(predictions)["rows"] if r["cohort"] == "mendeley"]
    keys = {(r["source"], r["first"], r["last"]): r for r in eligible}
    if len(keys) != len(eligible):
        raise ValueError("Duplicated clip and source interval")
    trials = []
    for clip_id, rated in zip(CLIPS, second_read["rows"], strict=True):
        entry = first_read[clip_id]
        (rep,) = entry["reps"]
        row = keys[entry["source_sha256"], rep["first"], rep["last"]]
        if row["clip"] != clip_id or [row["range"], row["trunk"]] != [
            rep["range"],
            rep["trunk"],
        ]:
            raise ValueError("Frozen ratings do not match the prediction interval")
        trial = {
            "id": rated["id"],
            "clip": clip_id,
            "group": row["group"],
            "source_sha256": row["source"],
            "first": row["first"],
            "last": row["last"],
            "time_ms": row["time_ms"],
        }
        for j, (task, normal) in enumerate(
            (("range", "pass"), ("trunk", "straight")), 1
        ):
            a = row[task]
            b = "unknown"
            if rated["state"] == "rated" and rated["second"][0] == "palms_toes_floor":
                b = rated["second"][j]
            trial[task] = {
                "first_read": binary(a, normal),
                "second_read": binary(b, normal),
                "matching_readings": binary(a, normal) if a == b else "unknown",
                "prediction": row[task + "_final"],
            }
        trials.append(trial)
    measures = {}
    full_cohort = {}
    reviewed = {(t["source_sha256"], t["first"], t["last"]): t for t in trials}
    for task in ("range", "trunk"):
        measures[task] = {
            ref: summarize(
                [
                    (
                        t[task][ref],
                        t[task]["prediction"],
                        (t["time_ms"][1] - t["time_ms"][0]) / 1000,
                        t["group"],
                    )
                    for t in trials
                ]
            )
            for ref in ("first_read", "second_read", "matching_readings")
        }
        normal = "pass" if task == "range" else "straight"
        full_cohort[task] = {}
        for ref in ("first_read", "second_read", "matching_readings"):
            scored = []
            for row in eligible:
                key = (row["source"], row["first"], row["last"])
                label = (
                    reviewed[key][task][ref]
                    if key in reviewed
                    else binary(row[task], normal)
                )
                duration = (row["time_ms"][1] - row["time_ms"][0]) / 1000
                scored.append((label, row[task + "_final"], duration, row["group"]))
            full_cohort[task][ref] = summarize(scored)
    return {
        "review_sha256": hashlib.sha256(sheet.read_bytes()).hexdigest(),
        "predictions_sha256": hashlib.sha256(predictions.read_bytes()).hexdigest(),
        "scope": "Repeated visual readings of the same ten previously studied repetitions; all predictions frozen before the new ratings. Matching readings require the same subtype. External clinical readers: 0.",
        "metrics": measures,
        "full_cohort_ten_reread_others_original": full_cohort,
        "rows": trials,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--review", type=Path, required=True)
    parser.add_argument(
        "--predictions", type=Path, default=BASE / "effectiveness/floor_supplement.json"
    )
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    report = evaluate(args.review, args.predictions)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(
            report,
            handle,
            ensure_ascii=False,
            sort_keys=True,
            indent=2,
            allow_nan=False,
        )
        handle.write("\n")
    for task, metrics in report["metrics"].items():
        print(
            task,
            {
                k: (
                    v["known_reference"],
                    v["macro_f1"],
                    v["false_positive"],
                    v["rejected_known"],
                )
                for k, v in metrics.items()
            },
        )
