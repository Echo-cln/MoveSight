"""Recover usable C labels from locked author annotations, then run them locally.

No downloads, manual-label claims or prediction-derived labels. Unknown source
labels are left blank in a separate audit file, never silently turned into pass
or model abstention. Optional evaluation requires NumPy and existing pose files.
"""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from movesight.coaching.config import load_config
from movesight.coaching.evaluation import evaluate_csv
from movesight.coaching.io import write_json
from movesight.coaching.public_sample import (
    COLUMNS, MAPPING, assess_reps, prepare_recording, sha256, write_csv,
)
from movesight.coaching.registry import definitions

POLICY = "author-label-recovery-v1"
REHAB26_HASHES = {
    "Segmentation.csv": "2b431fca60d0f722f47cb5de5844e5ff26203d6881a1cae4991cf79deb40e1e3",
    "Segmentation.txt": "2dd5061bb7a25b9cc947a227559775970630c37ffb044396cf9a67ff49229b34",
    "Error_types.csv": "62d5ad6239e24e33c418838d3b652c163b273839065589aae736010472d3d404",
}
SQUAT_ERRORS = {
    "ERR_KNEES_INSIDE", "ERR_TORSO_TO_SIDE", "ERR_SHALLOW_SQUAT",
    "ERR_KNEES_FORWARD", "ERR_LIFTED_HEELS",
}
CHECKS = ("squat_depth", "squat_torso_control", "squat_knee_alignment", "squat_symmetry")
PEOPLE = {"Petra": "reused_calibration", "Terka": "reused_calibration",
          "Honza": "reused_test", "Mima": "reused_test", "Vasil": "reused_test"}
PROVENANCE = ("label_origin", "label_status", "source_annotation_sha256", "source_record_number",
              "source_record_sha256", "source_first_frame", "source_last_frame", "source_camera",
              "source_pose_sha256", "source_metadata_sha256", "recovery_policy")


def source_rows(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle, delimiter=";", strict=True)
        if not reader.fieldnames or len(reader.fieldnames) != len(set(reader.fieldnames)):
            raise ValueError("Missing or duplicate source columns")
        result = []
        for number, row in enumerate(reader, 1):
            if None in row or any(value is None for value in row.values()):
                raise ValueError(f"Malformed annotation record {number}")
            result.append((number, row))
        return result


def record_digest(row):
    return hashlib.sha256(json.dumps(row, sort_keys=True, ensure_ascii=False,
                                    separators=(",", ":")).encode()).hexdigest()


def squat_claims(row):
    """Return only exact author-supported check labels; no geometric input."""
    if row["exercise_id"] != "6":
        raise ValueError("This mapping is only for author exercise 6")
    first, last = int(row["first_frame"]), int(row["last_frame"])
    if not 0 <= first <= last:
        raise ValueError("Invalid inclusive source frame interval")
    score = row["correctness_score"]
    errors = {value.strip() for value in
              (row["error_description"] + "," + row["additional_errors"]).split(",") if value.strip()}
    if score not in ("1", "5") or errors - SQUAT_ERRORS:
        raise ValueError("Unrecognized author score or squat error code")
    if (score == "1" and errors) or (score == "5" and not errors):
        raise ValueError("Contradictory author correctness and error labels")
    result = {}
    for check in CHECKS:
        if check not in MAPPING:
            reason = ("AUTHOR_LATERAL_TORSO_LABEL_DIFFERS_FROM_SIDE_RULE" if check == "squat_torso_control"
                      else "NO_MATCHING_SYMMETRY_LABEL")
            result[check] = ("", reason)
        elif MAPPING[check][0] in errors:
            result[check] = ("fail", "EXPLICIT_TARGET_ERROR")
        elif score == "1":
            result[check] = ("pass", "EXPLICIT_AUTHOR_CORRECT_REP")
        else:
            result[check] = ("", "OTHER_ERROR_DOES_NOT_ESTABLISH_TARGET_ABSENCE")
    return result


def camera_eligibility(row, camera, check, frames):
    if camera not in (1, 3) or check not in MAPPING:
        raise ValueError("Unsupported camera or check in frozen source mapping")
    orientation = float(row["person_orientation"])
    if orientation not in (*range(0, 91, 10), 45):
        raise ValueError("Unknown source orientation")
    relative = abs((0 if camera == 1 else 90) - orientation)
    if relative != MAPPING[check][1]:
        return False, "VIEW_OUTSIDE_CURRENT_CHECK", relative
    if not 0 <= int(row["first_frame"]) <= int(row["last_frame"]) < frames:
        return False, "ANNOTATION_OUTSIDE_POSE_FILE", relative
    return True, "READY", relative


def checked_file(path, expected):
    if not path.is_file() or sha256(path) != expected:
        raise ValueError("Source file missing or changed: " + str(path))


def export_table(path, rows, columns=None):
    fields = columns or tuple(dict.fromkeys(key for row in rows for key in row))
    if not fields:
        raise ValueError("Specify a schema for an empty table")
    write_csv(path, rows, fields)


def compile_squat_labels(data, config, out):
    import numpy as np
    root = data / "rehab26"
    for name, expected in REHAB26_HASHES.items():
        checked_file(root / name, expected)
    poses = json.loads((root / "poses/selected_members_manifest.json").read_text(encoding="utf-8"))
    files = {}
    for record in poses["files"]:
        match = re.fullmatch(r"mediapipe/ex6/(ex6_(.+))_cam([13])_2d.npy", record["path"])
        if not match:
            continue
        video, person, camera = match.group(1), match.group(2), int(match.group(3))
        if person not in PEOPLE:
            raise ValueError("New participant needs an explicit evaluation split")
        path = root / "poses" / record["path"]
        checked_file(path, record["sha256"])
        array = np.load(path, allow_pickle=False, mmap_mode="r")
        if array.ndim != 3 or array.shape[1:] != (33, 4):
            raise ValueError("Unexpected author pose layout")
        metadata_path = root / "metadata" / f"{video}_cam{camera}.json"
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        if (Path(metadata["member"]).stem != f"{video}_cam{camera}"
                or metadata["width"] <= 0 or metadata["height"] <= 0):
            raise ValueError("Source dimensions refer to a different recording")
        files[(video, camera)] = {"path": path, "metadata": metadata_path,
                                  "frames": len(array), "sha256": record["sha256"],
                                  "metadata_sha256": sha256(metadata_path)}
    versions = definitions(config)
    ready, catalog, unresolved, camera_rows, seen = [], [], [], [], set()
    for number, row in source_rows(root / "Segmentation.csv"):
        if row["exercise_id"] != "6":
            continue
        if row["person"] not in PEOPLE or row["video_id"] != "ex6_" + row["person"]:
            raise ValueError("Source identity differs from the locked participant set")
        first, last = int(row["first_frame"]), int(row["last_frame"])
        key = (row["video_id"], first, last)
        if key in seen:
            raise ValueError("Duplicate source repetition")
        seen.add(key)
        for check, (verdict, reason) in squat_claims(row).items():
            source = {"dataset": "REHAB26-v1", "source_video_id": row["video_id"],
                      "participant_id": row["person"], "source_record_number": number,
                      "source_record_sha256": record_digest(row), "source_first_frame": first,
                      "source_last_frame": last, "check_id": check, "verdict": verdict,
                      "reason": reason, "source_error_code": row["error_description"],
                      "source_additional_errors": row["additional_errors"],
                      "label_origin": "author", "source_annotation_sha256": REHAB26_HASHES["Segmentation.csv"],
                      "recovery_policy": POLICY}
            if not verdict:
                unresolved.append(source)
                continue
            catalog.append(source)
            for camera in (1, 3):
                entry = files.get((row["video_id"], camera))
                if entry is None:
                    raise ValueError("Missing pose recording for source annotations")
                eligible, gate, relative = camera_eligibility(row, camera, check, entry["frames"])
                camera_rows.append({**source, "source_camera": camera, "relative_view_degrees": relative,
                                    "eligible_for_current_check": eligible, "eligibility_reason": gate})
                if not eligible:
                    continue
                identity = f"rehab-{row['person']}-cam{camera}-{check}-{first}"
                profile = MAPPING[check][2]
                ready.append({**source, "session_id": identity, "set_id": "set-" + identity,
                    "rep_id": identity, "start_ms": round(first * 1000 / 30),
                    "end_ms": round((last + 1) * 1000 / 30), "split": PEOPLE[row["person"]],
                    "annotator": "original_dataset_annotation", "notes": reason,
                    "exercise_id": "squat", "view": "front" if relative == 0 else "author_profile",
                    "profile_id": profile, "check_version": versions[check].check_version,
                    "data_version": "REHAB26-v1", "interval_kind": "rep_boundary",
                    "label_status": "verified_source_mapping", "source_camera": camera,
                    "source_pose_sha256": entry["sha256"], "source_metadata_sha256": entry["metadata_sha256"]})
    export_table(out / "coaching_labels.csv", ready, COLUMNS + PROVENANCE)
    export_table(out / "author_check_catalog.csv", catalog)
    export_table(out / "unresolved_check_labels.csv", unresolved)
    export_table(out / "camera_eligibility.csv", camera_rows)
    return ready, {"author_repetitions": len(seen), "recoverable_check_labels_before_view_filter": len(catalog),
                   "unresolved_check_slots": len(unresolved), "camera_check_rows": len(camera_rows),
                   "ready_check_rows": len(ready), "ready_unique_source_repetitions": len({
                       (r["source_video_id"], r["source_first_frame"], r["source_last_frame"]) for r in ready}),
                   "pose_sources": [{"video_id": k[0], "camera": k[1], "frames": v["frames"],
                                     "sha256": v["sha256"], "metadata_sha256": v["metadata_sha256"]}
                                    for k, v in sorted(files.items())]}


def compile_incline_labels(data, out):
    import numpy as np
    root = data / "rehab24"
    lock = json.loads((ROOT / "configs/c_rehab24_data_lock.json").read_text(encoding="utf-8"))
    plan = json.loads((ROOT / "configs/c_rehab24_audit_plan.json").read_text(encoding="utf-8"))
    label_hash = next(r["sha256"] for r in lock["metadata"] if r["path"] == "Segmentation.csv")
    checked_file(root / "Segmentation.csv", label_hash)
    files = {Path(r["path"]).stem.split("-")[0]: r for r in lock["poses"]["files"]}
    if set(files) != set(plan["recordings"]):
        raise ValueError("Pose files differ from the locked recording plan")
    frames = {}
    for video, record in files.items():
        path = root / "poses" / record["path"]
        checked_file(path, record["sha256"])
        array = np.load(path, allow_pickle=False, mmap_mode="r")
        if array.ndim != 3 or array.shape[1:] != (26, 2):
            raise ValueError("Unexpected author incline pose layout")
        frames[video] = len(array)
    labels = []
    for number, row in source_rows(root / "Segmentation.csv"):
        video = row["video_id"]
        if video not in plan["recordings"]:
            continue
        verdict = incline_claim(row, frames[video])
        first, last = int(row["first_frame"]), int(row["last_frame"])
        labels.append({"session_id": video, "set_id": video, "rep_id": video + "-" + row["repetition_number"],
            "check_id": "projection_screening_research", "verdict": verdict,
            "start_ms": round(first * 1000 / 30), "end_ms": round((last + 1) * 1000 / 30),
            "participant_id": row["person_id"], "split": "reused_projection_audit",
            "annotator": "original_dataset_annotation", "notes": "Overall incline push-up only; no per-check or floor-push-up truth",
            "exercise_id": "incline_pushup", "view": "author_profile", "profile_id": "rehab24_geometry_audit_v1",
            "check_version": "1.0.0", "source_video_id": video, "data_version": "REHAB24-6-v1",
            "interval_kind": "rep_boundary", "label_origin": "author", "label_status": "overall_only",
            "source_annotation_sha256": label_hash, "source_record_number": number,
            "source_record_sha256": record_digest(row), "source_first_frame": first, "source_last_frame": last,
            "source_camera": 17, "source_pose_sha256": files[video]["sha256"], "recovery_policy": POLICY})
    if {row["source_video_id"] for row in labels} != set(plan["recordings"]):
        raise ValueError("Missing annotations for a locked recording")
    _truth_map(labels)
    export_table(out / "incline_overall_labels.csv", labels, COLUMNS + PROVENANCE)
    return labels


def incline_claim(row, frames):
    """Validate a paired author repetition; return only its overall verdict."""
    if (row["exercise_id"] != "3" or row["mocap_erroneous"] != "0"
            or row["cam17_orientation"] != "profile" or row["correctness"] not in ("0", "1")):
        raise ValueError("Author record does not match the locked incline-push-up plan")
    if not 0 <= int(row["first_frame"]) <= int(row["last_frame"]) < frames:
        raise ValueError("Incline source annotation outside the pose recording")
    return "pass" if row["correctness"] == "1" else "fail"


def _truth_map(rows):
    result = {}
    for row in rows:
        key = tuple(row[k] for k in ("session_id", "set_id", "rep_id", "check_id"))
        if key in result:
            raise ValueError("Duplicate recovered label identity")
        result[key] = (row["verdict"], int(row["start_ms"]), int(row["end_ms"]))
    return result


def evaluate_recovered(data, out, config, labels):
    result = {}
    for split in ("reused_calibration", "reused_test"):
        expected = [row for row in labels if row["split"] == split]
        expected_map = _truth_map(expected)
        reps, sources = [], []
        for person in (p for p, value in PEOPLE.items() if value == split):
            for camera in (1, 3):
                name = f"ex6_{person}_cam{camera}"
                prepared, provenance = prepare_recording(data / f"rehab26/poses/mediapipe/ex6/{name}_2d.npy",
                    data / "rehab26/Segmentation.csv", data / f"rehab26/metadata/{name}.json", split=split)
                reps.extend(prepared); sources.append(provenance)
        if {r.identity for r in reps} != {r["rep_id"] for r in expected}:
            raise ValueError("Pose preparation does not match the independent label compiler")
        target = out / "evaluation" / split
        assess_reps(reps, config, target, provenance=sources, export_trace=False)
        with (target / "labels.csv").open(encoding="utf-8-sig", newline="") as handle:
            if _truth_map(csv.DictReader(handle)) != expected_map:
                raise ValueError("Legacy adapter truth differs from recovered author truth")
        export_table(target / "recovered_labels.csv", expected, COLUMNS + PROVENANCE)
        metrics = evaluate_csv(target / "predictions.csv", target / "recovered_labels.csv", target / "recovered_evaluation")
        result[split] = metrics["by_check"]
        print(f"Evaluated {split}: {len(expected)} recovered labels", flush=True)
    from movesight.coaching.projection_audit import run_projection_audit
    target = out / "evaluation/incline_projection"
    run_projection_audit(data / "rehab24", ROOT / "configs/c_rehab24_audit_plan.json", target)
    metrics = evaluate_csv(target / "predictions.csv", out / "incline_overall_labels.csv", target / "recovered_evaluation")
    result["incline_overall_projection_only"] = metrics["overall"]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, default=ROOT / "data/public")
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--evaluate", action="store_true")
    args = parser.parse_args()
    if args.out.exists():
        raise ValueError("Choose a fresh label recovery directory")
    config_path = ROOT / "docs/C/evidence/research/selected_config.json"
    config = load_config(config_path)
    args.out.mkdir(parents=True)
    write_json(args.out / "recovery_plan.json", {
        "policy": POLICY, "label_inputs": "Only locked author annotations; no predictions or synthetic truth",
        "recovery_script_sha256": sha256(Path(__file__)),
        "frozen_config_sha256": sha256(config_path), "thresholds_refitted": False,
        "splits": PEOPLE, "new_independent_test": False,
        "unresolved_verdict": "Empty and excluded from scoring, not unknown or pass",
        "scope": "Exact squat checks and separate overall inclined-push-up research; no source videos downloaded"})
    ready, report = compile_squat_labels(args.data_root, config, args.out)
    _truth_map(ready)
    incline = compile_incline_labels(args.data_root, args.out)
    report.update({"policy": POLICY, "label_origin": "author", "new_manual_labels": 0,
                   "prediction_derived_labels": 0, "new_download_bytes": 0,
                   "incline_overall_labels": len(incline), "new_independent_test": False,
                   "per_check_labels_recovered": sorted({r["check_id"] for r in ready}),
                   "still_missing": ["squat_torso_control", "squat_symmetry", "pushup_range", "pushup_trunk_control"],
                   "label_integrity": "Source hashes and row hashes retained; missing/contradictory truth never inferred"})
    write_json(args.out / "report.json", report)
    if args.evaluate:
        report["evaluation"] = evaluate_recovered(args.data_root, args.out, config, ready)
        write_json(args.out / "report.json", report)
    files = {p.relative_to(args.out).as_posix(): sha256(p) for p in sorted(args.out.rglob("*")) if p.is_file()}
    write_json(args.out / "label_bundle_sha256.json", files)
    print(json.dumps({k: report[k] for k in (
        "author_repetitions", "recoverable_check_labels_before_view_filter", "ready_check_rows",
        "incline_overall_labels", "new_manual_labels", "new_download_bytes", "still_missing")}))


if __name__ == "__main__":
    main()
