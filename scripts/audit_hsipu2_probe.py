"""Inspect two locked author pose windows without inventing missing metadata."""
import argparse
import csv
import hashlib
import io
import json
import math
from pathlib import Path
import re
import zipfile
from fetch_zip_members import RemoteZip

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/public/hsipu2"
LOCK = ROOT / "configs/c_hsipu2_probe_lock.json"


def verify_or_fetch(download=False):
    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    missing = []
    for record in lock["files"]:
        path = (DATA / record["path"]).resolve()
        path.relative_to(DATA.resolve())
        if not path.exists():
            missing.append(record)
            continue
        raw = path.read_bytes()
        if len(raw) != record["bytes"] or hashlib.sha256(raw).hexdigest() != record["sha256"]:
            raise ValueError("Existing source member changed: " + record["path"])
    network_bytes = 0
    if missing:
        if not download:
            raise FileNotFoundError("Missing locked HSiPu2 probe; use --download-probe explicitly")
        if sum(record["bytes"] for record in missing) > 25_000:
            raise ValueError("Probe extraction exceeds its 25 KB cap")
        with RemoteZip(lock["source_url"], max_transfer_bytes=2_000_000,
                       expected_archive_bytes=lock["archive_bytes"]) as remote:
            with zipfile.ZipFile(remote) as archive:
                for record in missing:
                    info = archive.getinfo(record["path"])
                    if info.file_size != record["bytes"]:
                        raise ValueError("Remote member size changed")
                    raw = archive.read(info)  # ZIP CRC verification happens here.
                    if hashlib.sha256(raw).hexdigest() != record["sha256"]:
                        raise ValueError("Remote member SHA-256 changed")
                    path = (DATA / record["path"]).resolve()
                    path.relative_to(DATA.resolve())
                    path.parent.mkdir(parents=True, exist_ok=True)
                    with path.open("xb") as output:
                        output.write(raw)
            network_bytes = remote.transferred_bytes
    pose_files = [record for record in lock["files"] if record["path"].endswith(".csv")]
    return {"verified": True, "raw_pose_bytes": sum(r["bytes"] for r in pose_files),
            "raw_pose_files": len(pose_files), "network_bytes_this_run": network_bytes,
            "source_files": len(lock["files"]), "source_bytes": sum(r["bytes"] for r in lock["files"])}


def describe_csv(path):
    def suffix(name, index):
        return name if index == 0 else f"{name}.{index}"
    fields = [""] + [key for i in range(17)
                     for key in (f"body-{i}", suffix("x", i), suffix("y", i), suffix("score", i))]
    reader = csv.DictReader(io.StringIO(path.read_text(encoding="utf-8"), newline=""))
    if reader.fieldnames != fields:
        raise ValueError("Unexpected source CSV layout")
    frames, scores, xs, ys = [], [], [], []
    for row in reader:
        if None in row or any(value is None for value in row.values()):
            raise ValueError("Malformed source row")
        match = re.fullmatch(r"(.+)-(\d+)", row[""])
        if not match:
            raise ValueError("Unrecognized source frame identifier")
        frames.append((match[1], int(match[2])))
        for i in range(17):
            if float(row[f"body-{i}"]) != i:
                raise ValueError("Unexpected numeric body identifier")
            x, y, score = [float(row[suffix(key, i)]) for key in ("x", "y", "score")]
            if not all(math.isfinite(v) and 0 <= v <= 1 for v in (x, y, score)):
                raise ValueError("Values outside this pinned probe's observed scale")
            xs.append(x); ys.append(y); scores.append(score)
    if len(frames) != 10 or len({prefix for prefix, _ in frames}) != 1:
        raise ValueError("Probe is not one ten-frame source window")
    numbers = [number for _, number in frames]
    if numbers != list(range(numbers[0], numbers[0]+10)):
        raise ValueError("Source frame identifiers are not consecutive")
    return {"path": path.relative_to(DATA).as_posix(), "rows": len(frames),
            "numeric_joint_ids": list(range(17)), "source_clip_identifier": frames[0][0],
            "source_frame_numbers": numbers, "x_observed_range": [min(xs), max(xs)],
            "y_observed_range": [min(ys), max(ys)], "score_observed_range": [min(scores), max(scores)],
            "zero_score_points": sum(score == 0 for score in scores), "point_records": len(scores),
            "author_window_label": "not_standard" if "not_standard" in path.parts else "standard",
            "view_from_author_readme": "side", "participant_identity_inferred": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download-probe", action="store_true")
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    if args.out.exists():
        raise ValueError("Choose a new output directory")
    data = verify_or_fetch(args.download_probe)
    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    windows = [describe_csv(DATA / r["path"]) for r in lock["files"] if r["path"].endswith(".csv")]
    report = {
        "source": lock["source"], "revision": lock["revision"], "data_verification": data,
        "windows": windows, "canonical_C_evaluation_run": False, "quality_metrics_computed": False,
        "scope": "Two small format probes, not an independent participant evaluation",
        "required_metadata_not_established": [
            "Numeric joint IDs mapped to anatomical names; do not assume COCO-17 or MediaPipe.",
            "Coordinate normalization and source/crop aspect ratio for metric angles.",
            "Frame rate or original media timestamps; frame numbers are not milliseconds.",
            "Per-repetition boundaries and B phases; a ten-frame window is not a complete rep.",
            "Participant grouping for an independent split; clip prefixes are not proven person IDs.",
            "Check-specific labels; standard/not_standard is overall window-level annotation.",
        ],
        "confidence_note": "Author scores are retained, not relabelled as calibrated MediaPipe visibility/presence.",
    }
    args.out.mkdir(parents=True)
    (args.out / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"windows": len(windows), "frames": sum(w["rows"] for w in windows),
                      "raw_pose_bytes": data["raw_pose_bytes"], "quality_metrics_computed": False}))


if __name__ == "__main__":
    main()
