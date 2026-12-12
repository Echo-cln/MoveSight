"""Exercise the actual comparison pipeline using labelled analytic cycles."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from movesight.handoff.catalog import list_actions, load_action
from movesight.handoff.fixtures42 import make_trace, occlude_target
from movesight.handoff.io import write_json
from movesight.handoff.pipeline import compare
from movesight.handoff.trace import VIEWS


def check_stages(action, reference):
    """No known boundaries or generator metadata are passed to the detector."""
    from movesight.handoff.stages import detect_stages

    raw = dict(reference, phases=[], source={"kind": "synthetic"})
    detection = detect_stages(action, raw)
    cycles = detection["cycles"]
    expected = reference["phases"]
    observed = cycles[0]["phases"] if len(cycles) == 1 else []
    same_order = [p["id"] for p in expected] == [p["id"] for p in observed]
    errors = []
    if same_order:
        for known, found in zip(expected, observed):
            errors.extend(abs(found[key] - known[key]) for key in ("start_frame", "end_frame"))
    # Compare against a manually labelled reference to catch missing target coverage.
    result = compare(action, dict(raw, phases=observed), reference)
    return {
        "cycle_count": len(cycles),
        "reason_codes": detection.get("reason_codes", []),
        "same_order": same_order,
        "max_boundary_error_frames": max(errors, default=None),
        "comparison_status": result["status"],
        "passed": same_order and result["status"] == "compared",
    }


def check_action(action, *, auto=False, examples=None):
    aid = action["action_id"]
    reference = make_trace(aid)
    deviation = make_trace(aid, deviation=True)
    missing = occlude_target(action, reference)
    wrong_view = next(v for v in sorted(VIEWS) if v not in action["camera"]["allowed"])
    same = compare(action, reference, reference)
    changed = compare(action, deviation, reference)
    incomplete = compare(action, missing, reference)
    camera = compare(action, dict(reference, view=wrong_view), reference)
    variant = compare(action, dict(reference, variant_id="another_variant"), reference)
    short = compare(action, dict(reference, phases=reference["phases"][:-1]), reference)
    checks = {
        "identical": same["provisional_score"] == 100 and same["score"] is None,
        "deviation": changed["provisional_score"] is not None
                     and changed["provisional_score"] < 100 and bool(changed["differences"]),
        "missing_point": incomplete["provisional_score"] is None
                         and "INCOMPLETE_CORE_EVIDENCE" in incomplete["reason_codes"],
        "wrong_view": camera["provisional_score"] is None and "VIEW_NOT_SUPPORTED" in camera["reason_codes"],
        "wrong_variant": variant["provisional_score"] is None and "VARIANT_MISMATCH" in variant["reason_codes"],
        "missing_phase": short["provisional_score"] is None
                         and "PHASES_INCOMPLETE_OR_OUT_OF_ORDER" in short["reason_codes"],
    }
    details = {
        "action_id": aid, "name_zh": action["name_zh"], "checks": checks,
        "identical_provisional": same["provisional_score"], "deviation_provisional": changed["provisional_score"],
        "missing_provisional": incomplete["provisional_score"],
        "missing_frame": missing["source"]["occluded_frame"], "missing_point": missing["source"]["occluded_point"],
        "deviation_example": changed["differences"][:1],
    }
    if auto:
        details["automatic"] = check_stages(action, reference)
        checks["automatic"] = details["automatic"]["passed"]
    if examples:
        directory = examples / aid
        directory.mkdir()
        for name, trace in (("reference", reference), ("user_deviation", deviation), ("user_missing", missing)):
            write_json(directory / (name + ".trace.json"), trace)
    details["passed"] = all(checks.values())
    return details


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--action", help="Exercise one ID, default all 42")
    parser.add_argument("--auto", action="store_true", help="Also check automatic detection against constructed boundaries")
    parser.add_argument("--examples", type=Path, help="New directory for generated traces")
    parser.add_argument("--out", type=Path, help="New verification JSON file, default stdout")
    args = parser.parse_args()
    actions = [load_action(args.action)] if args.action else list_actions()
    if args.out and args.out.exists():
        parser.error(f"Refusing to overwrite {args.out}")
    if args.examples:
        args.examples.mkdir(parents=True, exist_ok=False)
    rows = [check_action(action, auto=args.auto, examples=args.examples) for action in actions]
    failed = [r["action_id"] for r in rows if not r["passed"]]
    summary = {
        "evidence": "analytic_synthetic_cycles_only", "real_video_accuracy": None,
        "action_count": len(rows), "passed_count": len(rows) - len(failed), "failed": failed,
        "passed_per_case": {case: sum(r["checks"][case] for r in rows) for case in rows[0]["checks"]},
        "all_passed": not failed and len(rows) == (1 if args.action else 42),
    }
    if args.out:
        write_json(args.out, dict(summary, actions=rows))
    else:
        summary["actions"] = rows
    print(json.dumps(summary, ensure_ascii=False, indent=2, allow_nan=False))
    return 0 if summary["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
