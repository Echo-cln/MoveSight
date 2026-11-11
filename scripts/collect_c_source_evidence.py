"""Preserve V0.4.2 bounded-source evidence and refresh the evidence hash index."""
import hashlib
import json
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "docs/C/evidence/v042"


def main():
    DEST.mkdir(parents=True, exist_ok=True)
    for source, name in [
        ("outputs/hsipu2_format_audit/report.json", "hsipu2_format_report.json"),
        ("outputs/hsipu2_absolute_range_verification.json", "absolute_range_verification.json"),
        ("outputs/hsipu2_format_probe_plan.json", "format_probe_plan.json"),
        ("data/public/hsipu2/probe_manifest.json", "initial_probe_manifest.json"),
    ]:
        shutil.copyfile(ROOT / source, DEST / name)
    probe = json.loads((DEST / "hsipu2_format_report.json").read_text(encoding="utf-8"))
    npy_files = list((ROOT / "data/public").rglob("*.npy"))
    budget = {
        "raw_pose_bytes": sum(p.stat().st_size for p in npy_files) + probe["data_verification"]["raw_pose_bytes"],
        "npy_files": len(npy_files), "new_pose_csv_files": 2,
        "new_pose_csv_bytes": probe["data_verification"]["raw_pose_bytes"],
        "new_readme_bytes": probe["data_verification"]["source_bytes"]-probe["data_verification"]["raw_pose_bytes"],
        "whole_videos_downloaded": False, "raw_data_included_in_release": False,
        "note": "Local uncompressed pose size; ZIP directory transfer and annotations are reported separately.",
    }
    (DEST / "data_budget.json").write_text(json.dumps(budget, indent=2) + "\n", encoding="utf-8")
    access = {
        "checked_on": "2026-11-11",
        "source": "https://data.mendeley.com/datasets/kgbb3yn47p/3",
        "public_description_read": True,
        "datacite_metadata_read": "https://api.datacite.org/dois/10.17632/kgbb3yn47p.3",
        "file_catalog_attempts": [
            {"url": "https://data.mendeley.com/public-api/datasets/kgbb3yn47p/files?version=3", "http_status": 403},
            {"url": "https://api.data.mendeley.com/datasets/kgbb3yn47p/files?version=3", "http_status": 403},
            {"url": "https://api.data.mendeley.com/datasets/kgbb3yn47p/snapshot?version=3", "http_status": 403},
        ],
        "browser_control_timed_out": True, "browser_file_listing_observed": False,
        "media_downloaded": False,
        "conclusion": "No usable file catalog acquired in this run; not a claim of permanent dataset unavailability.",
    }
    (DEST / "mendeley_access_audit.json").write_text(json.dumps(access, indent=2) + "\n", encoding="utf-8")
    evidence = ROOT / "docs/C/evidence"
    index = {p.relative_to(evidence).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
             for p in sorted(evidence.rglob("*")) if p.is_file() and p.name != "evidence_sha256.json"}
    (evidence / "evidence_sha256.json").write_text(json.dumps(index, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"evidence_files": len(index), "raw_pose_bytes": budget["raw_pose_bytes"]}))


if __name__ == "__main__":
    main()
