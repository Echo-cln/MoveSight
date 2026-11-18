"""Test the sagittal hinge assumption using only lengths from one frontal squat."""
from argparse import ArgumentParser
from dataclasses import replace
import json
from math import acos, degrees, sqrt
from pathlib import Path

import numpy as np

from study_c_calibrated_symmetry import (EVIDENCE, ROOT, SIDES, _sustained_extreme, abstain,
    classify_loaded, load_config, rehab_segments, sample_trace, score, summarize, ui_segments, write_json, write_jsonl)


def hinge_angle(vectors, lengths):
    """Two vectors out of the knee, with unobserved components of equal sign."""
    projected = np.linalg.norm(vectors,axis=1)
    if np.any(projected > 1.05*lengths) or not np.isfinite(projected).all():
        return None
    depth = [sqrt(max(0., length**2-p**2)) for length,p in zip(lengths,projected)]
    # For a slightly longer projection the inferred depth is zero and the actual
    # projected length enters the angle denominator, preserving a unit cosine.
    scale = np.maximum(projected,lengths)
    cosine = (np.dot(*vectors)+depth[0]*depth[1])/(scale[0]*scale[1])
    return degrees(acos(max(-1.,min(1.,cosine))))


def estimate(xy, first, cfg):
    trace, why = sample_trace(xy,first,cfg)
    if why:
        return abstain(why)
    rows, depths, _ = trace
    end = round((first+len(rows))*1000/30)
    fifth = .2*(end-rows[0].t_ms)
    edges = ([r for r in rows if r.t_ms < rows[0].t_ms+fifth], [r for r in rows if r.t_ms >= end-fifth])
    # For each frame: side, segment out of knee, xy coordinate.
    left,right = [xy[:,indices,:] for indices in SIDES]
    vectors = np.stack([leg[:,(0,2),:] - leg[:,1:2,:] for leg in (left,right)],axis=1)
    projected = np.linalg.norm(vectors,axis=-1)
    anchors = np.empty((2,2))
    for side in range(2):
        for bone in range(2):
            extremes = [_sustained_extreme([replace(r,angle=float(projected[r.index,side,bone])
                                            if r.angle is not None else None) for r in edge],cfg,mode="max") for edge in edges]
            if any(x is None or x < cfg.min_reference_length_px for x in extremes):
                return abstain("INSUFFICIENT_BONE_EXTENSION")
            anchors[side,bone] = max(extremes)
    loaded = [i for i,d in enumerate(depths) if d is not None and d >= .10]
    if not loaded:
        return abstain("INSUFFICIENT_LOADED_EVIDENCE")
    measured = []
    for i in range(loaded[0],loaded[-1]+1):
        delta = None
        if rows[i].angle is not None and depths[i] is not None and depths[i] >= .10:
            a,b = [hinge_angle(vectors[i,s],anchors[s]) for s in range(2)]
            if a is not None and b is not None:
                delta = abs(a-b)
        measured.append(replace(rows[i],angle=delta))
    return classify_loaded(measured,cfg,"SINGLE_REP_HINGE_DIFFERENCE",
        dict(extension_lengths=anchors.tolist(),maximum_estimated_difference_deg=max(
             (r.angle for r in measured if r.angle is not None),default=None)))


def run(out):
    cfg = load_config(ROOT/"configs/experimental_bilateral_shortening.json").rules
    old = [json.loads(l) for l in (EVIDENCE/"v090/symmetry/queries.jsonl").read_text(encoding="utf8").splitlines()]
    def key(r):
        return r["recording"],r.get("author_form"),r["rep"]
    expected = {key(r):r for r in old}
    results = []
    for panel, iterator in (("reused",rehab_segments()),("reused",ui_segments()),("unseen_s05_s08",ui_segments(transfer=True))):
        for meta,xy,xyz in iterator:
            if panel == "reused" and key(meta) not in expected:
                continue
            original = score(xy,xyz,meta["first"],cfg)
            if panel == "reused" and (expected[key(meta)]["reference_3d"] != original["reference_3d"] or
                                      expected[key(meta)]["baseline"] != original["agreement_guard"]):
                raise ValueError("Unmatched baseline or geometry reference")
            results.append(dict(meta,panel=panel,baseline=original["agreement_guard"],reference_3d=original["reference_3d"],
                                raw_projected_angles=original["previous"],raw_shortening=original["candidate"],
                                hinge=estimate(xy,meta["first"],cfg)))
    if {key(r) for r in results if r["panel"]=="reused"} != set(expected):
        raise ValueError("Reused query set changed")
    groups = {"rehab_previous_eight":[r for r in results if r["group"] in ("new_camera_subjects","additional_camera_subjects")],
              "pm126":[r for r in results if r["group"]=="exposed_pm126"],
              "ui_s01_s04":[r for r in results if r["panel"]=="reused" and r["group"].startswith("ui_")],
              "ui_s05_s08":[r for r in results if r["panel"]=="unseen_s05_s08"]}
    comparators = ("baseline","raw_projected_angles","raw_shortening")
    report = {k:dict(**summarize(v,"hinge",comparators=comparators),
                    by_person={p:summarize([r for r in v if r["person"]==p],"hinge",comparators=comparators)
                    for p in sorted({r["person"] for r in v})}) for k,v in groups.items()}
    out.mkdir(parents=True,exist_ok=False)
    write_json(out/"report.json",report)
    write_jsonl(out/"queries.jsonl",results)
    print({g:v["hinge"]["reference_then_prediction"] for g,v in report.items()})


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--out",required=True,type=Path)
    run(p.parse_args().out)
