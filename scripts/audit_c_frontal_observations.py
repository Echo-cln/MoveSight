"""Trace failed frontal observations to the source UI-PRMD joint chains."""
from argparse import ArgumentParser
from collections import Counter
from math import cos, radians, sin
from pathlib import Path
import json

import numpy as np
from study_c_calibrated_symmetry import (EVIDENCE, ROOT, SIDES, angle_degrees, frontal_leg_spans, kinect_legs,
    load_config, projected_angle_observable, ui_inputs, write_json, write_jsonl)
from study_c_segment_flexion import estimate


def author_rotation(triple):
    x, y, z = map(radians, triple)
    rx = np.array([[1,0,0], [0,cos(x),-sin(x)], [0,sin(x),cos(x)]])
    ry = np.array([[cos(y),0,sin(y)], [0,1,0], [-sin(y),0,cos(y)]])
    rz = np.array([[cos(z),-sin(z),0], [sin(z),cos(z),0], [0,0,1]])
    return rz @ ry @ rx


def author_legs(positions, angles):
    """Direct transcription of MATLAB joints 15–17, 19–21 before visualization smoothing."""
    result = []
    for offsets, eulers in zip(positions.reshape(-1,22,3), angles.reshape(-1,22,3)):
        root = author_rotation(eulers[0])
        legs = []
        for hip, knee, ankle in ((14,15,16), (18,19,20)):
            h = offsets[0] + root @ offsets[hip]
            thigh = root @ author_rotation(eulers[hip])
            k = h + thigh @ offsets[knee]
            a = k + (thigh @ author_rotation(eulers[knee])) @ offsets[ankle]
            legs.append((h,k,a))
        result.append([p for pair in zip(*legs) for p in pair])
    return np.array(result)


def observations(xy, cfg):
    rows = []
    for frame in xy:
        lh, rh, _, _, la, ra = frame
        hw, aw = rh[0]-lh[0], ra[0]-la[0]
        size = cfg.min_reference_length_px
        reasons = []
        if abs(hw) < size: reasons.append("narrow_hips")
        if abs(aw) < size: reasons.append("narrow_ankles")
        if hw*aw <= 0: reasons.append("crossed_horizontal_order")
        if min(la[1]-lh[1], ra[1]-rh[1]) < size: reasons.append("short_or_inverted_vertical_span")
        spans = frontal_leg_spans(frame,size,size)
        if (spans is None) != bool(reasons):
            raise ValueError("Audit split no longer matches the leg observation gate")
        if not reasons:
            for side in SIDES:
                leg = frame[list(side)]
                if (not projected_angle_observable(*leg, min_length=size, min_ratio=cfg.min_angle_segment_ratio)
                        or angle_degrees(*leg) is None):
                    reasons.append("unresolved_angle")
                    break
        rows.append(reasons)
    return rows


def audit(meta, pos, angles, archived, cfg):
    xyz = kinect_legs(pos, angles)
    independent = author_legs(pos, angles)
    delta = float(np.max(np.abs(xyz - independent)))
    if delta > 1e-9:
        raise ValueError("Author joint chain differs from stored reconstruction")
    front = xyz[:,:,:2] * np.array([10.,-10.])
    hinge = estimate(front, meta["first"], cfg)
    if hinge != archived["hinge"]:
        raise ValueError("Baseline hinge diagnostics differ from archived results")
    rows = observations(front, cfg)
    # Source Y grows up. Y separation is invariant to projection along the horizontal plane.
    vertical = 10*(independent[:,[0,1],1]-independent[:,[4,5],1])
    if not np.allclose(vertical, front[:,[4,5],1]-front[:,[0,1],1]):
        raise ValueError("Image and world vertical axes disagree")
    if observations(front*np.array([-1.,1.]), cfg) != rows:
        raise ValueError("Horizontal reflection changed observability")
    # Sensitivity only. Align lateral screen X with the mean inter-hip axis from the
    # opening fifth, while preserving gravity and a single camera for the entire rep.
    early = max(1,len(front)//5)
    hips = xyz[:early,1,:] - xyz[:early,0,:]
    axis = np.median(hips[:,[0,2]], axis=0)
    norm = np.linalg.norm(axis)
    if norm < 1e-9:
        raise ValueError("No lateral hip reference")
    aligned = np.stack((10*(xyz[:,:,[0,2]] @ (axis/norm)),front[:,:,1]), axis=-1)
    yaw = estimate(aligned, meta["first"], cfg)
    usable = [i for i, rs in enumerate(rows) if not rs]
    reasons = Counter(r for rs in rows for r in rs)
    times = [0, *[round(i*1000/30) for i in usable], round(len(rows)*1000/30)]
    waist_y = pos[:,1]
    bottom_quarter = np.flatnonzero(waist_y <= np.quantile(waist_y,.25))
    return dict(meta, reference=archived["reference_3d"]["verdict"], hinge=hinge["verdict"],
                reason=hinge["reason"], author_max_abs_error=delta, frames=len(rows), usable=len(usable),
                maximum_blind_gap_ms=max(b-a for a,b in zip(times,times[1:])), invalid_frames=len(rows)-len(usable),
                flag_frames=dict(reasons), world_ankle_at_or_above_hip_frames=int((vertical.min(axis=1)<=0).sum()),
                waist_lowest_quarter_frames=len(bottom_quarter),
                invalid_in_lowest_quarter=sum(bool(rows[i]) for i in bottom_quarter),
                yaw_verdict=yaw["verdict"], yaw_reason=yaw["reason"])


def run(out):
    cfg = load_config(ROOT/"configs/experimental_bilateral_shortening.json").rules
    old = [json.loads(l) for l in (EVIDENCE/"v090/segment_flexion/queries.jsonl").read_text(encoding="utf8").splitlines()]
    lookup = {(r["recording"],r["author_form"],r["rep"]):r for r in old if r["group"].startswith("ui_")}
    rows = []
    audited = set()
    for transfer in (False, True):
        for meta, pos, angles in ui_inputs(transfer=transfer):
            key = (meta["recording"],meta["author_form"],meta["rep"])
            if not transfer and meta["author_form"] == "correct" and meta["rep"] in (1, 2):
                continue  # The first two correct trials were reserved for personal calibration.
            rows.append(dict(panel="s05_s08" if transfer else "s01_s04", **audit(meta, pos, angles, lookup[key], cfg)))
            audited.add(key)
    if audited != set(lookup) or len(rows) != len(lookup):
        raise ValueError("Audit must cover each original query exactly once")
    summary = {}
    for panel in ("s01_s04","s05_s08"):
        group = [r for r in rows if r["panel"] == panel]
        blocked = [r for r in group if r["reason"] == "INSUFFICIENT_FRONTAL_OBSERVATION"]
        counts = Counter()
        frame_counts = Counter()
        for r in blocked:
            counts.update(r["flag_frames"].keys())
            frame_counts.update(r["flag_frames"])
        summary[panel] = dict(reps=len(group), frames=sum(r["frames"] for r in group),
            author_max_abs_error=max(r["author_max_abs_error"] for r in group),
            hinge_reasons=dict(Counter(r["reason"] for r in group)), whole_cycle_blocked=len(blocked),
            blocked_frames=sum(r["frames"] for r in blocked), invalid_frames=sum(r["invalid_frames"] for r in blocked),
            invalid_in_lowest_quarter=sum(r["invalid_in_lowest_quarter"] for r in blocked),
            total_lowest_quarter=sum(r["waist_lowest_quarter_frames"] for r in blocked),
            whole_cycle_under_coverage=sum(r["usable"] < cfg.min_valid_coverage*r["frames"] for r in blocked),
            over_gap=sum(r["maximum_blind_gap_ms"] > cfg.max_gap_ms for r in blocked),
            reps_with_flags=dict(counts), frames_with_flags=dict(frame_counts),
            reps_with_ankle_above_hip=sum(r["world_ankle_at_or_above_hip_frames"]>0 for r in blocked),
            world_ankle_at_or_above_hip_frames=sum(r["world_ankle_at_or_above_hip_frames"] for r in blocked),
            yaw_results={v: dict(Counter(r["yaw_verdict"] for r in group if r["reference"]==v))
                         for v in ("pass","fail","unknown")})
    out.mkdir(parents=True, exist_ok=False)
    write_jsonl(out/"repetitions.jsonl", rows)
    write_json(out/"report.json", summary)
    print(summary)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--out", required=True, type=Path)
    run(p.parse_args().out)
