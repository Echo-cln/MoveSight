"""Evaluate two frontal symmetry measures against synchronized bilateral 3D knee geometry."""
import argparse
import csv
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from movesight.coaching.config import load_config
from movesight.coaching.geometry import angle_degrees, frontal_leg_spans, projected_angle_observable
from movesight.coaching._core.rules.side_view import _Observation, _confirm_shortening, _shortening_check
from movesight.coaching.io import write_json, write_jsonl
from audit_c_squat_mocap import symmetry as geometric_symmetry
from compare_c_trunk_views import angles_3d, cross_table, verify, REHAB, MATCHED
from fetch_c_symmetry_floor import CACHE, RECORDINGS, REMAINING
from validate_c_ec3d import anatomical_planes, sequences, DATA, PLAN

EVIDENCE = ROOT / "docs/C/evidence"
SIDES = ((0,2,4), (1,3,5))


def score(xy, xyz_h, first, cfg, *, width=None):
    angles = [[], []]
    rows = []
    ordered = set()
    for i, frame in enumerate(xy):
        for values, leg in zip(angles, SIDES):
            pts = frame[list(leg)]
            resolved = projected_angle_observable(*pts, min_length=cfg.min_reference_length_px,
                                                  min_ratio=cfg.min_angle_segment_ratio)
            values.append(angle_degrees(*pts) if resolved else None)
        size = cfg.min_reference_length_px
        spans = frontal_leg_spans(frame, size, max(size, width*cfg.min_hip_width_ratio) if width else size)
        if spans is not None:
            ordered.add(frame[0,0] < frame[1,0])
        rows.append(_Observation(i, round((first+i)*1000/30), "unknown", None,
            "DEGENERATE_FRONTAL_REFERENCE" if spans is None else None, (23,24,25,26,27,28), None, leg_spans=spans))
    old = geometric_symmetry(angles, first, cfg)
    reference = geometric_symmetry([angles_3d(xyz_h, list(leg)) for leg in SIDES], first, cfg)
    changed = _shortening_check(rows, rows[0].t_ms, round((first+len(rows))*1000/30), cfg)
    if len(ordered) > 1:
        candidate = {"verdict":"unknown", "reason":"FRONTAL_ORIENTATION_CHANGED", "metrics":{}, "evidence_ms":None}
        guarded = {"verdict": "unknown", "reason": candidate["reason"]}
    else:
        candidate = {"verdict": changed.verdict, "reason": changed.reason_code,
                     "metrics": {m.code: m.value for m in changed.metrics}, "evidence_ms": [changed.start_ms, changed.end_ms]}
        final = _confirm_shortening(changed, old["verdict"])
        guarded = {"verdict": final.verdict, "reason": final.reason_code}
    return {"previous": old, "candidate": candidate, "agreement_guard": guarded, "reference_3d": reference}


def rehab_segments():
    lock = json.loads((EVIDENCE/"v080/symmetry_sources.json").read_text(encoding="utf8"))
    segment_file = verify(REHAB/"Segmentation.csv", "72c70bc7e56eafb132452a850f7a56d21c3cb4a602bab1e98370f9b606567100")
    with segment_file.open(encoding="utf-8-sig", newline="") as stream:
        segments = list(csv.DictReader(stream, delimiter=";"))
    for recording in ("PM_126", *RECORDINGS, *REMAINING):
        known = recording == "PM_126"
        ids = (16,21,17,22,18,23)
        xy_file = f"Ex6/{recording}-c17-30fps.npy"
        xyz_file = f"Ex6/{recording}-30fps.npy"
        xy_path, xyz_path = CACHE/"squat2d"/xy_file, CACHE/"squat3d"/xyz_file
        if known and not xy_path.exists():
            xy_path = MATCHED/Path(xy_file).name
        if known and not xyz_path.exists():
            xyz_path = MATCHED/Path(xyz_file).name
        xy = np.load(verify(xy_path,lock[xy_file]["sha256"]), allow_pickle=False, mmap_mode="r")
        xyz = np.load(verify(xyz_path,lock[xyz_file]["sha256"]), allow_pickle=False, mmap_mode="r")
        if xy.shape != (len(xyz),26,2) or xyz.shape[1:] != (26,4):
            raise ValueError("Synchronized data shape mismatch")
        for s in segments:
            if s["video_id"] != recording or s["cam17_orientation"] != "front" or s["mocap_erroneous"] != "0":
                continue
            rep = int(s["repetition_number"])
            first, last = int(s["first_frame"]), int(s["last_frame"])
            if not 0 <= first <= last < len(xy):
                raise ValueError("Source frame range outside recording")
            group = "exposed_pm126" if known else ("additional_camera_subjects" if recording in REMAINING else "new_camera_subjects")
            meta = dict(group=group, recording=recording, person=s["person_id"], rep=rep, first=first, last=last)
            yield meta, xy[first:last+1, ids], xyz[first:last+1, ids]


def rehab(cfg):
    return [dict(meta, **score(xy, xyz, meta["first"], cfg)) for meta, xy, xyz in rehab_segments()
            if meta["group"] != "exposed_pm126" or meta["rep"] not in (1, 2)]


def ec3d(cfg):
    traces, _ = sequences(DATA, json.loads(PLAN.read_text(encoding="utf8"))["ec3d"])
    frozen = [json.loads(l) for l in (EVIDENCE/"v070/ec3d/repetitions.jsonl").read_text(encoding="utf8").splitlines()]
    axes = {}
    for person in sorted({k[0] for k in traces}):
        pair = sorted(k for k in traces if k[0] == person and k[1] == 1)[:2]
        axes[person] = anatomical_planes([traces[k][1] for k in pair])
    rows = []
    for r in frozen:
        person = r["person"]
        first, xyz, observed = traces[(person,r["instruction"],r["rep_id"])]
        if (first,first+len(xyz)-1,observed) != (r["first"],r["last"],r["source_frames"]):
            raise ValueError("EC3D panel no longer matches the source timeline")
        six = xyz[:, (12,9,13,10,14,11)]
        front = (six @ axes[person])[:, :, (0,2)]
        xyz_h = np.concatenate((six, np.ones((*six.shape[:-1],1))),axis=-1)
        rows.append(dict(group="ec3d_constructed_front", recording="EC3D", person=person, instruction=r["instruction"],
                         rep=r["rep_id"], first=first, last=r["last"], **score(front,xyz_h,first,cfg,width=1000)))
    return rows


def summary(rows):
    metrics = {}
    for variant in ("previous", "candidate", "agreement_guard"):
        table = cross_table(rows, lambda r:r["reference_3d"]["verdict"], lambda r:r[variant]["verdict"])
        positives, controls = sum(table["fail"].values()), sum(table["pass"].values())
        tp, fp = table["fail"]["fail"], table["pass"]["fail"]
        metrics[variant] = {"reference_then_prediction":table, "known_reference":positives+controls,
            "decided_known":positives+controls-table["pass"]["unknown"]-table["fail"]["unknown"],
            "operational_error_recall":tp/positives if positives else None,
            "error_precision":tp/(tp+fp) if tp+fp else None,
            "operational_error_f1":2*tp/(positives+tp+fp) if positives+tp+fp else None}
    return metrics


def run(out):
    cfg = load_config(ROOT/"configs/experimental_bilateral_shortening.json").rules
    rows = rehab(cfg) + ec3d(cfg)
    prior = {r["rep"]:r for r in (json.loads(l) for l in (EVIDENCE/"v070/squat_mocap/repetitions.jsonl").read_text().splitlines())}
    for r in rows:
        if r["group"] == "exposed_pm126":
            old = prior[r["rep"]]
            if (r["previous"] != old["projected_2d"]["symmetry"] or r["reference_3d"] != old["reference_3d"]["symmetry"]):
                raise ValueError("Exposed comparison does not reproduce the prior evidence")
    report = {}
    for group in sorted({r["group"] for r in rows}):
        members = [r for r in rows if r["group"] == group]
        report[group] = {"reps":len(members), "metrics":summary(members),
            "by_person":{p:summary([r for r in members if r["person"]==p]) for p in sorted({r["person"] for r in members})}}
    out.mkdir(parents=True,exist_ok=False)
    write_json(out/"report.json", report)
    write_jsonl(out/"repetitions.jsonl", rows)
    print(json.dumps({g:x["metrics"] for g,x in report.items()}))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", required=True, type=Path)
    run(p.parse_args().out)
