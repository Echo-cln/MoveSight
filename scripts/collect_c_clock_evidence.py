"""Collect V0.4.1 regression evidence without overwriting prior measurements."""
import collections
import hashlib
import json
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "docs/C/evidence/v041"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def final_semantics(path):
    result = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        event = json.loads(line)
        if event["stage"] != "final":
            continue
        key = event["rep_id"]
        if key in result:
            raise ValueError("Duplicate final: " + key)
        result[key] = {k: v for k, v in event.items() if k != "meta"}
        # Compare identity/scope/media time too; only generated ID/clock differ.
        result[key]["source"] = {k: v for k, v in event["meta"].items()
                                 if k not in ("event_id", "emitted_mono_ns")}
    return result


def main():
    DEST.mkdir(parents=True, exist_ok=True)
    old_dir = ROOT / "outputs/rule_revision_v04_final/test"
    new_dir = ROOT / "outputs/clock_replay_real_v041"
    old_path, new_path = [p / "quality_events.jsonl" for p in (old_dir, new_dir)]
    old, new = final_semantics(old_path), final_semantics(new_path)
    if not old or old != new:
        raise AssertionError("Real final-event semantics changed")
    report = {
        "previous_module_version": "0.4.0", "current_module_version": "0.4.1",
        "final_events": len(new), "all_final_semantics_equal": True,
        "comparison_ignored_meta_fields": ["event_id", "emitted_mono_ns"],
        "final_counts": dict(sorted(collections.Counter(r["overall"] for r in new.values()).items())),
        "input_stream_sha256": digest(old_dir / "input_stream.jsonl"),
        "previous_quality_events_sha256": digest(old_path),
        "current_quality_events_sha256": digest(new_path),
        "new_independent_test": False,
        "scope": "Replay of the original 73 profile runs; not 73 independent people or new quality labels",
    }
    (DEST / "real_replay_comparison.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    for source, target in [
        ("outputs/clock_preflight_before.txt", "clock_before_fix.txt"),
        ("outputs/fitaqa_source_audit_v041/report.json", "fitaqa/report.json"),
        ("outputs/fitaqa_source_audit_v041/candidate_manifest.csv", "fitaqa/candidate_manifest.csv"),
    ]:
        path = DEST / target
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / source, path)
    evidence = ROOT / "docs/C/evidence"
    manifest = {p.relative_to(evidence).as_posix(): digest(p)
                for p in sorted(evidence.rglob("*"))
                if p.is_file() and p.name != "evidence_sha256.json"}
    (evidence / "evidence_sha256.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"verified_final_events": len(new), "evidence_files": len(manifest)}))


if __name__ == "__main__":
    main()
