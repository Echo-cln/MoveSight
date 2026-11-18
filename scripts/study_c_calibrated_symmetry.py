"""Compare personal frontal symmetry references with the frozen v080 rule on identical queries."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from dataclasses import replace
from itertools import chain
import json
from pathlib import Path
from statistics import median

import numpy as np

from fetch_c_calibration_squats import members
from fetch_c_symmetry_floor import CACHE
from study_c_bilateral_shortening import EVIDENCE, ROOT, SIDES, rehab_segments, score, verify
from movesight.coaching._core.rules.side_view import _Observation, _stable, _sustained_extreme
from movesight.coaching.config import load_config
from movesight.coaching.geometry import angle_degrees, frontal_leg_spans, projected_angle_observable
from movesight.coaching.io import write_json, write_jsonl


def rotations(deg):
    """Author's Kinect convention Rz(z) @ Ry(y) @ Rx(x), column vectors."""
    x, y, z = np.deg2rad(deg).T
    cx, cy, cz = np.cos(x), np.cos(y), np.cos(z)
    sx, sy, sz = np.sin(x), np.sin(y), np.sin(z)
    return np.stack((cz*cy, cz*sy*sx-sz*cx, cz*sy*cx+sz*sx,
                     sz*cy, sz*sy*sx+cz*cx, sz*sy*cx-cz*sx,
                     -sy, cy*sx, cy*cx), axis=-1).reshape(-1, 3, 3)


def kinect_legs(positions, angles):
    """World hip/knee/ankle centers from the original 22-joint local offsets."""
    if positions.shape != angles.shape or positions.ndim != 2 or positions.shape[1] != 66:
        raise ValueError("Expected matching Kinect position/angle rows with 22 XYZ triples")
    pos = positions.reshape(-1, 22, 3)
    ang = angles.reshape(-1, 22, 3)
    root_rotation = rotations(ang[:, 0])
    legs = []
    for chain in ((14, 15, 16), (18, 19, 20)):
        parent = pos[:, 0]
        rotation = root_rotation
        centers = []
        for joint in chain:
            parent = parent + (rotation @ pos[:, joint, :, None])[:, :, 0]
            centers.append(parent)
            rotation = rotation @ rotations(ang[:, joint])
        legs.append(centers)
    return np.stack([leg[j] for j in range(3) for leg in legs], axis=1)


def ui_inputs(*, transfer=False):
    lock = "ui_transfer_sources.json" if transfer else "ui_sources.json"
    frozen = json.loads((EVIDENCE/"v090"/lock).read_text(encoding="utf8"))
    for form in ("correct", "incorrect"):
        folder = CACHE / (("ui_transfer_" if transfer else "ui_") + form)
        paths = members(form == "incorrect", transfer=transfer)
        for pos in range(0, len(paths), 2):
            a, p = paths[pos:pos+2]
            prefix = Path(a).stem.split("_")
            person, rep = prefix[1], int(prefix[2][1:])
            angles, positions = [np.loadtxt(verify(folder / n, frozen[n]["sha256"]), delimiter=",") for n in (a, p)]
            yield dict(group="ui_prmd_constructed_front", recording="m01_"+person, person=person,
                       rep=rep, author_form=form, first=0, last=len(angles)-1), positions, angles


def ui_segments(*, transfer=False):
    for meta, positions, angles in ui_inputs(transfer=transfer):
        xyz = kinect_legs(positions, angles)
        # Fixed orthographic camera: +X right, +Y up; ten virtual units per file unit.
        front = xyz[:, :, :2] * np.array([10., -10.])
        xyz_h = np.concatenate((xyz, np.ones((*xyz.shape[:-1], 1))), axis=-1)
        yield meta, front, xyz_h


def sample_trace(xy, first, cfg):
    rows, ordering = [], set()
    for index, frame in enumerate(xy):
        spans = frontal_leg_spans(frame, cfg.min_reference_length_px, cfg.min_reference_length_px)
        angle = None
        if spans is not None:
            ordering.add(bool(frame[0,0] < frame[1,0]))
            legs = [frame[list(indices)] for indices in SIDES]
            if all(projected_angle_observable(*leg, min_length=cfg.min_reference_length_px,
                                              min_ratio=cfg.min_angle_segment_ratio) for leg in legs):
                left, right = (angle_degrees(*leg) for leg in legs)
                if left is not None and right is not None:
                    angle = left-right
        rows.append(_Observation(index, round((first+index)*1000/30), "unknown", angle, None, (), None, leg_spans=spans))
    if len(ordering) != 1:
        return None, "FRONTAL_ORDER_UNAVAILABLE_OR_CHANGED"
    end = round((first+len(rows))*1000/30)
    times = [rows[0].t_ms, *[r.t_ms for r in rows if r.angle is not None], end]
    if (len(times)-2 < cfg.min_valid_coverage*len(rows) or
            max(b-a for a,b in zip(times,times[1:])) > cfg.max_gap_ms):
        return None, "INSUFFICIENT_FRONTAL_OBSERVATION"
    fifth = .2*(end-rows[0].t_ms)
    edges = ([r for r in rows if r.t_ms < rows[0].t_ms+fifth], [r for r in rows if r.t_ms >= end-fifth])
    extension = []
    for side in range(2):
        values = [_sustained_extreme([replace(r,angle=r.leg_spans[side] if r.leg_spans else None)
                                     for r in edge], cfg, mode="max") for edge in edges]
        if any(v is None or v <= 0 for v in values):
            return None, "INSUFFICIENT_EXTENSION_REFERENCE"
        extension.append(max(values))
    depths = [1 - sum(v / ref for v,ref in zip(r.leg_spans,extension))/2 if r.leg_spans else None for r in rows]
    return (rows, depths, ordering.pop()), None


def abstain(reason, **detail):
    return dict(verdict="unknown", reason=reason, **detail)


def personal_score(trace, supports, cfg):
    rows, depths, order = trace
    if any(s[2] != order for s in supports):
        return abstain("CALIBRATION_CAMERA_ORDER_CHANGED")
    loaded = [i for i,d in enumerate(depths) if d is not None and d >= .10]
    if not loaded:
        return abstain("INSUFFICIENT_LOADED_EVIDENCE")
    residuals = []
    counts = Counter()
    for i in range(loaded[0], loaded[-1]+1):
        row, d = rows[i], depths[i]
        value = None
        if d is not None and d >= .10 and row.angle is not None:
            offsets = [[r.angle for r,depth in zip(ref,ds)
                        if r.angle is not None and depth is not None and abs(depth-d) <= .04]
                       for ref,ds,_ in supports]
            if min(map(len,offsets)) < 3:
                counts["no_depth_match"] += 1
            else:
                a,b = map(median,offsets)
                if abs(a-b) <= 8.:
                    value = abs(row.angle-(a+b)/2)
                else:
                    counts["reference_disagreement"] += 1
        residuals.append(replace(row,angle=value))
    detail = dict(unmatched=dict(counts), maximum_residual_deg=max((r.angle for r in residuals if r.angle is not None),default=None))
    return classify_loaded(residuals,cfg,"PERSONAL_DEPTH_MATCHED_RESIDUAL",detail)


def classify_loaded(residuals, cfg, reason, detail):
    valid = [r for r in residuals if r.angle is not None]
    detail = dict(loaded_interval_frames=len(residuals), supported_frames=len(valid), **detail)
    if len(valid) < cfg.min_valid_coverage*len(residuals) or not _stable(residuals,lambda _:True,cfg):
        return abstain("INSUFFICIENT_MATCHED_DEPTH_COVERAGE", **detail)
    times = [residuals[0].t_ms,*[r.t_ms for r in valid],residuals[-1].t_ms]
    gap = max(b-a for a,b in zip(times,times[1:]))
    if gap > cfg.max_gap_ms:
        return abstain("MATCHED_DEPTH_TRACKING_GAP", **detail)
    bad = _stable(residuals, lambda v:v >= cfg.squat_symmetry_fail_min_deg, cfg)
    window = bad or _stable(residuals, lambda v:v <= cfg.squat_symmetry_pass_max_deg, cfg)
    if not bad and (not window or gap > cfg.stable_window_ms
                    or sum(r.angle <= cfg.squat_symmetry_pass_max_deg for r in valid) < cfg.min_valid_coverage*len(valid)
                    or _stable(residuals, lambda v:v > cfg.squat_symmetry_pass_max_deg, cfg)):
        return abstain("BORDERLINE_OR_UNOBSERVED_RESIDUAL", **detail)
    return dict(verdict="fail" if bad else "pass", reason=reason,
                evidence_ms=[window[0].t_ms,window[-1].t_ms+1], **detail)


def summarize(rows, candidate="personal", *, comparators=("baseline",)):
    result = {}
    for name in (*comparators, candidate):
        table = {v: {q:0 for q in ("pass","fail","unknown")} for v in ("pass","fail","unknown")}
        for r in rows:
            table[r["reference_3d"]["verdict"]][r[name]["verdict"]] += 1
        result[name] = dict(reference_then_prediction=table, reasons=dict(Counter(r[name]["reason"] for r in rows
                              if r[name]["verdict"] == "unknown")))
    return dict(queries=len(rows), people=sorted({r["person"] for r in rows}), **result)


def run(out):
    cfg = load_config(ROOT/"configs/experimental_bilateral_shortening.json").rules
    groups = defaultdict(list)
    for meta, xy, xyz in chain(rehab_segments(), ui_segments()):
        stage = score(xy, xyz, meta["first"], cfg)
        record = dict(meta, reference_3d=stage["reference_3d"], baseline=stage["agreement_guard"])
        groups[meta["recording"]].append((record,*sample_trace(xy, meta["first"], cfg)))
    queries, registry = [], []
    for recording, entries in groups.items():
        ordered = sorted(entries, key=lambda x:(x[0].get("author_form") == "incorrect", x[0]["rep"]))
        refs = ordered[:2]
        for r,trace,why in refs:
            registry.append(dict(r, projection_reason=why, eligible=r["reference_3d"]["verdict"] == "pass" and trace is not None))
        supports = [trace for r,trace,_ in refs if r["reference_3d"]["verdict"] == "pass" and trace is not None]
        for row,trace,why in ordered[2:]:
            if len(supports) != 2:
                verdict = abstain("TWO_CONFIRMED_REFERENCES_UNAVAILABLE")
            elif why:
                verdict = abstain(why)
            else:
                verdict = personal_score(trace,supports,cfg)
            queries.append(dict(row, personal=verdict))
    report = {}
    for name in sorted({r["group"] for r in queries} | {"rehab_previous_eight"}):
        subset = [r for r in queries if r["group"] == name or
                  (name == "rehab_previous_eight" and r["group"] in ("new_camera_subjects","additional_camera_subjects"))]
        report[name] = dict(**summarize(subset),by_person={p:summarize([r for r in subset if r["person"]==p])
                            for p in sorted({r["person"] for r in subset})})
    out.mkdir(parents=True,exist_ok=False)
    write_jsonl(out/"queries.jsonl",queries)
    write_json(out/"references.json",registry)
    write_json(out/"report.json",report)
    print({name:(v["queries"],v["personal"]["reference_then_prediction"]) for name,v in report.items()})


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--out",required=True,type=Path)
    run(p.parse_args().out)
