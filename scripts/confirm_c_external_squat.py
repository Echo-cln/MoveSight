"""Screen optical knee references and test a frozen frontal camera model on new people."""

import argparse
from collections import Counter
from pathlib import Path

import numpy as np

from c_squat_optical_pelvis import capture_reference, pelvis_gaps
from confirm_c_capital10_phone_knees import phone, view_clock
from fetch_c_external_motion import EVIDENCE, EXTENSION, PLAN
from study_c_dual_squat import DIMS, optical_markers, smooth, valleys_and_cycles
from study_c_frontal_knee_alignment import RULES
from study_c_profile_knee_transfer import clock, pixel_joints
from study_c_projected_knee_motion import (
    auxiliary,
    collected,
    design,
    detector_residuals,
)
from study_c_paired_leg_training import score
from study_c_side_pushups import load_config, read, sha256, write_json
from study_c_signed_knee_state import (
    balanced_samples,
    decide,
    fit_classifiers,
    observations,
    probabilities,
)
from study_c_temporal_optical_knees import signed_comparison


def optical_data(cache, record, seconds):
    path = cache / record["member"]
    if sha256(path) != record["sha256"]:
        raise ValueError("Optical input changed")
    pelvis, knees, ankles = optical_markers(path, seconds)
    height = pelvis[:, :, 1].mean(axis=1) - ankles[:, :, 1].mean(axis=1)
    signals, _ = pelvis_gaps(pelvis * 1000, knees * 1000, ankles * 1000, up=1)
    return signals, height


def select_people(people, screens):
    errors = [p for p in people if screens[p]["counts"].get("fail", 0)]
    controls = [
        p for p in people if p not in errors and screens[p]["counts"].get("pass", 0)
    ]
    return errors + controls[:2]


def screen(cache, manifest, output):
    plan, sources = read(PLAN), read(manifest)
    stage = sources.get("stage")
    settings = read(EXTENSION)["stages"][stage] if stage else None
    people = settings["people"] if stage else plan["capital_people"]
    seconds = settings["seconds"] if stage else plan["capital_seconds"]
    if (
        sources["plan_sha256"] != sha256(PLAN)
        or (stage and sources.get("stage_sha256") != sha256(EXTENSION))
        or set(sources["members"]) | set(sources.get("not_acquired", [])) != set(people)
    ):
        raise ValueError("Optical selection changed")
    rules = load_config(RULES).rules
    screens = {}
    for person in people:
        if person not in sources["members"]:
            screens[person] = dict(
                status="not acquired within source budget", counts={}, rows=[]
            )
            continue
        record = sources["members"][person]
        signals, height = optical_data(cache, record, seconds)
        try:
            _, cycles = valleys_and_cycles(smooth(height[::4]))
            status = "complete"
        except ValueError as exc:
            cycles, status = [], str(exc)
        rows = []
        for a, t, b in cycles:
            lo, hi = a * 4, (b + 1) * 4 - 1
            if stage and lo < settings["after"][person] * 120:
                continue
            result, _, _ = capture_reference(signals, lo, hi, 120, rules)
            rows.append({"frames": [lo, hi], "turn": t * 4, **result["anatomical"]})
        counts = dict(Counter(r["agreement"]["verdict"] for r in rows))
        screens[person] = dict(
            source_sha256=record["sha256"], status=status, counts=counts, rows=rows
        )
        print(person, status, counts, flush=True)
    take = select_people(people, screens)
    if stage:
        take = [p for p in people if screens[p]["counts"].get("fail", 0)]
    write_json(
        output,
        dict(
            plan_sha256=sha256(PLAN),
            source_sha256=sha256(manifest),
            people=screens,
            take_front=take,
            **({"stage": stage} if stage else {}),
        ),
    )
    print("Front phones:", take, flush=True)


def fit_previous(extension, phones, rules, held=None):
    trials = observations(extension, phones, rules)
    items, _ = collected(rules)
    errors = detector_residuals(rules)
    trials = [r for r in trials if r["person"] != held]
    rx, ry, rw, _ = balanced_samples(trials)
    panels, _ = auxiliary(items, errors, held or "__external__")
    x, y, w, _ = balanced_samples(panels["clean"])
    weights = np.r_[0.5 * rw, 0.5 * w * rw.sum() / w.sum()]
    models = {
        "camera": fit_classifiers(rx, ry, rw, ("fourier",))["fourier"],
        "clean": fit_classifiers(
            np.vstack((rx, x)), np.r_[ry, y], weights, ("fourier",)
        )["fourier"],
    }
    return models, sorted({r["person"] for r in trials})


def evaluate(cache, extension, phones, manifest, screening, front_manifest, out):
    plan, screens, front = read(PLAN), read(screening), read(front_manifest)
    stage = screens.get("stage")
    settings = read(EXTENSION)["stages"][stage] if stage else None
    seconds = settings["seconds"] if stage else plan["capital_seconds"]
    if (
        screens["plan_sha256"] != sha256(PLAN)
        or screens["source_sha256"] != sha256(manifest)
        or front["plan_sha256"] != sha256(PLAN)
        or stage != front.get("stage")
        or (stage and front.get("stage_sha256") != sha256(EXTENSION))
        or set(front["members"]) != set(screens["take_front"])
    ):
        raise ValueError("Phone or optical selection changed")
    rules = load_config(RULES).rules
    full_fit, donors = fit_previous(extension, phones, rules)
    optical = read(manifest)["members"]
    clocks, rows, training = {}, [], {}
    for person in screens["take_front"]:
        who = "Capital/" + person
        if who in donors:
            models, training[person] = fit_previous(extension, phones, rules, held=who)
        else:
            models, training[person] = full_fit, donors
        if who in training[person]:
            raise ValueError("Test phone participant entered camera training")
        source = front["members"][person]
        path = cache / source["member"]
        if sha256(path) != source["sha256"]:
            raise ValueError("Phone source changed")
        raw = phone(path, person, "front", seconds)
        signals, height = optical_data(cache, optical[person], seconds)
        qa, matches = view_clock(raw, height, rules)
        cycles = screens["people"][person]["rows"]
        used = set()
        for a, b, lo, hi, turn in matches:
            if stage and lo < settings["after"][person] * 120:
                continue
            subset = [
                j
                for j, cycle in enumerate(cycles)
                if cycle["frames"][0] <= turn <= cycle["frames"][1]
            ]
            if len(subset) > 1 or (subset and subset[0] in used):
                raise ValueError("Optical cycle assigned twice")
            used.update(subset)
            t = clock(a, b)
            ref, marked, _ = capture_reference(signals, lo, hi, 120, rules)
            agreement = ref["anatomical"]["agreement"]
            xy, valid = pixel_joints(raw[a : b + 1], DIMS[-1], False)
            x = design(np.where(valid[:, :, None], xy, np.nan))
            methods = {}
            for name, model in models.items():
                probs = probabilities(model, x)
                for cutoff in (0.60, 0.80):
                    decision = decide(probs, t, cutoff, rules)
                    methods[f"{name}/{cutoff:.2f}"] = {
                        **decision,
                        **signed_comparison(decision, marked[::4], t, rules),
                    }
            rows.append(
                dict(
                    person="Capital/" + person,
                    frames=[a, b],
                    optical_frames=[lo, hi],
                    optical_turn=turn,
                    optical_cycle=subset[0] if subset else None,
                    reference=agreement["verdict"],
                    signed_reference=agreement["windows"],
                    methods=methods,
                )
            )
        clocks[person] = dict(
            qa=qa, unmatched_optical_cycles=sorted(set(range(len(cycles))) - used)
        )
        print(person, "clock", qa["accepted"], len(matches), flush=True)
    tables = {}
    for name in ("camera/0.60", "camera/0.80", "clean/0.60", "clean/0.80"):
        batch = [{**r, name: r["methods"][name]} for r in rows]
        tables[name] = score(batch, name)
        tables[name]["errors_with_emitted_same_side_run"] = sum(
            r["reference"] == "fail"
            and r[name]["decision"] == "fail"
            and r[name]["sustained_same_side"]
            for r in batch
        )
        print(name, tables[name], flush=True)
    write_json(
        out,
        dict(
            plan_sha256=sha256(PLAN),
            screen_sha256=sha256(screening),
            front_manifest_sha256=sha256(front_manifest),
            camera_training_people=donors,
            clocks=clocks,
            rows=rows,
            tables=tables,
            **(
                {"training_by_test_participant": training}
                if stage == "additional"
                else {}
            ),
        ),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("task", choices=("screen", "evaluate"))
    p.add_argument("--cache", type=Path, required=True)
    p.add_argument(
        "--optical", type=Path, default=EVIDENCE / "capital_new_optical_sources.json"
    )
    p.add_argument("--screen", type=Path, default=EVIDENCE / "capital_new_screen.json")
    p.add_argument(
        "--front", type=Path, default=EVIDENCE / "capital_new_phone_sources.json"
    )
    p.add_argument("--previous-optical", type=Path)
    p.add_argument("--previous-phones", type=Path)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    if args.out.exists():
        raise FileExistsError(args.out)
    if args.task == "screen":
        screen(args.cache, args.optical, args.out)
    else:
        evaluate(
            args.cache,
            args.previous_optical,
            args.previous_phones,
            args.optical,
            args.screen,
            args.front,
            args.out,
        )
