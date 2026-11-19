"""Replay each real side-phone squat through the public C engine and compare its archived optical result."""

import argparse
from pathlib import Path

from replay_c_grouped_range import public_final
from study_c_continuous_leg_optics import EVIDENCE
from study_c_side_camera_squat import (
    WINDOWS,
    camera,
    camera_inputs,
    source_files,
    supported_sizes,
)
from study_c_side_pushups import ROOT, load_config, read, sha256, write_json
from study_c_thigh_transfer import consensus

from movesight.coaching.registry import definitions

CONFIG = ROOT / "configs/experimental_expert_squat_depth.json"
CHECK = "squat_depth"


def run(out):
    if out.exists():
        raise FileExistsError(out)
    cfg = load_config(CONFIG)
    reference = EVIDENCE / "fms_confirm_to_capital.json"
    archived = read(reference)
    timing = read(EVIDENCE / "side_final.json")
    runs = {
        (r["group"], r["first"], r["last"]): r["turn"] for r in timing["repetitions"]
    }
    definition = definitions(cfg)[CHECK]
    if archived["models"]["fitted_band"] != {
        "offset": definition.threshold_config["expert_vertical_thigh_fraction"],
        "width": 0.0,
    }:
        raise ValueError("Public parameters differ from the frozen first-source fit")
    rows = []
    for person in WINDOWS:
        filename, _ = source_files(person, False)
        raw = camera(filename, person, WINDOWS[person])
        sizes, _ = supported_sizes(raw, cfg.rules)
        for r in (r for r in archived["rows"] if r["person"] == person):
            a, b = r["frames"]
            turn = runs.pop((person, a, b))
            measurements = {}
            for kind in ("per_rep", "fixed_setup"):
                side = r[kind + "_side"]
                canvases = {}
                for size in sizes:
                    ctx, pairs, rep = camera_inputs(
                        raw[a : b + 1], person, a, turn, side, size, cfg
                    )
                    result = public_final(ctx, pairs, rep, cfg, check_id=CHECK)
                    canvases[f"{size[0]}x{size[1]}"] = {
                        "verdict": result.verdict,
                        "reason": result.reason_code,
                        "evidence_ms": [result.start_ms, result.end_ms],
                    }
                prediction = (
                    consensus(c["verdict"] for c in canvases.values())
                    if canvases
                    else "unknown"
                )
                if prediction != r["predictions"][kind + "_fitted_band"]:
                    raise ValueError(
                        f"Public disagreement at {person}/{a}/{kind}: {prediction}"
                    )
                measurements[kind] = {"decision": prediction, "canvases": canvases}
            rows.append(
                {
                    "person": person,
                    "frames": [a, b],
                    "truth": r["truth"],
                    "measurements": measurements,
                }
            )
    if runs or len(rows) != len(archived["rows"]):
        raise ValueError("The full source cohort is required")
    write_json(
        out,
        {
            "config_sha256": sha256(CONFIG),
            "reference_sha256": sha256(reference),
            "version": definition.check_version,
            "matched_repetitions": len(rows),
            "scope": "Original phone keypoints, offline phase and cycle boundaries, two side-selection methods. Each admissible canvas goes through public process/flush.",
            "rows": rows,
        },
    )
    print(len(rows), definition.check_version)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    run(parser.parse_args().out)
