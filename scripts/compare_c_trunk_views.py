"""Compare the C trunk-view gate on cached floor frames and released incline projections."""
import argparse
from collections import Counter
import csv
import gzip
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from movesight.coaching.config import load_config
from movesight.coaching.demo import execute_stream
from movesight.coaching.io import write_json, write_jsonl
from movesight.coaching.projection_audit import _decision, assess_projection
from movesight.coaching.public_sample import sha256

EVIDENCE = ROOT / "docs/C/evidence"
REHAB = ROOT / "data/public/rehab24"
MATCHED = ROOT / "data/public/rehab24_target_3d"
CAM18_SHA = "2ed878ac0f8ca1df80bf63de01ab5beca6f55f64a7c54df9bf2f8ecff1e8d94f"
PORTABLE_FLOOR = EVIDENCE / "v070/floor_c_inputs.jsonl.gz"
FLOOR_PAYLOAD_SHA = "b1897eac5e079bb31bab43dae61895e849b58d7941d08d0a70f2a1f1718fb2fc"
CHECKS = {"pushup_range": "range", "pushup_trunk_control": "trunk"}


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def verify(path, digest):
    if sha256(path) != digest:
        raise ValueError(f"Changed evidence or source {path.name}")
    return path


def consensus(votes):
    values = set(votes)
    return next(iter(values)) if len(values) == 1 else "unknown"


def projection(frames, first, settings):
    result = assess_projection(frames, first, settings)
    checks = {}
    for check in CHECKS.values():
        sides = {name: item["checks"][check] for name, item in result["sides"].items()}
        checks[check] = {"verdict": consensus(x["verdict"] for x in sides.values()), "sides": sides}
    return checks


def floor_fixture_bytes(source):
    """Keep only C's required joints, timestamps and repetition state from the locked stream."""
    prior = read(EVIDENCE / "20261118/floor_replay.json")
    rows = []
    for line in verify(source, prior["paired_jsonl_sha256_this_run"]).read_text(encoding="utf8").splitlines():
        row = json.loads(line)
        if row["kind"] == "header":
            row = {k: row[k] for k in ("kind", "schema_version", "synthetic", "coaching_config", "session_config_hash", "id_prefix")}
        elif row["kind"] == "frame":
            row.pop("original_captured_mono_ns", None)
            pose = row["pose"]
            if pose["view"] != "right_side":
                raise ValueError("Subset only applies to this fixed right-side declaration")
            pose["landmarks"] = [dict(p, z=0.0) if i in (11, 12, 14, 16, 24, 28) and p is not None else None
                                 for i, p in enumerate(pose["landmarks"])]
        rows.append(json.dumps(row, sort_keys=True, separators=(",", ":"), allow_nan=False))
    return ("\n".join(rows) + "\n").encode("utf8")


def floor_scores(path, configs):
    prior = read(EVIDENCE / "20261118/floor_replay.json")
    labels = read(verify(EVIDENCE / "20261118/floor_labels.json", prior["labels_sha256"]))
    if path.suffix == ".gz":
        with gzip.open(path, "rb") as source:
            raw = source.read(484144)
        if hashlib.sha256(raw).hexdigest() != FLOOR_PAYLOAD_SHA:
            raise ValueError("Reduced C floor input differs from the verified fixture")
    else:
        raw = verify(path, prior["paired_jsonl_sha256_this_run"]).read_bytes()
    stream = [json.loads(line) for line in raw.splitlines()]
    if any(r["kind"] == "ack" for r in stream):
        raise ValueError("Floor comparison requires the cached stream without deliveries")
    scores = {}
    for variant, config in configs.items():
        rows = []
        for row in stream:
            if row["kind"] == "header":
                row = dict(row, coaching_config=config.to_dict(), session_config_hash=config.digest())
            elif row["kind"] == "context":
                row = dict(row, context=dict(row["context"], config_hash=config.digest()))
            rows.append(row)
        result = execute_stream(rows)
        finals = {q.rep_id: q for q in result["qualities"] if q.stage == "final"}
        if len(finals) != len(prior["events"]) or len(finals) != sum(q.stage == "final" for q in result["qualities"]):
            raise ValueError("Mismatch or duplicate in cached floor final events")
        by_id = {}
        for event in prior["events"]:
            rep_id = event["rep_id"]
            final = finals[rep_id]
            combined = {}
            for item in final.checks:
                archived = next(a for a in event["checks"] if a["check_id"] == item.check_id)
                expected = (archived["verdict"], archived["reason_code"], archived["start_ms"], archived["end_ms"])
                if variant == "previous" and (item.verdict, item.reason_code, item.start_ms, item.end_ms) != expected:
                    raise ValueError("Previous C result no longer reproduces the archived floor evidence")
                metric = {m.code: m.value for m in item.metrics}
                combined[CHECKS[item.check_id]] = {"verdict": item.verdict, "reason": item.reason_code,
                    "start_ms": item.start_ms, "end_ms": item.end_ms, "coverage": metric.get("valid_sample_coverage"),
                    "maximum_shoulder_span_ratio": metric.get("maximum_projected_shoulder_span_to_near_torso")}
            by_id[rep_id] = {"checks": combined, "overall": final.overall, "provisional_trunk_fails": sum(
                q.rep_id == rep_id and q.stage == "provisional" and any(
                    c.check_id == "pushup_trunk_control" and c.verdict == "fail" for c in q.checks)
                for q in result["qualities"]), "feedback_requests": [
                    f.template_id for f in result["feedbacks"] if f.rep_id == rep_id]}
        scores[variant] = by_id
    labelled = {r["rep"]: {CHECKS[k]: v["verdict"] for k, v in r["checks"].items()} for r in labels["reps"]}
    return [{"rep_id": e["rep_id"], "source_frames": e["b_frames"], "model_reference": labelled[e["reference_rep"]],
             **{v: result[e["rep_id"]] for v, result in scores.items()}} for e in prior["events"]]


def incline_scores(configs):
    import numpy as np

    folder = EVIDENCE / "v050/model_annotations_verified"
    lock = read(folder / "freeze.json")
    clips = read(verify(folder / "review_manifest.json", lock["manifest_sha256"]))["clips"]
    labels = read(verify(folder / "annotations.json", lock["annotation_sha256"]))["annotations"]
    refs = {(r["clip_id"], r["check_id"]): r["verdict"] for r in labels}
    archived = {}
    with (EVIDENCE / "v060/model_comparison/predictions.jsonl").open(encoding="utf8") as source:
        for line in source:
            row = json.loads(line)
            if row["group"] == "original_56" and row["variant"] == "trunk_fail_155":
                archived[row["clip_id"], row["check_id"]] = row["prediction"]
    arrays, rows = {}, []
    for clip in clips:
        if clip["dataset"] != "REHAB24":
            continue
        path = ROOT / clip["pose_file"]
        if path not in arrays:
            arrays[path] = np.load(verify(path, clip["pose_sha256"]), allow_pickle=False, mmap_mode="r")
        first, last = clip["first"], clip["last"]
        scores = {v: projection(arrays[path][first:last + 1], first, c.rules) for v, c in configs.items()}
        for check, short in CHECKS.items():
            key = clip["clip_id"], check
            if scores["previous"][short]["verdict"] != archived[key]:
                raise ValueError(f"Previous incline prediction changed for {key}")
            rows.append({"clip_id": clip["clip_id"], "video_id": clip["video_id"], "person": clip["person"],
                         "source_frames": [first, last], "check": short, "reference": refs[key],
                         **{v: result[short] for v, result in scores.items()}})
    return rows


def angles_3d(frames, ids):
    import numpy as np

    points = frames[:, ids]
    valid = np.isfinite(points).all(axis=(1, 2)) & np.isclose(points[:, :, 3], 1).all(axis=1)
    a, b = points[:, 0, :3] - points[:, 1, :3], points[:, 2, :3] - points[:, 1, :3]
    valid &= (np.linalg.norm(a, axis=1) > 1e-9) & (np.linalg.norm(b, axis=1) > 1e-9)
    angles = np.degrees(np.arctan2(np.linalg.norm(np.cross(a, b), axis=1), (a * b).sum(axis=1)))
    return np.where(valid, angles, np.nan)


def reference_3d(frames, first, settings, check="trunk"):
    import numpy as np

    sides = {}
    joints = {"trunk": {"left": [7, 16, 18], "right": [12, 21, 23]}, "range": {"left": [7, 8, 9], "right": [12, 13, 14]}}
    for side, ids in joints[check].items():
        angles = angles_3d(frames, ids)
        valid = np.isfinite(angles)
        result = _decision([float(v) if ok else None for v, ok in zip(angles, valid)], first,
                           range_rule=check == "range", settings=settings)
        sides[side] = dict(result, usable_3d_frames=int(valid.sum()))
    return {"verdict": consensus(s["verdict"] for s in sides.values()), "sides": sides}


def matched_cameras(configs, cam18_path, xyz_path):
    import numpy as np

    prior = read(EVIDENCE / "20261118/pushup.json")
    files = {"cam17": verify(REHAB / "poses/Ex3/PM_031-c17-30fps.npy", prior["input_2d_sha256"]),
             "cam18": verify(cam18_path, CAM18_SHA), "3d": verify(xyz_path, prior["input_3d"]["stored_sha256"])}
    arrays = {k: np.load(v, allow_pickle=False, mmap_mode="r") for k, v in files.items()}
    if {a.shape for a in (arrays["cam17"], arrays["cam18"])} != {(1633, 26, 2)} or arrays["3d"].shape != (1633, 26, 4):
        raise ValueError("The matched recording lengths or joint dimensions disagree")
    segmentation = verify(REHAB / "Segmentation.csv", "72c70bc7e56eafb132452a850f7a56d21c3cb4a602bab1e98370f9b606567100")
    with segmentation.open(encoding="utf-8-sig", newline="") as source:
        segments = [r for r in csv.DictReader(source, delimiter=";") if r["video_id"] == "PM_031" and r["exercise_id"] == "3"]
    rows, excluded = [], []
    for seg in segments:
        rep = int(seg["repetition_number"])
        if seg["mocap_erroneous"] != "0":
            excluded.append(rep)
            continue
        first, last = int(seg["first_frame"]), int(seg["last_frame"])
        if not 0 <= first <= last < len(arrays["3d"]):
            raise ValueError("Segmentation outside synchronized source")
        span = slice(first, last + 1)
        ref = reference_3d(arrays["3d"][span], first, configs["previous"].rules)
        range_ref = reference_3d(arrays["3d"][span], first, configs["previous"].rules, "range")
        for camera in ("cam17", "cam18"):
            scores = {v: projection(arrays[camera][span], first, c.rules) for v, c in configs.items()}
            rows.append({"recording": "PM_031", "person": seg["person_id"], "rep": rep, "camera": camera,
                         "cam17_orientation": seg["cam17_orientation"], "frames": [first, last], "reference_3d": ref,
                         **{v: result["trunk"] for v, result in scores.items()},
                         "range_reference_3d": range_ref, "range_verdicts": {v: result["range"]["verdict"] for v, result in scores.items()}})
    return rows, excluded, {k: sha256(v) for k, v in files.items()}


def cross_table(rows, reference, prediction):
    cells = {r: {p: 0 for p in ("pass", "fail", "unknown")} for r in ("pass", "fail", "unknown")}
    for row in rows:
        cells[reference(row)][prediction(row)] += 1
    return cells


def run(args):
    configs = {name: load_config(ROOT / "configs" / filename) for name, filename in (
        ("previous", "experimental_projection_research.json"), ("guarded", "experimental_trunk_view.json"))}
    if configs["previous"].digest() != read(EVIDENCE / "20261118/floor_replay.json")["config_sha256"]:
        raise ValueError("Historical C config fingerprint changed")
    floor = floor_scores(args.floor_input, configs)
    if args.floor_only:
        args.out.mkdir(parents=True, exist_ok=False)
        write_json(args.out / "floor.json", floor)
        print(json.dumps({v: {"reps": len(floor), "trunk_fails": sum(r[v]["checks"]["trunk"]["verdict"] == "fail" for r in floor),
                              "requests": sum(len(r[v]["feedback_requests"]) for r in floor)} for v in configs}))
        return
    incline = incline_scores(configs)
    paired, excluded, sources = matched_cameras(configs, args.cam18, args.xyz)
    tables = {}
    for variant in configs:
        pred = lambda r: r[variant]["verdict"]
        tables[variant] = {"incline_model": {k: cross_table([r for r in incline if r["check"] == k],
            lambda r: r["reference"], pred) for k in CHECKS.values()},
            "paired_3d": {c: cross_table([r for r in paired if r["camera"] == c],
                lambda r: r["reference_3d"]["verdict"], pred) for c in ("cam17", "cam18")},
            "paired_3d_range": {c: cross_table([r for r in paired if r["camera"] == c],
                lambda r: r["range_reference_3d"]["verdict"], lambda r: r["range_verdicts"][variant]) for c in ("cam17", "cam18")},
            "floor_model": {k: cross_table(floor, lambda r: r["model_reference"][k],
                lambda r: r[variant]["checks"][k]["verdict"]) for k in CHECKS.values()}}
    stable_range = (all(r["previous"]["checks"]["range"] == r["guarded"]["checks"]["range"] for r in floor)
                    and all(r["previous"] == r["guarded"] for r in incline if r["check"] == "range")
                    and all(len(set(r["range_verdicts"].values())) == 1 for r in paired))
    if not stable_range:
        raise ValueError("The trunk-only gate changed a range result")
    report = {"config_hash": {v: c.digest() for v, c in configs.items()}, "floor_input_sha256": sha256(args.floor_input),
              "floor_reps": len(floor), "floor_coverage_note": "Cached C inputs only; no detector, motion or delivery execution.",
              "incline_reps": len({r["clip_id"] for r in incline}), "incline_people": len({r["person"] for r in incline}),
              "source_sha256": sources, "extra_camera": {"zip_member": "Ex3/PM_031-c18-30fps.npy", "zip_crc32": "c88dcf97",
                  "member_bytes": args.cam18.stat().st_size, "archive_bytes": 693401748},
              "paired_actions": len({r["rep"] for r in paired}), "excluded_mocap_error_reps": excluded,
              "matched_3d_def": "Bilateral sustained 155/165 degree geometric proxy. Two simultaneous camera columns share the same person and action.",
              "incline_reference": "Previously exposed model-labelled 2D skeletons. Unknown annotations retained.",
              "floor_requests": {v: dict(Counter(msg for r in floor for msg in r[v]["feedback_requests"])) for v in configs},
              "floor_provisional_trunk_fails": {v: sum(r[v]["provisional_trunk_fails"] for r in floor) for v in configs},
              "range_preserved": stable_range, "tables_reference_then_prediction": tables}
    args.out.mkdir(parents=True, exist_ok=False)
    write_json(args.out / "report.json", report)
    write_json(args.out / "floor.json", floor)
    write_jsonl(args.out / "incline.jsonl", incline)
    write_jsonl(args.out / "paired_cameras.jsonl", paired)
    print(json.dumps({k: report[k] for k in ("floor_requests", "floor_provisional_trunk_fails", "tables_reference_then_prediction")}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--floor-input", type=Path, default=PORTABLE_FLOOR, help="Bundled C fixture or original verified paired.jsonl")
    parser.add_argument("--floor-only", action="store_true", help="Replay just the bundled floor fixture using the standard library")
    parser.add_argument("--cam18", type=Path, default=MATCHED / "PM_031-c18-30fps.npy")
    parser.add_argument("--xyz", type=Path, default=MATCHED / "PM_031-30fps.npy")
    parser.add_argument("--out", type=Path, required=True)
    run(parser.parse_args())
