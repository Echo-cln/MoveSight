"""Audit a pinned annotation-only release; never infer video identity or rep GT.

Optional research dependency: pyarrow. No runtime or main-project dependencies
are changed. Downloading the 179,533-byte annotation file requires an explicit
flag; this script never downloads source videos or accepts provider agreements.
"""
import argparse
import collections
import csv
import hashlib
import json
from pathlib import Path
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
REVISION = "97d3fd21ae5044ddfdf3278efa7a35a5e938eb4e"
SHA256 = "26fe661c5054dc64d9bb3b7ec267fc533ed3952907b8ffa763339b8328db461f"
SIZE = 179533
SOURCE = "https://huggingface.co/datasets/Kelly0510/FitAQA"
URL = (f"{SOURCE}/resolve/{REVISION}/"
       "data/multiple_choice/test-00000-of-00001.parquet")
ASPECTS = {
    "Insufficient Range of Motion": ("pushup_range", "clip_range_not_rep_gt"),
    "Excessive Hip Flexion": ("pushup_trunk_control", "hip_flexion_only_not_all_trunk_errors"),
}
SOURCE_LIMITS = {
    "QEVD-FIT-300k": {
        "reason": "source_media_not_acquired_under_provider_terms",
        "url": "https://www.qualcomm.com/developer/software/qevd-dataset/downloads",
    },
    "EgoExo-Fitness": {
        "reason": "provider_account_access_required",
        "url": "https://huggingface.co/datasets/Lymann/EgoExo-Fitness",
    },
    "UCF101": {
        "reason": "unhashed_frame_directory_without_exact_source_clip_mapping",
        "url": f"{SOURCE}/blob/{REVISION}/README.md#video-sources-and-preprocessing",
    },
}


def audit(path):
    raw = path.read_bytes()
    if len(raw) != SIZE or hashlib.sha256(raw).hexdigest() != SHA256:
        raise ValueError("Annotation file does not match the pinned author release")
    try:
        import pyarrow.parquet as pq
    except ImportError as exc:
        raise RuntimeError("This optional metadata audit requires pyarrow") from exc
    rows = pq.read_table(path).to_pylist()
    selected = [r for r in rows if r["action_name"] == "Push-up"
                and r["task"] == "judgement"]
    ids = set()
    candidates = []
    for row in selected:
        key = row["question_id"]
        if key in ids:
            raise ValueError(f"Duplicate question ID: {key}")
        ids.add(key)
        labels = [option["label"] for option in row["options"]]
        if (len(set(labels)) != len(labels) or row["gold"] not in labels
                or row["correct_form_option"] not in labels):
            raise ValueError(f"Invalid answer-option mapping: {key}")
        if row["dataset"] not in SOURCE_LIMITS:
            raise ValueError(f"Unreviewed source: {row['dataset']}")
        # form_error names an assessed dimension, not a positive error label.
        errors = row["form_error"]
        if len(errors) != 1 or errors[0] not in ASPECTS:
            continue
        check, scope = ASPECTS[errors[0]]
        candidates.append({
            "question_id": key,
            "dataset": row["dataset"],
            "video_name": row["video_name"],
            "video_sha256": row["video_sha256"] or "",
            "candidate_check_id": check,
            "author_error_present": int(row["gold"] != row["correct_form_option"]),
            "label_scope": scope,
            "source_blocker": SOURCE_LIMITS[row["dataset"]]["reason"],
            "accepted_as_per_rep_gt": False,
        })
    candidates.sort(key=lambda row: row["question_id"])
    counts = collections.Counter(row["dataset"] for row in selected)
    report = {
        "source": SOURCE, "revision": REVISION,
        "annotation_url": URL, "annotation_sha256": SHA256,
        "annotation_bytes": SIZE, "annotation_license": "Apache-2.0",
        "annotation_rows": len(rows), "exact_pushup_judgement_rows": len(selected),
        "counts_by_source": dict(sorted(counts.items())),
        "candidate_rows": len(candidates),
        "candidate_counts": {
            source: {
                "rows": sum(r["dataset"] == source for r in candidates),
                "author_error_rows": sum(r["author_error_present"]
                                         for r in candidates if r["dataset"] == source),
            } for source in sorted(counts)
        },
        "source_access_checked_on": "2026-11-11",
        "source_limits": SOURCE_LIMITS,
        "label_rule": "gold != correct_form_option; form_error alone is not a positive label",
        "excluded_exercises": ["Knee Push-up"],
        "runnable_quality_benchmark_rows": 0,
        "videos_downloaded": 0,
        "rep_boundaries_available": False,
        "metrics_computed": False,
        "next_steps": [
            "Obtain authorized source media and match file-backed SHA-256 exactly.",
            "Obtain the exact UCF101 directory-to-original-clip mapping before using its labels.",
            "Retain clip-level label scope; never copy a clip label to every repetition.",
            "Review label/check equivalence, both classes, viewpoints and observation confidence.",
            "Freeze the evaluation plan before pose inference; keep these labels out of tuning.",
        ],
    }
    return report, candidates


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path,
                        default=ROOT / "data/public/fitaqa/multiple_choice.parquet")
    parser.add_argument("--download-annotations", action="store_true")
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    if args.out.exists():
        raise ValueError("Output already exists; choose a new directory")
    if not args.input.exists() and args.download_annotations:
        with urllib.request.urlopen(URL, timeout=30) as response:
            raw = response.read(SIZE + 1)
        if len(raw) != SIZE or hashlib.sha256(raw).hexdigest() != SHA256:
            raise ValueError("Downloaded annotation size/hash mismatch")
        args.input.parent.mkdir(parents=True, exist_ok=True)
        with args.input.open("xb") as target:
            target.write(raw)
    report, candidates = audit(args.input)
    args.out.mkdir(parents=True)
    (args.out / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    fields = ["question_id", "dataset", "video_name", "video_sha256",
              "candidate_check_id", "author_error_present", "label_scope",
              "source_blocker", "accepted_as_per_rep_gt"]
    with (args.out / "candidate_manifest.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(candidates)
    print(json.dumps({key: report[key] for key in (
        "annotation_bytes", "exact_pushup_judgement_rows", "candidate_rows",
        "candidate_counts", "runnable_quality_benchmark_rows", "videos_downloaded")}))


if __name__ == "__main__":
    main()
