"""Score predeclared near-frontal REHAB26 recordings with the independent spacing cue."""
import argparse
import csv
from collections import Counter, defaultdict
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from movesight.coaching.io import write_json, write_jsonl
from movesight.coaching.knee_spacing import measure_spacing, personal_cue
from movesight.coaching.public_sample import sha256


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def table(rows):
    return {truth: {v: sum(r["truth"] == truth and r["cue"] == v for r in rows)
                    for v in ("trigger", "no_trigger", "unavailable")} for truth in ("pass", "fail")}


def run(out):
    plan = read(ROOT / "configs/c_knee_offset_plan.json")
    evidence = ROOT / "docs/C/evidence/v060"
    source = evidence / "knee_candidates/sources.json"
    if sha256(source) != read(evidence / "evidence_sha256.json")["files"][source.relative_to(ROOT).as_posix()]:
        raise ValueError("Historical source manifest changed")
    descriptors = read(source)
    archive = ROOT / "data/public/rehab26"
    csv_source = archive / "Segmentation.csv"
    if {d["labels_sha256"] for d in descriptors} != {sha256(csv_source)}:
        raise ValueError("Original REHAB26 labels changed")
    with csv_source.open(encoding="utf-8-sig", newline="") as stream:
        segments = [r for r in csv.DictReader(stream, delimiter=";") if r["exercise_id"] == "6"]
    queries, supports = [], []
    for d in descriptors:
        path = archive / "poses/mediapipe/ex6" / d["pose_file"]
        if sha256(path) != d["pose_sha256"] or d["coordinate_mode"] != "normalized":
            raise ValueError(f"Changed source {path.name}")
        _, person, cam, _ = path.stem.split("_")
        camera = int(cam.removeprefix("cam"))
        orientation = plan["groups"][str(camera)]
        width, height = d["dimensions"]["width"], d["dimensions"]["height"]
        arr = np.load(path, allow_pickle=False, mmap_mode="r")
        rows = []
        for seg in segments:
            if seg["person"] != person or int(seg["person_orientation"]) != orientation:
                continue
            errors = {s.strip() for s in (seg["error_description"] + "," + seg["additional_errors"]).split(",") if s.strip()}
            if "ERR_KNEES_INSIDE" in errors:
                truth = "fail"
            elif not errors and seg["correctness_score"] == "1":
                truth = "pass"
            else:
                continue
            first, last = int(seg["first_frame"]), int(seg["last_frame"])
            if not 0 <= first <= last < len(arr):
                raise ValueError("Source frames outside pose recording")
            joints = arr[first:last + 1, [23, 24, 25, 26, 27, 28], :]
            xy = joints[:, :, :2]
            usable = (np.isfinite(joints).all(axis=2) & (joints[:, :, 3] >= .6) & (joints[:, :, 3] <= 1)
                      & ((xy >= 0) & (xy <= 1)).all(axis=2))
            measurement = measure_spacing(xy * [width, height], usable, width, first)
            rows.append(dict(person=person, camera=camera, orientation=orientation, video_id=seg["video_id"],
                             rep=int(seg["repetition_number"]), first=first, last=last, truth=truth, **measurement))
        rows.sort(key=lambda r: r["first"])
        pair = [r for r in rows if r["truth"] == "pass"][:2]
        if len(pair) != 2 or any(r["first"] <= pair[-1]["last"] for r in rows if r not in pair):
            raise ValueError("Two chronological same-camera supports must precede the query set")
        supports.extend(pair)
        for r in rows:
            if r not in pair:
                cue = personal_cue(r, pair)
                queries.append(dict(r, cue=cue["cue"], shortfall=cue["shortfall"], cue_reason=cue["reason"],
                                    reference_first_frames=[p["first"] for p in pair]))
    by_person = defaultdict(list)
    for r in queries:
        by_person[r["person"]].append(r)
    report = {"study": "Post-EC3D, fixed rule, additional nearby body orientations, previously studied people.",
              "subject_disjoint": False, "reference": "REHAB26 ERR_KNEES_INSIDE includes ankle or knee moving inwards.",
              "author_csv_sha256": sha256(csv_source), "references": supports, "query_count": len(queries),
              "counts": table(queries), "by_person": {k: table(v) for k, v in sorted(by_person.items())},
              "unavailable_reasons": dict(Counter(r["cue_reason"] for r in queries if r["cue"] == "unavailable"))}
    out.mkdir(parents=True, exist_ok=False)
    write_json(out / "report.json", report)
    write_jsonl(out / "repetitions.jsonl", queries)
    print(json.dumps({k: report[k] for k in ("query_count", "counts", "unavailable_reasons")}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    run(parser.parse_args().out)
