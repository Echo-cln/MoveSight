"""Verify C 1.8.0 against a first-party reference fit and held-person predictions."""

import argparse
from dataclasses import replace
from pathlib import Path
from statistics import median

import numpy as np
from prepare_c_floor_unused_windows import EVIDENCE, ROOT, inventory
from replay_c_grouped_range import public_final
from study_c_grouped_floor import score, truth_binary
from study_c_trunk_frame_transfer import actual_floors, fit, fit_parameters, vector
from study_c_upper_arm import clips, floor

from movesight.coaching._core.rules import floor_phase_trunk as runtime
from movesight.coaching._core.rules.side_view import _observe
from movesight.coaching.registry import definitions

PLAN = ROOT / "configs/c_floor_midpoint_release.json"
INDEX = EVIDENCE / "floor_unused_index.json"
REVIEW = EVIDENCE / "floor_unused_review.json"
PROFILE = ROOT / "configs/experimental_phase_floor_trunk.json"
STUDY = EVIDENCE / "floor_sustained_trunk.json"
FROZEN = EVIDENCE / "floor_supplement.json"


def queries():
    for panel, clip_id, person, clip, frames, refs, offset in clips():
        cohort = "mmfit" if panel == "mmfit" else "original"
        group = f"mmfit/{person}" if panel == "mmfit" else f"mendeley/{person}"
        for ref in refs:
            yield cohort, clip_id, group, clip, frames, ref, offset
    picks = {r["alias"]: r for r in floor.read(INDEX)["rows"]}
    sources, _ = inventory()
    for r in floor.read(REVIEW)["rows"]:
        if r["first"] is not None:
            picked = picks[r["alias"]]
            key = picked["clip"]
            clip, _, frames = sources[key]
            yield "unused", key, picked["group"], clip, frames, r, 0


def make_context(clip_id, cfg):
    return floor.SetContext(
        clip_id,
        "set",
        1,
        "pushup",
        "manual",
        "pushup_side_v1",
        floor.CHECKS,
        cfg.digest(),
        "offline",
    )


def compare_features(pairs, close, rules, full):
    selected = runtime.midpoint_features(pairs, close, rules, _observe)
    if selected is None:
        return None
    measured, joints = selected
    poses = {p.meta.t_ms: p for p, _ in pairs}
    for stamp, values in measured:
        p = poses[stamp]
        raw = [p.landmarks[j] for j in joints]
        independent = vector(
            [(j.x, j.y, j.visibility, j.presence) for j in raw],
            (p.meta.width, p.meta.height),
        )
        np.testing.assert_allclose(values, independent, rtol=0, atol=1e-12)
        if abs(runtime.error_probability(values) - full(independent)) > 1e-10:
            raise ValueError("Portable and independently fit probabilities disagree")
    return measured


def summarise(rows):
    def scores(rs):
        tr = truth_binary([r["label"] for r in rs], "straight")
        return {
            k: score(tr, [r[k] for r in rs], ("pass", "fail"))
            for k in ("held_17", "held_18", "public_17", "public_18")
        }

    return {
        "metrics": scores(rows),
        "without_021": scores([r for r in rows if r["person"] != "mendeley/21"]),
        "rows": rows,
    }


def run(out):
    if out.exists():
        raise FileExistsError(out)
    old = actual_floors()
    scale, model, people = fit_parameters(old)
    if list(model.classes_) != ["pike", "sag", "straight"]:
        raise ValueError("Class order mismatch")
    for stored, fitted in (
        (runtime.CENTER, scale.mean_),
        (runtime.SCALE, scale.scale_),
        (runtime.WEIGHTS, model.coef_),
        (runtime.BIAS, model.intercept_),
    ):
        np.testing.assert_allclose(stored, fitted, rtol=0, atol=1e-10)
    full, _ = fit(old)
    held = {}
    for person in {r["person"] for r in old}:
        held[person], used = fit([r for r in old if r["person"] != person])
        if person in used:
            raise ValueError("Query person included in frame fit")
    study = floor.read(STUDY)["panels"]
    bases = {
        (k, r["clip"], r["frames"][0]): r["original"]
        for k, v in study.items()
        for r in v["rows"]
    }
    bases.update(
        {
            ("mmfit", r["clip"], r["first"]): r["trunk_final"]
            for r in floor.read(FROZEN)["rows"]
            if r["cohort"] == "mmfit"
        }
    )
    cfg = floor.load_config(PROFILE)
    prev = floor.load_config(ROOT / "configs/experimental_grouped_floor_trunk.json")
    if definitions(cfg)["pushup_trunk_control"].check_version != "1.8.0":
        raise ValueError("Incorrect check version")
    geometry = replace(prev.rules, pushup_trunk_grouped_supplement=False)
    result = {"original": [], "unused": [], "mmfit": []}
    for cohort, clip_id, person, clip, frames, ref, offset in queries():
        first, last = ref["first"], ref["last"]
        public = {}
        for name, config in (("public_17", prev), ("public_18", cfg)):
            ctx = make_context(clip_id, config)
            _, pairs, close = floor.rep_inputs(
                frames, clip, first - offset, last - offset, ctx, config, 1
            )
            public[name] = public_final(
                ctx, pairs, close, config, "pushup_trunk_control"
            )
        old_check, new_check = public.values()
        geometric = floor.evaluate_checks(pairs, close, ctx, geometry)[1]
        observed = compare_features(pairs, close, cfg.rules, full)
        is_eligible = (
            observed is not None
            and geometric.reason_code == "UNRESOLVED_DOWNWARD_HIP_OFFSET"
        )
        held_base = bases.pop((cohort, clip_id, first))
        if observed is None:
            full_p = held_p = None
        else:
            full_p = median(full(x) for _, x in observed)
            predictor = full if cohort == "mmfit" else held[person]
            held_p = median(predictor(x) for _, x in observed)
        expected = (
            "fail"
            if old_check.verdict == "unknown" and is_eligible and full_p >= 0.5
            else old_check.verdict
        )
        if new_check.verdict != expected:
            raise ValueError(
                f"Public closed-cycle mismatch: {cohort}/{clip_id}/{first}"
            )
        held_final = (
            "fail"
            if held_base == "unknown" and is_eligible and held_p >= 0.5
            else held_base
        )
        result[cohort].append(
            {
                "person": person,
                "clip": clip_id,
                "frames": [first, last],
                "label": ref["trunk"],
                "time_ms": [close.start_ms, close.end_ms],
                "geometric_reason": geometric.reason_code,
                "observable_midpoints_ms": [t for t, _ in observed] if observed else [],
                "held_17": held_base,
                "held_18": held_final,
                "held_error_probability": held_p,
                "public_17": old_check.verdict,
                "public_18": new_check.verdict,
                "full_error_probability": full_p,
                "public_reason": new_check.reason_code,
                "public_evidence_ms": [new_check.start_ms, new_check.end_ms],
            }
        )
    if bases or [len(result[k]) for k in ("original", "unused", "mmfit")] != [
        132,
        28,
        6,
    ]:
        raise ValueError("Incomplete closed-cycle replay")
    report = {k: summarise(v) for k, v in result.items()}
    floor.write_json(
        out,
        {
            "sha256": {
                p.name: floor.sha256(p) for p in (PLAN, INDEX, REVIEW, STUDY, FROZEN)
            },
            "config_digest": cfg.digest(),
            "full_fit_people": people,
            "panels": report,
        },
    )
    for k, p in report.items():
        s = p["metrics"]["held_18"]
        print(k, s["macro_f1"], s["confusion"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    run(parser.parse_args().out)
