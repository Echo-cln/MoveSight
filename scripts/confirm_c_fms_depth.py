"""Freeze height bands on the initial 25 people, then score different people from original RGB."""

import argparse
from pathlib import Path

from study_c_fms_keyframe_depth import EVIDENCE, decide, metrics
from study_c_grouped_floor import score
from study_c_side_pushups import ROOT, read, sha256, write_json

PLAN = ROOT / "configs/c_fms_depth_confirmation.json"
DEVELOPMENT = EVIDENCE / "fms_expert_depth.json"
MODEL = EVIDENCE / "fms_depth_band.json"


def fit(development, out):
    if out.exists():
        raise FileExistsError(out)
    data = read(development)
    rows = data["rows"]
    persons = [r["person"] for r in rows]
    if len(set(persons)) != len(rows) or len(rows) != 25:
        raise ValueError("The calibration requires exactly the registered 25 people")

    def candidate(widths):
        answers = []
        for i in range(-20, 21):
            offset = i / 40
            for width in widths:
                stat = score(
                    [r["reference"] for r in rows],
                    [decide(r["primary_height"], offset, width) for r in rows],
                    ("pass", "fail"),
                )
                rank = (
                    stat["macro_f1"],
                    -stat["classes"]["fail"]["fp"],
                    width,
                    -abs(offset),
                    -offset,
                )
                answers.append((rank, offset, width))
        _, offset, width = max(answers)
        return {"offset": offset, "width": width}

    models = {
        "original": {"offset": data["calibrated_offset"], "width": 0.075},
        "fixed_width": candidate([0.075]),
        "fitted_band": candidate([0.0, 0.025, 0.05, 0.075]),
    }
    write_json(
        out,
        {
            "registration_sha256": sha256(PLAN),
            "development_sha256": sha256(development),
            "people": persons,
            "models": models,
        },
    )
    print(models)


def confirm(index, measurements, model, out):
    if out.exists():
        raise FileExistsError(out)
    src, pose, trained = map(read, (index, measurements, model))
    if (
        src["plan_sha256"] != sha256(PLAN)
        or pose["index_sha256"] != sha256(index)
        or trained["registration_sha256"] != sha256(PLAN)
    ):
        raise ValueError("Confirmation inputs no longer match the frozen design")
    first = read(DEVELOPMENT)
    if trained["development_sha256"] != sha256(DEVELOPMENT) or trained["people"] != [
        r["person"] for r in first["rows"]
    ]:
        raise ValueError("Fitted people differ from the first study")
    expert = {r["image"]: r for r in src["expert_inventory"]}
    poses = {r["image"]: r for r in pose["rows"]}
    rows = []
    for reg in src["first_episode_per_person"]:
        ref = expert[reg["image"]]
        if reg["person"] in trained["people"] or reg["person"] != ref["person"]:
            raise ValueError("Overlapping or mismatched confirmation person")
        obs = poses.pop(reg["image"]) if reg["status"] == "paired" else None
        if obs is not None and (
            obs["image_sha256"] != reg["image_sha256"] or obs["person"] != reg["person"]
        ):
            raise ValueError("Unpaired image or person")
        value = obs["legs"][obs["primary_side"]]["value"] if obs else None
        preds = {
            name: decide(value, **params) for name, params in trained["models"].items()
        }
        rows.append({**ref, "status": reg["status"], "primary_height": value, **preds})
    if len(rows) != len({r["person"] for r in rows}) or len(rows) != 20 or poses:
        raise ValueError("The additional 20 people must each appear exactly once")
    stats = {name: metrics(rows, name) for name in trained["models"]}
    write_json(
        out,
        {
            "source": "Xing et al. LLM-FMS, original side RGB keyframe vs one certified FMS expert’s m01/r02 decision.",
            "plan_sha256": sha256(PLAN),
            "fit_sha256": sha256(model),
            "index_sha256": sha256(index),
            "capture_sha256": sha256(measurements),
            "primary_method": "fitted_band",
            "models": trained["models"],
            "metrics": stats,
            "rows": rows,
        },
    )
    for k, v in stats.items():
        print(k, v["macro_f1"], v["confusion"])


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    sp = ap.add_subparsers(dest="mode", required=True)
    f = sp.add_parser("fit")
    f.add_argument("--development", type=Path, default=DEVELOPMENT)
    c = sp.add_parser("confirm")
    c.add_argument("--model", type=Path, default=MODEL)
    c.add_argument(
        "--index", type=Path, default=EVIDENCE / "fms_confirmation_index.json"
    )
    c.add_argument(
        "--measurements", type=Path, default=EVIDENCE / "fms_confirmation_pose.json"
    )
    for p in (c, f):
        p.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    if args.mode == "fit":
        fit(args.development, args.out)
    else:
        confirm(args.index, args.measurements, args.model, args.out)
