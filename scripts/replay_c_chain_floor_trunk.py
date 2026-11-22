"""Refit each held person's models and replay the native poses through the public C engine."""

import argparse
import hashlib
import json
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

import numpy as np
from capture_c_ear_heel_chain import EXTERNAL, load
from capture_c_floor_contours import all_segments
from capture_c_floor_relative_depth import (
    external_identity,
    external_inputs,
    load_depths,
)
from fit_c_floor_chain import fit_bundle, training_material
from replay_c_native_floor import (
    closing_input,
    enriched_inputs,
    public_closed,
    public_final,
)
from report_c_effectiveness import subject_interval, summarize
from study_c_external_floor_panels import EVIDENCE, LABEL, floor
from study_c_floor_sustained_trunk import BASE, OLD_FEATURES, fit_grouped
from study_c_trunk_frame_transfer import actual_floors, fit_parameters

from movesight.coaching._core.rules import floor_chain, floor_phase_trunk, floor_trunk
from movesight.coaching.registry import definitions

PLAN = floor.ROOT / "configs/c_floor_chain_publication.json"
PROFILE = floor.ROOT / "configs/experimental_chain_floor_trunk.json"
LOCK = EVIDENCE / "floor_directional_chain.json"
ITEM = "pushup_trunk_control"


def sources(name):
    if name == "mendeley":
        return all_segments(with_closing=True), load_depths(
            EVIDENCE / "floor_relative_depths.jsonl.gz"
        )
    review, poses, _ = EXTERNAL[name]
    review, poses = EVIDENCE / review, EVIDENCE / poses
    prefix = {"ucf_target": "ucf_hip_group_depths", "kaggle": "kaggle_new_depths"}.get(
        name, name + "_relative_depths"
    )
    return (
        external_inputs(review, poses, with_closing=True),
        load_depths(
            EVIDENCE / (prefix + ".jsonl.gz"), external_identity(review, poses)
        ),
    )


def params(held, grouped, original, setup, material):
    g = [r for r in grouped if r["group"] != held]
    strength, confidence = setup[held]
    model = fit_grouped(g, "trunk", strength)["trunk"]
    scaler, mid, people = fit_parameters([r for r in original if r["person"] != held])
    if (
        held in people
        or model["classes"] != list(mid.classes_)
        or model["classes"] != ["pike", "sag", "straight"]
    ):
        raise ValueError("Invalid earlier-stage fold")
    return (
        {
            "CENTER": model["center"],
            "SCALE": model["scale"],
            "WEIGHTS": model["coefficients"],
            "BIAS": model["intercept"],
            "MIN_CLASS_PROBABILITY": confidence,
        },
        {
            "CENTER": scaler.mean_.tolist(),
            "SCALE": scaler.scale_.tolist(),
            "WEIGHTS": mid.coef_.tolist(),
            "BIAS": mid.intercept_.tolist(),
        },
        fit_bundle(material, held),
    )


def compact(check):
    return {
        "verdict": check.verdict,
        "reason": check.reason_code,
        "evidence_ms": [check.start_ms, check.end_ms],
        "metrics": {m.code: m.value for m in check.metrics},
    }


def replay(ctx, pairs, close, cfg, next_input):
    stopped = public_final(ctx, pairs, close, cfg, ITEM)
    record = compact(stopped)
    if next_input is None:
        record["observable_closing_frame"] = False
    else:
        final, requests = public_closed(ctx, pairs, close, cfg, next_input)
        normal = next(c for c in final.checks if c.check_id == ITEM)
        if normal != stopped:
            raise ValueError("Final posture differs on frame and boundary closure")
        record["observable_closing_frame"] = True
        record["closing_feedback"] = [f.template_id for f in requests]
    return record


def run(out):
    cfg = floor.load_config(PROFILE)
    if definitions(cfg)[ITEM].check_version != "1.9.0":
        raise ValueError("Unexpected public check definition")
    expected = floor.read(LOCK)["rows"]
    material = training_material()
    regenerated = fit_bundle(material)
    for name in ("whole", "control", "chain"):
        for (a, u), (b, v) in zip(
            regenerated[name], floor_chain.MODELS[name], strict=True
        ):
            np.testing.assert_allclose((a, *u), (b, *v), atol=1e-9, rtol=1e-10)
    np.testing.assert_allclose(
        regenerated["offset"], floor_chain.MODELS["offset"], atol=1e-12, rtol=0
    )
    grouped = [r for r in floor.read(OLD_FEATURES) if r["cohort"] == "mendeley"]
    original = actual_floors()
    setup = floor.read(BASE)["folds"]["trunk"]
    people = sorted({r["person"] for r in expected["mendeley"]})
    models = {p: params(p, grouped, original, setup, material) for p in people}
    hashes = {
        p: hashlib.sha256(json.dumps(m, sort_keys=True).encode()).hexdigest()
        for p, m in models.items()
    }
    results, tables, mismatches = {}, {}, []
    for name, rows in expected.items():
        lookup = {(r["clip"], *r["frames"]): r for r in rows}
        tracks, depths = sources(name)
        extra = load(name)
        findings = []
        for _, key, clip, frames, _ in tracks:
            ref = lookup.pop((key, frames[0][0], frames[-2][0]))
            ctx, pairs, close = enriched_inputs(key, frames, clip, cfg, extra, depths)
            next_input = closing_input(frames[-1], clip, pairs[-1])

            row = {
                k: ref[k]
                for k in (
                    "clip",
                    "frames",
                    "person",
                    "label",
                    "overlap",
                    "duration_seconds",
                )
            }
            row.update(
                release=replay(ctx, pairs, close, cfg, next_input),
                reference_prediction=ref["predictions"]["agreement"],
                native_interval_ms=[close.start_ms, close.end_ms],
            )
            if name == "mendeley":
                group, phase, chain = models[ref["person"]]
                # These research-only substitutions inject numerical parameters.
                # Classification, gating and final event delivery run in the public engine.
                with ExitStack() as scoped:
                    scoped.enter_context(patch.multiple(floor_trunk, **group))
                    scoped.enter_context(patch.multiple(floor_phase_trunk, **phase))
                    scoped.enter_context(patch.object(floor_chain, "MODELS", chain))
                    row["held"] = replay(ctx, pairs, close, cfg, next_input)
            tested = row.get("held", row["release"])["verdict"]
            if tested != row["reference_prediction"]:
                mismatches.append(
                    {
                        "panel": name,
                        "clip": key,
                        "frames": row["frames"],
                        "public": tested,
                        "expected": row["reference_prediction"],
                    }
                )
            findings.append(row)
        if lookup:
            raise ValueError("Registered repetitions missing in public replay")
        results[name] = findings
        tables[name] = {}
        for mode in ("held", "release") if name == "mendeley" else ("release",):
            subset = [r for r in findings if not r["overlap"]]
            obs = [
                (
                    LABEL[r["label"]],
                    r[mode]["verdict"],
                    r["duration_seconds"],
                    r["person"],
                )
                for r in subset
            ]
            table = summarize(obs)
            if mode == "held":
                table["interval"] = subject_interval(obs)
            tables[name][mode] = table
        print(
            name,
            len(findings),
            {m: v["macro_f1"] for m, v in tables[name].items()},
            flush=True,
        )
    floor.write_json(
        out,
        {
            "config_hash": cfg.digest(),
            "version": "1.9.0",
            "plan_sha256": floor.sha256(PLAN),
            "locked_comparison_sha256": floor.sha256(LOCK),
            "fold_parameter_sha256": hashes,
            "rows": results,
            "tables": tables,
            "public_differences": mismatches,
        },
    )
    if mismatches:
        raise ValueError(
            f"{len(mismatches)} native public differences: {mismatches[:8]}"
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", required=True, type=Path)
    args = p.parse_args()
    if args.out.exists():
        raise FileExistsError(args.out)
    run(args.out)
