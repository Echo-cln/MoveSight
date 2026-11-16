"""Inspect raw, label-independent features on the existing REHAB26 cohort."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from movesight.coaching.config import load_config
from movesight.coaching.public_sample import sha256
from movesight.coaching.research import _prepare


def feature_rows(rep):
    import numpy as np
    points = np.array([[(p.x, p.y, p.visibility) if p is not None else (np.nan, np.nan, 0)
                        for p in pose.landmarks] for pose, _ in rep.samples])
    width, height = rep.samples[0][0].meta.width, rep.samples[0][0].meta.height
    xy = points[:, :, :2] * [width, height]
    vis = points[:, :, 2]
    side = (23, 25, 27) if rep.view == "left_side" else (24, 26, 28)
    if rep.check == "squat_depth":
        hip, knee, ankle = [xy[:, j] for j in side]
        valid = np.all(vis[:, side] >= .6, axis=1)
        upper, lower = hip-knee, ankle-knee
        angles = np.degrees(np.arccos(np.clip(np.sum(upper*lower, axis=1) /
                    (np.linalg.norm(upper, axis=1)*np.linalg.norm(lower, axis=1)), -1, 1)))
        initial = np.arange(min(5, len(xy)))
        baseline_valid = bool(len(initial) >= 4 and np.all(valid[initial]))
        reference = np.nanmedian(hip[initial]-ankle[initial], axis=0)
        ref_length = np.linalg.norm(reference)
        axis = -reference / ref_length
        hip_to_ankle = np.sum((ankle-hip)*axis, axis=1)
        standing_length = np.nanmedian(hip_to_ankle[initial])
        thigh_length = np.linalg.norm(knee-hip, axis=1)
        relative_hip_height = np.sum((knee-hip)*axis, axis=1)/thigh_length
        shortening = 1-hip_to_ankle/standing_length
        hip_drop = np.sum((hip-np.nanmedian(hip[initial], axis=0))*axis, axis=1)/np.nanmedian(thigh_length[initial])
        base_angle = float(np.nanmedian(angles[initial]))
        data = {"knee_angle": angles, "leg_shortening": shortening,
                "hip_drop": hip_drop, "thigh_down_ratio": relative_hip_height,
                "knee_angle_fraction": angles/base_angle,
                "hip_ankle_span": np.linalg.norm(hip-ankle, axis=1)}
        for value in data.values():
            value[~valid] = np.nan
        return data, {"baseline_valid": baseline_valid, "baseline_knee_angle": base_angle,
                      "baseline_leg_length": float(standing_length)}
    joints = (23, 24, 25, 26, 27, 28)
    valid = np.all(vis[:, joints] >= .6, axis=1)
    hips = abs(xy[:, 24, 0]-xy[:, 23, 0])
    knees = abs(xy[:, 26, 0]-xy[:, 25, 0])
    ankles = abs(xy[:, 28, 0]-xy[:, 27, 0])
    initial = np.arange(min(5, len(xy)))
    baseline_valid = bool(len(initial) >= 4 and np.all(valid[initial]))
    base_knees = np.nanmedian(knees[initial])
    base_ankles = np.nanmedian(ankles[initial])
    ankle_hip = ankles/hips
    base_ankle_hip = np.nanmedian(ankle_hip[initial])
    ratio = knees/ankles
    base_ratio = np.nanmedian(ratio[initial])
    data = {"knee_spacing_contraction": 1-knees/base_knees,
            "ankle_spacing_contraction": 1-ankles/base_ankles,
            "knee_ankle_ratio_contraction": 1-ratio/base_ratio,
            "ankle_hip_ratio_contraction": 1-ankle_hip/base_ankle_hip,
            "knee_ankle_ratio": ratio,
            "ankle_hip_ratio": ankles/hips}
    for value in data.values():
        value[~valid] = np.nan
    return data, {"baseline_valid": baseline_valid, "baseline_knees": float(base_knees),
                  "baseline_ankles": float(base_ankles), "baseline_knee_ankle_ratio": float(base_ratio)}


def summarize(rep, data, reference):
    import numpy as np
    result = {"rep_id": rep.identity, "person": rep.person, "check": rep.check,
              "truth": rep.truth, "camera": rep.camera, "first": rep.first, "last": rep.last,
              "bottom": rep.bottom_index, **reference}
    for name, values in data.items():
        for phase, indices in (("all", range(len(values))),
                               ("turn", [i for i, (_, m) in enumerate(rep.samples) if m.phase == "turning"])):
            selected = values[list(indices)]
            finite = selected[np.isfinite(selected)]
            result[f"{name}_{phase}_min"] = float(np.min(finite)) if len(finite) else None
            result[f"{name}_{phase}_median"] = float(np.median(finite)) if len(finite) else None
            result[f"{name}_{phase}_max"] = float(np.max(finite)) if len(finite) else None
    return result


def draw_debug(reps, out):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    for person in ("Petra", "Terka", "Honza", "Mima", "Vasil"):
        selected = [next(r for r in reps if r.person == person and r.check == check and r.truth == truth)
                    for check in ("squat_depth", "squat_knee_alignment") for truth in ("pass", "fail")]
        fig, axes = plt.subplots(4, 5, figsize=(14, 13))
        for row, rep in enumerate(selected):
            bottom = rep.bottom_index or len(rep.samples)//2
            indices = [0, bottom//2, bottom, (bottom+len(rep.samples)-1)//2, len(rep.samples)-1]
            all_xy = np.array([[(p.x*pose.meta.width, p.y*pose.meta.height) if p else (np.nan, np.nan)
                                for p in pose.landmarks] for pose, _ in rep.samples])
            body = all_xy[:, [11,12,13,14,15,16,23,24,25,26,27,28]]
            lo = np.nanmin(body, axis=(0,1)); hi = np.nanmax(body, axis=(0,1))
            margin = max(hi-lo)*.12
            for col, i in enumerate(indices):
                ax = axes[row, col]
                for js, color in [((11,13,15), "#126bc5"), ((12,14,16), "#dd6d16"),
                                  ((11,23,25,27), "#126bc5"), ((12,24,26,28), "#dd6d16"),
                                  ((11,12), "#555555"), ((23,24), "#555555")]:
                    pos = all_xy[i,list(js)]
                    ax.plot(pos[:,0],pos[:,1],"o-",c=color,ms=3)
                ax.set_xlim(lo[0]-margin,hi[0]+margin); ax.set_ylim(hi[1]+margin,lo[1]-margin)
                ax.set_aspect("equal"); ax.axis("off")
                ax.set_title(f"{rep.first+i} / {i/30:.2f}s",fontsize=9)
                if col==0:
                    ax.text(0,1.15,rep.check+" "+rep.truth,transform=ax.transAxes,fontsize=10)
        fig.suptitle(person+" | source skeletons | blue left / orange right",fontsize=15)
        fig.tight_layout(); fig.savefig(out/f"debug_{person}.png",dpi=130); plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",required=True,type=Path)
    args = parser.parse_args()
    args.out.mkdir(parents=True,exist_ok=False)
    reps, sources = _prepare(ROOT/"data/public/rehab26", ["Petra","Terka","Honza","Mima","Vasil"], "post_hoc_development")
    rows = [summarize(rep,*feature_rows(rep)) for rep in reps]
    (args.out/"features.json").write_text(json.dumps(rows,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    (args.out/"sources.json").write_text(json.dumps(sources,indent=2)+"\n",encoding="utf-8")
    draw_debug(reps,args.out)
    print(json.dumps({"rows":len(rows),"out":str(args.out)}))


if __name__=="__main__":
    main()
