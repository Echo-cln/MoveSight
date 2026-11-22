"""Identify the original short clips with explicit hip or lumbar references in cached FitAQA metadata."""

import argparse
from collections import Counter
from pathlib import Path

from study_c_side_pushups import sha256, write_json

PARQUET_SHA = "26fe661c5054dc64d9bb3b7ec267fc533ed3952907b8ffa763339b8328db461f"
CUES = {"Excessive Hip Flexion": "pike", "Excessive Lumbar Extension": "sag"}


def select(records):
    selected = {}
    for r in records:
        if (
            r["action_name"] != "Push-up"
            or len(r["form_error"]) != 1
            or r["form_error"][0] not in CUES
        ):
            continue
        if r["task"] != "perception":
            continue
        key = (r["dataset"], r["video_name"], r["form_error"][0])
        if key in selected:
            raise ValueError("Repeated perception source")
        cue = CUES[r["form_error"][0]]
        observed = r["gold"] != r["correct_form_option"]
        text = {a["label"]: a["text"] for a in r["options"]}[r["gold"]].lower()
        problem = text.rpartition(", but ")[2]
        directions = ("way down" in problem, "way up" in problem)
        phase = {
            (True, True): "descent_and_ascent",
            (True, False): "descent",
            (False, True): "ascent",
        }.get(directions)
        if phase is None and "stay above" in problem:
            phase = "throughout"
        selected[key] = {
            "provider": key[0],
            "original_asset": key[1],
            "sha256": r["video_sha256"],
            "question_id": r["question_id"],
            "dimension": cue,
            "author_cue_present": observed,
            "author_error_phase": phase if observed else None,
            "requires_action_matching": True,
        }
    return [v for _, v in sorted(selected.items())]


def run(parquet, out):
    import pyarrow.parquet as pq

    if sha256(parquet) != PARQUET_SHA:
        raise ValueError("Unexpected FitAQA metadata revision")
    rows = select(pq.read_table(parquet).to_pylist())
    counts = Counter(r["provider"] for r in rows)
    write_json(
        out,
        {
            "parquet_sha256": PARQUET_SHA,
            "providers": dict(sorted(counts.items())),
            "rows": rows,
            "scope": "Author's short-clip answer for one specific cue. Absence of that cue does not establish straight alignment. Verify original media hash, side view, ground support and repetition boundaries on RGB before any form scoring. UCF names here identify a processed group rather than a corresponding original AVI. No author cue is copied to individual repetitions.",
        },
    )
    print(dict(counts))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--parquet", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    if a.out.exists():
        raise FileExistsError(a.out)
    run(a.parquet, a.out)
