"""Rebuild the six-item research scoreboard from published per-repetition evidence."""

import argparse
import json
import random
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "docs/C/evidence"
TARGET = 0.85


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def subject_interval(rows, draws=3000):
    """Resample subjects with replacement, preserving complete within-subject outcome counts."""
    rng = random.Random(851119)
    subjects = sorted({p for _, _, _, p in rows})
    counts = []
    for person in subjects:
        g = Counter((t, v) for t, v, _, p in rows if p == person)
        counts.append(
            tuple(
                g[t, v] for t in ("pass", "fail") for v in ("pass", "fail", "unknown")
            )
        )
    values = []
    for _ in range(draws):
        tp, fp, up, miss, tn, un = map(
            sum, zip(*rng.choices(counts, k=len(counts)), strict=True)
        )
        if not tp + fp + up or not tn + miss + un:
            continue
        values.append(
            (2 * tp / (2 * tp + miss + fp + up) + 2 * tn / (2 * tn + fp + miss + un))
            / 2
        )
    values.sort()
    # Nearest empirical percentile. Draws lacking one truth class have undefined macro-F1.
    limits = (
        [values[round((len(values) - 1) * q)] for q in (0.025, 0.975)]
        if values
        else None
    )
    return {
        "seed": 851119,
        "resamples": draws,
        "with_both_classes": len(values),
        "percentile_95": limits,
    }


def summarize(rows):
    """Rows contain reference, prediction, original duration in seconds and subject."""
    report = {}
    for label in ("fail", "pass", "unknown"):
        report[label] = dict(
            Counter(pred for truth, pred, _, _ in rows if truth == label)
        )
    for truth, pred, sec, person in rows:
        if truth not in report or pred not in report or sec <= 0 or not person:
            raise ValueError("Invalid input to the research scoreboard")
    known = sum(sum(report[t].values()) for t in ("pass", "fail"))
    rejected = sum(report[t].get("unknown", 0) for t in ("pass", "fail"))

    def metrics(label, other):
        votes = report[label]
        total = sum(votes.values())
        correct = votes.get(label, 0)
        false = report[other].get(label, 0)
        missed = total - correct
        return {
            "support": total,
            "people": len({p for t, _, _, p in rows if t == label}),
            "precision": correct / (correct + false) if correct + false else None,
            "recall": correct / total if total else None,
            "f1": 2 * correct / (2 * correct + false + missed) if total else None,
            "abstentions": votes.get("unknown", 0),
            "abstention_rate": votes.get("unknown", 0) / total if total else None,
        }

    cls = {t: metrics(t, o) for t, o in (("pass", "fail"), ("fail", "pass"))}
    controls = cls["pass"]["support"]
    valid_seconds = sum(sec for t, _, sec, _ in rows if t == "pass")
    fp = report["pass"].get("fail", 0)
    a, b = (cls[t]["f1"] for t in ("pass", "fail"))
    return {
        "all_repetitions": len(rows),
        "subjects": len({p for _, _, _, p in rows}),
        "known_reference": known,
        "unknown_reference": sum(report["unknown"].values()),
        "confusion": report,
        "classes": cls,
        "macro_f1": None if a is None or b is None else 0.5 * (a + b),
        "coverage": 1 - rejected / known if known else None,
        "false_positive": fp,
        "false_positive_rate": fp / controls if controls else None,
        "rejected_known": rejected,
        "wrong_pass": report["fail"].get("pass", 0),
        "known_control_seconds": valid_seconds,
        "false_corrections_per_minute_of_rated_control_intervals": 60
        * fp
        / valid_seconds
        if valid_seconds
        else None,
    }


def pooled_floor(range_rows, trunk_rows):
    """Pool each distinct repetition once, preserving its subject, original clock and both labels."""
    def key(r):
        return r["clip"], *r["frames"]

    ranges = {key(r): r for r in range_rows}
    if len(ranges) != len(range_rows):
        raise ValueError("Repeated floor range interval")
    series = {"range_1_6": [], "trunk_1_8": []}
    subtypes = {}
    labels = {"sag": "fail", "pike": "fail", "straight": "pass", "unknown": "unknown"}
    for r in trunk_rows:
        arm = ranges.pop(key(r), None)
        if arm is None or (arm["person"], arm["panel"]) != (r["person"], r["panel"]):
            raise ValueError("Unpaired floor interval, panel or subject")
        duration, person = r["duration_seconds"], r["person"]
        series["range_1_6"].append((arm["truth"], arm["prior"], duration, person))
        series["trunk_1_8"].append((labels[r["label"]], r["prior"], duration, person))
        subtypes.setdefault(r["label"], Counter())[r["prior"]] += 1
    if ranges:
        raise ValueError("Missing floor trunk interval")
    return {
        **{
            item: {**summarize(observations), "person_resampled_metric": subject_interval(observations)}
            for item, observations in series.items()
        },
        "trunk_subtypes": {k: dict(v) for k, v in subtypes.items()},
    }


def new_frontal_confirmation(e):
    first = read(e / "sumedipose_optical.json")
    phase = read(e / "sumedipose_motion_phase.json")
    photos = read(e / "sumedipose_frontal_sources.json")
    screen = read(e / "capital_complete_motion_tails.json")
    tail = read(e / "capital_paired_full_tail.json")
    second = read(e / "capital_second_paired_tail.json")
    retrained = read(e / "knee_new_front_training.json")
    cuts = read(e / "knee_standing_score_limits.json")
    amounts = {
        "sumedipose_first_optical": first["new_optical_bytes"],
        "sumedipose_additional_optical": phase["this_stage_bytes"],
        "sumedipose_camera_and_clock": photos["new_camera_bytes"],
        "capital_training_excluded_optical": screen["source_bytes_added"],
        "capital_08_paired_tail": tail["source_bytes_added"],
        "capital_06_paired_tail": second["source_bytes_added"],
    }
    totals = list(amounts.values())
    if (sum(totals[:3]) != photos["total_new_tranche_bytes"]
            or sum(totals[:4]) != screen["total_tranche_bytes"]
            or sum(totals[:5]) != tail["total_tranche_bytes"]
            or sum(totals) != second["total_tranche_bytes"]):
        raise ValueError("Public source byte receipts disagree across acquisition stages")
    limit = read(ROOT / "configs/c_sumedipose_frontal_confirmation.json")["new_public_data_allowance_bytes"]
    if sum(totals) > limit:
        raise ValueError("Additional source budget exceeded")
    gate = read(e / "knee_frontal_motion_gate.json")
    return {
        "budget": {"limit": limit, "used": sum(totals), "remaining": limit - sum(totals),
                   "breakdown": amounts, "earlier_pilot_bytes_reused": first["reused_pilot_bytes"]},
        "sumedipose_motion_phase": {"people": len({t["person"] for t in phase["trials"]}),
                                    "recordings": len(phase["trials"]), "counts": phase["reference_counts"]},
        "sumedipose_s14_external": read(e / "sumedipose_frontal_scores.json")["tables"],
        "capital_new_subjects": {"people": len(screen["optical_screening"]),
            "counts": dict(Counter(c["whole"]["verdict"] for p in screen["optical_screening"].values() for c in p["cycles"])),
            "new_error_people": screen["new_error_people"]},
        "capital_08_tail": {"optical": tail["complete_optical_tail_counts"], "phone_paired": len(tail["paired_rows"]),
                            "unpaired_optical_errors": tail["unmatched_optical_error_cycles"], "tables": tail["tables"]},
        "capital_06_tail": {"phone_paired": len(second["paired_rows"]["augmented"]), "tables": second["tables"]},
        "camera_motion_gate_original_panel": gate["tables"]["all"],
        "training_with_new_real_cameras": retrained["tables"],
        "short_errors_added_to_training": {
            variant: {
                panel: rows["mixed_full_calibrated"]
                for panel, rows in read(e / filename)["tables"].items()
            }
            for variant, filename in (
                ("raw", "knee_short_front_training.json"),
                ("standing", "knee_standing_front_training.json"),
            )
        },
        "standing_alternative_cutoffs": {
            "other_people_two_class_calibration": cuts["tables"],
            "retrospective_common_cutoff_original_only": cuts["retrospective_common_limit_original_only"],
        },
        "ui_kinect_vicon_external": read(e / "knee_opposite_sides.json")["tables"]["all"],
        "kinect_assisted_training_rgb_held": read(e / "knee_depth_sensor_training.json")["tables"]["all"],
    }


def build(base=BASE):
    e = base / "effectiveness"
    grouped = read(e / "floor_supplement.json")
    rows = [r for r in grouped["rows"] if r["cohort"] == "mendeley"]
    band = read(e / "knee_group_transfer.json")
    depth = read(e / "thigh_transfer.json")["capital_phone"]
    torso = read(e / "knee_torso.json")["torso"]["ui_native_pitch"]
    scan_replay = read(e / "move4d_public_torso.json")
    external_hips = read(e / "external_floor_hips.json")
    timed_fms = read(e / "fms_timed_depth.json")
    trunk_fms = read(e / "fms_trunk_frames.json")
    frame_transfer = read(e / "fms_trunk_nested.json")
    four_cameras = read(e / "fms_four_rgb.json")
    frontal_stance = read(e / "frontal_stance_geometry.json")
    native_knees = read(e / "native_knee_duration.json")
    crosscalibration = read(e / "front_knee_crosscalibration.json")
    endpoints = {}
    for name in ("four_endpoint_knees", "four_endpoint_scaled"):
        source = read(e / (name + ".json"))
        methods = {}
        for method in ("same_device", "cross_device"):
            windows = [w for r in source["fms"] for w in r["methods"][method]["windows"]]
            methods[method] = {
                "windows": len(windows),
                "both_observable_frames": sum(w["both_observable_frames"] for w in windows),
                "both_same_side_frames": sum(w["both_same_side_frames"] for w in windows),
                "confirmed_windows": sum(bool(w["both_same_side_runs"]) for w in windows),
            }
        endpoints[name] = {"four_fms": methods, "kinect_against_vicon": source["ui"]["metrics"]["verdict"]}
    posture = read(e / "fms_posture_features.json")
    optical_transfer = read(e / "vicon_angle_transfer.json")
    sym = read(e / "symmetry_fit.json")
    durations = {}
    for panel in ("reviewed", "confirmation"):
        for r in read(base / "camera_followup" / f"ui_{panel}.json")["trials"]:
            key = r["form"], r["rep"], r["person"]
            if key in durations:
                raise ValueError("Repeated UI-PRMD trial")
            durations[key] = (r["optical_measurement"]["frames"] - 1) / 100.0
    front = {
        (r["clip"], r["first"]): (r["last"] - r["first"]) / 30
        for r in read(base / "camera_followup/frontal_results.json")["rows"]
    }
    items = {}

    def add(name, series, expected, source, scope):
        s = summarize(series)
        if (
            s["confusion"] != expected["confusion"]
            or s["known_reference"] != expected["known"]
            or s["macro_f1"] != expected["macro_f1"]
        ):
            raise ValueError("Source metric disagreement for " + name)
        items[name] = {
            "source": source,
            "scope": scope,
            "meets_numeric_target_in_this_panel": s["macro_f1"] is not None
            and s["macro_f1"] >= TARGET,
            "person_resampled_metric": subject_interval(series),
            **s,
        }

    add(
        "previous_squat_depth",
        [
            (
                r["truth"],
                r["prediction"],
                (r["frames"][1] - r["frames"][0]) / 30,
                r["group"],
            )
            for r in depth["rows"]
        ],
        depth["fixed_rule"],
        "thigh_transfer.json/capital_phone",
        "Original side smartphone, consensus of three optical hip definitions; parallel thigh depth target.",
    )
    previous_depth = items.pop("previous_squat_depth")
    transfer = read(e / "fms_confirm_to_capital.json")
    public = read(e / "expert_depth_public.json")
    series = []
    for r, q in zip(transfer["rows"], public["rows"], strict=True):
        pred = r["predictions"]["per_rep_fitted_band"]
        if (r["person"], r["frames"], r["truth"], pred) != (
            q["person"],
            q["frames"],
            q["truth"],
            q["measurements"]["per_rep"]["decision"],
        ):
            raise ValueError("Public depth replay differs from held-source predictions")
        series.append(
            (r["truth"], pred, (r["frames"][1] - r["frames"][0]) / 30, r["person"])
        )
    m = summarize(series)
    if m != transfer["metrics"]["per_rep_fitted_band"]:
        raise ValueError("Optical depth report does not rebuild")
    items["squat_depth"] = {
        **m,
        "source": "fms_confirm_to_capital.json/metrics/per_rep_fitted_band",
        "scope": "Original side phone vs independent optical parallel depth. The offset was fitted only on FMS expert keyframes. Both confirmed parallel trials belong to subject 02. Fresh FMS subjects separately scored below the research target.",
        "meets_numeric_target_in_this_panel": m["macro_f1"] >= TARGET,
        "person_resampled_metric": subject_interval(series),
    }
    keyframes = read(e / "fms_confirmed_depth.json")
    add(
        "squat_knee_alignment",
        [
            (r["truth"], r["leave_source"], (r["last"] - r["first"]) / 30, r["group"])
            for r in band["rows"]
            if r["source"] == "true_frontal"
        ],
        band["cohorts"]["true_frontal"]["leave_source"],
        "knee_group_transfer.json/cohorts/true_frontal/leave_source",
        "Thresholds fit exclusively on EC3D subjects, tested on frontal REHAB26. Two earlier confirmed supports per subject and setup, excluded from scoring. Public replay matches all transferred outcomes; the original fixed-band replay uses the same 41 queries.",
    )
    add(
        "squat_symmetry_rep_classifier",
        [
            (r["truth"], r["leave_group"], front[tuple(r["rep"])], r["group"])
            for r in sym["rows"]
            if r["source"] == "rehab"
        ],
        sym["cohorts"]["rehab"]["leave_group"],
        "symmetry_fit.json/cohorts/rehab/leave_group",
        "Frontal RGB with OptiTrack, subject-held-out candidate. The deployed experimental guard abstains on all 31.",
    )
    previous_symmetry = items.pop("squat_symmetry_rep_classifier")
    continuous = read(e / "continuous_symmetry.json")["methods"]["rgb_to_rgb"]
    timing = read(e / "signed_gap_timing.json")["methods"]["per_leg_rgb_to_rgb"][
        "panels"
    ]["unaltered"]
    series = [
        (r["truth"], r["decision"], (r["frames"][1] - r["frames"][0]) / 30, r["person"])
        for r in continuous["rows"]
    ]
    metric = summarize(series)
    signed_timing = read(e / "frontal_knee_alignment.json")["rgb"]["methods"][
        "image_legs"
    ]
    if any(metric != panel["metrics"] for panel in (continuous, timing, signed_timing)):
        raise ValueError(
            "Signed-angle and localization panels must refer to the same real recordings"
        )
    items["squat_symmetry"] = {
        **metric,
        "source": "continuous_symmetry.json/methods/rgb_to_rgb",
        "scope": "Real frontal RGB vs OptiTrack. Shared per-leg calibration on frames from other captured people, with the original physical cutoffs. All confirmed errors come from one subject. Retrospective research candidate.",
        "meets_numeric_target_in_this_panel": metric["macro_f1"] >= TARGET,
        "person_resampled_metric": subject_interval(series),
        "localized_reference_errors": timing["localized_error_reps"],
        "detected_reference_errors": timing["detected_reference_errors"],
        "localized_same_side_errors": signed_timing["same_side_overlap_reps"],
        "sustained_same_side_errors": signed_timing["sustained_same_side_reps"],
        "same_side_frames_on_detected_errors": signed_timing[
            "same_side_frames_on_reference_errors"
        ],
        "opposite_side_frames_on_detected_errors": signed_timing[
            "opposite_side_frames_on_detected_errors"
        ],
        "optical_active_frames_on_reference_errors": signed_timing[
            "total_active_optical_frames_on_reference_errors"
        ],
        "signed_timing_source": "frontal_knee_alignment.json/rgb/methods/image_legs",
        "timing_source": "signed_gap_timing.json/methods/per_leg_rgb_to_rgb/panels/unaltered",
    }
    add(
        "squat_torso_control",
        [
            (
                r["truth"],
                r["prediction"],
                durations[*r["trial"], r["group"]],
                r["group"],
            )
            for r in torso["rows"]
        ],
        torso["metrics"],
        "knee_torso.json/torso/ui_native_pitch",
        "Reconstructed Kinect versus Vicon, not a side-phone acceptance test.",
    )
    for name, t, normal in (
        ("pushup_range", "range", "pass"),
        ("pushup_trunk_control", "trunk", "straight"),
    ):
        batch = [
            (
                "unknown"
                if r[t] == "unknown"
                else "pass"
                if r[t] == normal
                else "fail",
                r[t + "_final"],
                (r["time_ms"][1] - r["time_ms"][0]) / 1000,
                r["group"],
            )
            for r in rows
        ]
        add(
            name,
            batch,
            grouped["cohorts"]["mendeley"][t],
            "floor_supplement.json/cohorts/mendeley/" + t,
            "Nested participant-separated refits on previously studied ordinary floor videos; one visual reader; trunk combines sag and pike.",
        )
    scan_blocks = {}
    for block, original in scan_replay["metrics"].items():
        rows = [r for r in scan_replay["rows"] if r["block"] == block]
        panel = summarize(
            [
                (
                    r["truth"],
                    r["prediction"],
                    (r["frames"][2] - r["frames"][0]) / 30,
                    r["person"],
                )
                for r in rows
            ]
        )
        if (
            panel["confusion"] != original["confusion"]
            or panel["macro_f1"] != original["macro_f1"]
        ):
            raise ValueError(
                "Public torso scan metrics differ from the archived trials"
            )
        scan_blocks[block] = panel
    external_rows = external_hips["rows"]
    external_blocks = {}
    for field in ("original", "external", "supplement"):
        series = [
            (
                r["reference"],
                r[field],
                (r["time_ms"][1] - r["time_ms"][0]) / 1000,
                r["group"],
            )
            for r in external_rows
        ]
        metric = summarize(series)
        if metric != external_hips["metrics"][field]:
            raise ValueError(
                "External hip transfer differs from the published repetitions"
            )
        external_blocks[field] = {
            **metric,
            "person_resampled_metric": subject_interval(series),
        }
    if (
        external_blocks["original"]["confusion"]
        != items["pushup_trunk_control"]["confusion"]
    ):
        raise ValueError(
            "The hip transfer and native study have different baseline rows"
        )
    previous_floor_trunk = items["pushup_trunk_control"]
    release = read(e / "floor_phase_public.json")["panels"]
    sustained = read(e / "floor_sustained_trunk.json")

    def phase_series(block):
        return [
            ("unknown" if r["label"] == "unknown" else "pass" if r["label"] == "straight" else "fail",
             r["held_18"], (r["time_ms"][1] - r["time_ms"][0]) / 1000, r["person"])
            for r in release[block]["rows"]
        ]

    add("pushup_trunk_control", phase_series("original"), release["original"]["metrics"]["held_18"],
        "floor_phase_public.json/panels/original/metrics/held_18",
        "Opt-in check 1.8.0 on the same Mendeley participant-held primary panel. The correction-only policy was chosen after inspecting the midpoint study. Additional detections occur in participant 021.")
    blind_series = phase_series("unused")
    blind_trunk = summarize(blind_series)
    if blind_trunk["confusion"] != release["unused"]["metrics"]["held_18"]["confusion"]:
        raise ValueError("Blind trunk repetitions do not rebuild")
    tail = read(e / "floor_tail_confirmation.json")
    tail_metrics = {}
    for item, method in (("range", "prior"), ("trunk", "held_18")):
        series = []
        for r in tail["rows"]:
            result = r if item == "range" else r["trunk"]
            series.append((result["truth"], result[method], r["duration_seconds"], r["person"]))
        measured = summarize(series)
        if measured != tail[item][method]:
            raise ValueError("Untracked tail repetitions do not rebuild")
        tail_metrics[item] = {**measured, "person_resampled_metric": subject_interval(series)}
    external_phone = read(e / "capital10_phone_confirmation.json")["views"]["front"]
    phone_method = "REHAB24_only_temporal"
    matches = external_phone["matched"]
    external_score = summarize([
        (r["reference"]["anatomical"]["agreement"]["verdict"], r["methods"][phone_method]["decision"],
         (r["phone_frames"][1] - r["phone_frames"][0]) / 30, "Capital/10") for r in matches
    ])
    if external_score != external_phone["tables"]["anatomical"][phone_method]:
        raise ValueError("Prospective external phone score does not rebuild")
    camera_donors = read(e / "capital_camera_donor_transfer.json")
    floor_donors = read(e / "floor_evidence_frame_transfer.json")
    leg_pairs = read(e / "paired_leg_training.json")
    floor_cycle = read(e / "floor_cycle_direction.json")
    external_floor = read(e / "floor_external_four_panels.json")
    support_chain = read(e / "floor_support_chain.json")
    posture_agreement = read(e / "floor_posture_agreement.json")["panels"]["all"]
    linked = read(e / "capital_phone_pair_linked_legs.json")
    phone_pairs = {}
    for label in ("geometry", "bypass", "alignment", "metric_fixed", "metric_focal", "metric_fixed_refit", "metric_focal_refit"):
        source = f"capital_phone_pair_{label}.json"
        study = read(e / source)
        halves = [h for camera in study["cameras"].values() for h in camera["halves"]]
        evaluations = [v for h in halves for v in h["canvas_pairs"].values()]
        phone_pairs[label] = {
            "source": source,
            "canvas_half_pairs": len(evaluations),
            "qualified_pairs": sum(v["qualified"] for v in evaluations),
            "scores": study["tables"],
        }
    remaining = read(e / "floor_remaining/results.json")
    previous_range = read(e / "floor_forearm_bound.json")["rows"]
    older_range = [r for r in previous_range if r["panel"] in ("original", "unused", "tail")] + remaining["rows"]
    pooled = pooled_floor(older_range, floor_donors["rows"])
    added = read(e / "floor_uncounted_movies/results.json")
    added_trunk = [
        {**r, "label": r["trunk"]["subtype"], "prior": r["trunk"]["held_18"]}
        for r in added["rows"]
    ]
    expanded = pooled_floor(older_range + added["rows"], floor_donors["rows"] + added_trunk)
    current = {
        **items,
        "pushup_range": expanded["range_1_6"],
        "pushup_trunk_control": expanded["trunk_1_8"],
    }
    equal_height = read(e / "floor_equal_shoulder_height.json")
    equal_height_new = read(e / "floor_uncounted_movies/equal_height.json")
    contours = read(e / "floor_contour_transfer.json")
    knee_states = read(e / "signed_knee_states.json")
    cue_limits = read(e / "held_cue_limits.json")
    causal = read(e / "floor_causal_posture.json")["summary"]
    relative_study = read(e / "floor_relative_depth_results.json")
    relative_depth = relative_study["tables"]
    depth_interval = subject_interval([
        ({"straight":"pass","pike":"fail","sag":"fail","unknown":"unknown"}[row["label"]],
         row["xyz"]["decisions"]["add/0.80"], row["duration_seconds"], row["person"])
        for row in relative_study["rows"]["mendeley"]
    ])
    bilateral_depth = read(e / "floor_bilateral_depth_results.json")
    penn = read(e / "penn_spatial_results.json")
    upper_knees = read(e / "expanded_knee_upper_body.json")["tables"]["all"]
    history = read(e / "knee_previous_repetitions.json")
    cycle_limits = read(e / "knee_cycle_limits.json")["tables"]
    error_limits = read(e / "floor_error_peak_limits.json")
    matched_depth = read(e / "floor_matched_depth.json")
    penn_correction = read(e / "penn_calibration_transfer.json")
    for panel, original in relative_depth.items():
        confusion = original["xyz/add/0.80"]["confusion"]
        if any(study["tables"][panel]["single"]["confusion"] != confusion
               for study in (matched_depth, penn_correction)):
            raise ValueError("A supplemental study changed the fixed single-side control")
    new_optical_source = read(e / "sumedipose_pilot.json")
    source_bytes = {
        "earlier_tranche_evidence": read(ROOT / "configs/c_penn_posture_calibration.json")["baseline_added_source_bytes"],
        "penn_sparse_calibration": read(e / "penn_calibration_sources.json")["additional_unique_source_bytes"],
        "penn_remaining_episode_frames": read(e / "penn_episode_sources.json")["additional_unique_source_bytes"],
        "lpcv_supplement_including_index": read(e / "lpcv_sources.json")["additional_source_bytes"],
        "ucf_hip_groups_extra_blocks": read(e / "ucf_hip_group_sources.json")["additional_unique_source_bytes"],
        "kaggle_additional_movies_and_index": read(e / "kaggle_new_sources.json")["source_bytes"],
        "chain_postfreeze_public_movies": read(e / "chain_new_sources.json")["source_bytes"],
        "sumedipose_s6_optical_prefix_including_zip_directory": new_optical_source["new_source_bytes"],
    }
    limit = read(ROOT / "configs/c_external_motion_confirmation.json")["authorized_additional_bytes"]
    if sum(source_bytes.values()) > limit:
        raise ValueError("Published source files exceed the additional budget")
    if relative_depth["mendeley"]["held_18"]["confusion"] != current["pushup_trunk_control"]["confusion"]:
        raise ValueError("Relative depth study changed a held-person baseline")
    projected = read(e / "projected_knee_motion.json")["tables"]["source"]
    camera_training = read(e / "expanded_camera_knees.json")["tables"]
    frozen_transfer = {name:read(e / f"capital_{name}_pairs.json")["tables"]["clean/0.60"]
                       for name in ("new", "late", "additional")}
    side = read(e / "expanded_side_scores.json")["tables"]["all"]
    if sum(t["native_reference_active_camera_frames"] for t in frozen_transfer.values()) != side["all"]["native_reference_active_camera_frames"]:
        raise ValueError("Frontal and side phones were scored on different reference frames")
    contour_rows = [
        ({"straight": "pass", "pike": "fail", "sag": "fail", "unknown": "unknown"}[r["label"]],
         r["held_18"], r["duration_seconds"], r["person"])
        for r in contours["rows"]
    ]
    if summarize(contour_rows)["confusion"] != expanded["trunk_1_8"]["confusion"]:
        raise ValueError("Silhouette evaluation used different five-panel controls or errors")
    for source, tab in knee_states["tables"]["source"].items():
        observed = cue_limits["knees"]["source_reference_errors"][source]
        if observed["marked"] != tab["person/fourier/0.60"]["native_reference_active_camera_frames"]:
            raise ValueError("Knee window diagnostic changed the optical frame denominator")
    remaining_scores = {}
    for item, label in (("range", "prior"), ("range", "forearm_held"), ("trunk", "held_18")):
        scored = []
        for r in remaining["rows"]:
            target = r["trunk"] if item == "trunk" else r
            verdict = r["forearm"]["held"] if label == "forearm_held" else target[label]
            scored.append((target["truth"], verdict, r["duration_seconds"], r["person"]))
        metrics = summarize(scored)
        if metrics != remaining[item][label]:
            raise ValueError("Remaining RGB-reviewed interval scores changed")
        remaining_scores[item + "_" + label] = metrics
    public_chain = read(e / "floor_chain_public.json")
    directional = read(e / "floor_directional_chain.json")
    knee_progress = read(e / "knee_phase_progress.json")
    knee_neighbors = read(e / "knee_pose_neighbors.json")
    knee_clock = read(e / "squat_clock_confirmation.json")
    knee_tail = read(e / "knee_cached_tail.json")
    knee_windows = read(e / "knee_cached_optical_windows.json")
    matched_knee = read(e / "knee_matched_controls.json")
    prior_knee = read(e / "knee_prior_score_limits.json")
    normal_window = read(e / "knee_normal_window_loss.json")
    clock_invariant = read(e / "knee_clock_invariant_control.json")
    capital_inventory = read(e / "capital_squat_reference_inventory.json")
    signed_reference_support = {}
    for side_name in ("left", "right"):
        by_person = Counter(r["person"] for r in knee_progress["rows"]
                            if r["reference"] == "fail" and any(w["side"] == side_name for w in r["optical_windows"]))
        signed_reference_support[side_name] = {"repetitions": sum(by_person.values()), "by_person": dict(by_person)}
    held_rows = public_chain["rows"]["mendeley"]
    released = [r["release"] for rows in public_chain["rows"].values() for r in rows]
    labels = {"pike": "fail", "sag": "fail", "straight": "pass", "unknown": "unknown"}
    held_chain = summarize([
        (labels[r["label"]], r["held"]["verdict"], r["duration_seconds"], r["person"])
        for r in public_chain["rows"]["mendeley"]
    ])
    archived = public_chain["tables"]["mendeley"]["held"]
    if (public_chain["public_differences"]
            or held_chain != {k: v for k, v in archived.items() if k != "interval"}
            or archived != directional["tables"]["mendeley"]["retained"]["agreement"]):
        raise ValueError("Public final events do not reproduce the held-person research result")
    current["pushup_trunk_control"] = held_chain
    return {
        "target": TARGET,
        "current_six_item_summary": {
            "population": "Listed primary squat panels and all five held-person floor panels. The two floor items share 276 episodes from 20 participant groups.",
            "floor_trunk_source": "floor_chain_public.json, held public 1.9.0. Candidate selected among registered comparisons on this development cohort.",
            "at_numeric_target": sum(v["macro_f1"] is not None and v["macro_f1"] >= TARGET for v in current.values()),
            "items": {
                k: {
                    f: v[f] for f in (
                        "macro_f1", "all_repetitions", "subjects", "classes", "false_positive",
                        "wrong_pass", "known_reference", "rejected_known", "unknown_reference",
                        "false_corrections_per_minute_of_rated_control_intervals",
                    )
                }
                for k, v in current.items()
            },
        },
        "unit": "One completed repetition per item; panels have different populations. Rates per minute only use labeled normal movement intervals; not live feedback events.",
        "all_six_reach_target_in_listed_panels": all(
            v["macro_f1"] is not None and v["macro_f1"] >= TARGET for v in current.values()
        ),
        "items": items,
        "supplementary": {
            "released_floor_trunk_1_9": {
                "source": "floor_chain_public.json and floor_directional_chain.json",
                "public_held": archived,
                "frame_and_boundary_closures": {
                    "all_release_repetitions": len(released),
                    "release_with_observable_closing_frame": sum(v["observable_closing_frame"] for v in released),
                    "all_held_repetitions": len(held_rows),
                    "held_with_observable_closing_frame": sum(r["held"]["observable_closing_frame"] for r in held_rows),
                    "held_closing_requests": dict(Counter(
                        cue for r in held_rows for cue in r["held"].get("closing_feedback", [])
                    )),
                    "held_normal_false_alarms_with_alignment_request": sum(
                        r["label"] == "straight" and r["held"]["verdict"] == "fail"
                        and "pushup_alignment_v1" in r["held"].get("closing_feedback", [])
                        for r in held_rows
                    ),
                },
                "external_release": {k: v["release"] for k, v in public_chain["tables"].items() if k != "mendeley"},
                "registered_comparisons": directional["tables"]["mendeley"]["retained"],
                "postfreeze_public_movies": read(e / "chain_new_public.json")["tables"],
            },
            "squat_symmetry_timing_and_neighbors": {
                "source": ["knee_phase_progress.json", "knee_pose_neighbors.json", "squat_clock_confirmation.json",
                           "knee_cached_tail.json", "knee_cached_optical_windows.json"],
                "phase_normalized": knee_progress["tables"]["all"]["progress"],
                "earlier_alarm_timing": knee_progress["timing"]["all"]["prior_cycle_limit"],
                "other_person_pose_neighbors": knee_neighbors["tables"]["all"],
                "non_knee_clock_lags_frames": dict(Counter(str(r["held_lag"]["lag_frames"]) for r in knee_clock["rows"])),
                "clock_aligned_alarm_timing": knee_clock["summary"],
                "cached_tail_optical_counts": knee_tail["optical_counts"],
                "cached_tail_phone_cycles": knee_tail["tables"],
                "optical_timed_diagnostic": {
                    "tables": knee_windows["tables"],
                    "paired_cycles": len({(r["person"], *r["optical_frames"]) for r in knee_windows["rows"]}),
                    "paired_cycles_overlapping_primary_tail": len({
                        (r["person"], *r["optical_frames"]) for r in knee_windows["rows"] if r["overlaps_primary"]
                    }),
                },
            },
            "squat_symmetry_same_depth_controls": {
                "source": ["knee_matched_controls.json", "knee_prior_score_limits.json", "knee_clock_invariant_control.json",
                           "capital_squat_reference_inventory.json"],
                "held_people": matched_knee["tables"]["all"],
                "paired_optical_reference_by_more_flexed_knee": signed_reference_support,
                "five_temporally_held_camera_cycles": matched_knee["tables"]["cached"],
                "unlabelled_personal_history": {
                    m: prior_knee["tables"]["all"][m] for m in ("matched_history", "mixed_history")
                },
                "retrospective_cutoff_maxima": {
                    m: {"max_macro_f1": entry["development"]["macro_f1"],
                        "localized_error_decisions": entry["development"]["localized_error_decisions"],
                        "examined_pairs": entry["cutoffs"]["examined_pairs"]}
                    for m, entry in prior_knee["retrospective_cutoff_limits"].items()
                },
                "out_of_training_normal_controls_at_all_301_lags": clock_invariant["tables"],
                "complete_local_capital_optical_prefixes": {
                    "subjects": sum(v["status"] == "screened" for v in capital_inventory["people"].values()),
                    "counts": capital_inventory["optical_counts"],
                    "positive_people": capital_inventory["positive_people"],
                    "positive_people_without_prior_paired_positive": capital_inventory["positive_people_without_prior_paired_positive"],
                },
            },
            "squat_symmetry_whole_normal_window_training": {
                "source": "knee_normal_window_loss.json",
                "held_people": normal_window["tables"]["all"],
                "five_temporally_held_cases": normal_window["tables"]["cached_tail"],
                "clock_invariant_control": normal_window["tables"]["clock_control"],
            },
            "new_frontal_confirmation": new_frontal_confirmation(e),
            "external_sumedipose_optical_prefix": {
                "source": "sumedipose_pilot.json",
                **{k: new_optical_source[k] for k in ("member", "partial_frames", "complete_squats_scored",
                    "rgb_observations", "signed_gap_degree_ranges", "whole_squat_reference")},
            },
            "additional_source_budget": {
                "limit_bytes": limit, "unique_source_bytes": sum(source_bytes.values()),
                "remaining_bytes": limit - sum(source_bytes.values()), "breakdown": source_bytes,
            },
            "external_capital_camera_confirmation": {
                "source": "capital_{new,late,additional}_{screen,pairs}.json, expanded_camera_knees.json, expanded_knee_window_support.json and expanded_side_scores.json",
                "scope": "Frozen frontal transfer and held-person camera refitting remain separate. Side-only observations were assessed at the same optical intervals as the new frontal cases.",
                "earlier_projected_transfer": {name:table["clean/0.60"] for name,table in projected.items()},
                "frozen_frontal": frozen_transfer,
                "expanded_training": {name:table["expanded/relative/0.60"] for name,table in camera_training["source"].items()},
                "optical_window_support": read(e / "expanded_knee_window_support.json")["cohorts"],
                "side_only": side,
                "capital_only_with_shoulders": upper_knees["upper/0.60"],
                "matched_capital_only_leg_control": upper_knees["x/0.60"],
                "earlier_same_person_camera": {
                    "source": "knee_previous_repetitions.json",
                    "registered_linear": history["tables"]["all"]["history/linear"],
                    "linear_without_history": history["tables"]["all"]["baseline/linear"],
                    "repetitions_with_history": sum(r["history_frames"] > 0 for r in history["rows"]),
                },
                "whole_cycle_normal_calibration": {
                    "source": "knee_cycle_limits.json",
                    "outcomes": {group: cycle_limits[group]["pooled"] for group in ("all", "Capital", "REHAB24")},
                },
            },
            "external_floor_movies": {
                "source": "ucf_external_scores.json, hmdb_external_scores.json and qevd_floor_screen.json",
                "scope": "Single model reader rated source video before pose inference. Source scenes can share people. The duplicated UCF scene is excluded from the separate HMDB scores.",
                "ucf": read(e / "ucf_external_scores.json")["tables"],
                "hmdb": read(e / "hmdb_external_scores.json")["scene_overlap"],
                "qevd_eligible": read(e / "qevd_floor_screen.json")["scored_repetitions"],
                "lpcv_supplement_eligible": read(e / "lpcv_screen.json")["scored_repetitions"],
                "targeted_ucf_hip_groups": read(e / "ucf_hip_group_scores.json")["tables"],
                "additional_kaggle_pushups": read(e / "kaggle_new_scores.json")["tables"],
                "penn_additional_spatial": read(e / "penn_episode_results.json")["tables"]["all"],
                "penn_spatial_only": {
                    "source": "penn_spatial_results.json",
                    "scope": "Five original JPEG sequences with blind episode references, separately rated on spatial geometry without a native-fps assumption. No live or per-minute rates.",
                    "outcomes": penn["tables"],
                },
            },
            "floor_trunk_relative_depth": {
                "source": "floor_relative_depth_results.json",
                "scope": "Frozen auxiliary posture classifier. Every Mendeley test person's recordings were excluded from fitting. External movies only received models trained on Mendeley. The comparison uses the public landmark depth estimated from the same camera.",
                "primary": {name:table["xyz/add/0.80"] for name,table in relative_depth.items()},
                "xy_control": {name:table["xy/add/0.80"] for name,table in relative_depth.items()},
                "mendeley_person_resampled_interval": depth_interval,
                "sustained_hip_offset": {
                    "source": "floor_sustained_hip_offset.json",
                    "scores": {k: v["depth"] for k, v in read(e / "floor_sustained_hip_offset.json")["tables"].items()},
                },
                "camera_conditioned_peak": read(e / "floor_view_offset.json")["tables"]["mendeley"]["global_and_view"],
                "three_person_trajectory_vote": read(e / "floor_trajectory_neighbors.json")["tables"]["mendeley"]["augmented"],
                "two_straight_confirmations": read(e / "floor_straight_confirmation.json")["tables"]["mendeley"]["retained"]["both_unknown"],
                "nonlinear_phase_interactions": read(e / "floor_phase_interactions.json")["tables"]["mendeley"]["retained"]["primary"],
                "error_trained_peaks": error_limits["tables"]["mendeley"],
                "retrospective_sustained_peak_ceiling": error_limits["retrospective_oracle"],
                "bilateral_primary": bilateral_depth["tables"]["mendeley"]["scores"]["both/0.80"],
                "bilateral_measurable": bilateral_depth["tables"]["mendeley"]["measured"],
                "matched_shoulder_height_depth": {
                    "source": "floor_matched_depth.json",
                    "measurable": sum(r["measurement"]["reason"] is None for r in matched_depth["rows"]["mendeley"]),
                    "scores": {k: v["dynamic"] for k, v in matched_depth["tables"].items()},
                },
                "penn_joint_calibration": {
                    "source": "penn_calibration_transfer.json",
                    "localization": penn_correction["localization"]["tables"]["all"],
                    "scores": {k: v["added_to_single"] for k, v in penn_correction["tables"].items()},
                },
                "retrospective_two_cutoff_ceiling": bilateral_depth["single_side_retrospective_bounds"]["xyz"]["reference_selected"]["macro_f1"],
            },
            "floor_trunk_repeated_posture": {
                "source": "floor_causal_posture.json",
                "eligible_history": causal["continuity"],
                "primary": causal["policies"]["student/500/1"]["0.80"],
            },
            "floor_trunk_contour_transfer": {
                "source": "floor_contours.jsonl.gz, floor_contour_transfer.json and held_cue_limits.json",
                "scope": "The held-person student observes only pose. The teacher also requires silhouette edges from the original video. Each pair of retrospective cutoffs uses the known labels to bound that specific supplemental decision.",
                "capture": contours["capture"],
                "primary_pose_student": contours["panels"]["all"]["student/0.80"],
                "reference_selected_cutoff_ceilings": cue_limits["floor"]["ceilings"],
            },
            "squat_symmetry_frame_states": {
                "source": "signed_knee_states.json and held_cue_limits.json",
                "scope": "Held-person Fourier classifier at the registered 0.60 confidence. All signed optical windows retain their native time and anatomical side.",
                "scores": {source: tab["person/fourier/0.60"] for source, tab in knee_states["tables"]["source"].items()},
                "optical_frame_support": cue_limits["knees"]["source_reference_errors"],
            },
            "squat_symmetry_linked_legs": {
                "source": "capital_phone_pair_linked_legs.json",
                "scope": "Same 38 two-phone Capital episodes. Cameras, per-leg bone lengths and optional stationary ankle positions fit only the opposite half. All six test points must be observed in both cameras. Reference timing is only used for comparison after prediction.",
                "scores": linked["tables"],
            },
            "squat_symmetry_phone_pair_geometry": {
                "scope": "Two real phone views in four Capital participants. Every pose fit excluded both knees and used only the opposite half. Only the pre-existing gross-motion clock alignment used optical data. The final scoring reference is the frozen optical agreement on 38 episodes.",
                "methods": phone_pairs,
            },
            "floor_trunk_external_four_panels": {
                "source": "floor_external_four_panels.json",
                "scope": "Unchanged external weights over all 260 visual reviews, including 128 beyond the original study. Other-person controls alone were available for threshold selection.",
                "scores": external_floor["panels"]["all"],
            },
            "floor_trunk_support_chain": {
                "source": "floor_support_chain.json, floor_support_chain_poses.jsonl.gz",
                "scope": "Native-clock wrist-to-toe and wrist-to-ankle trajectories from 40 real movies. All recordings of each test person were excluded from all training panels. Includes standalone and baseline fallback scoring.",
                "capture": support_chain["capture"],
                "scores": support_chain["panels"]["all"],
            },
            "floor_trunk_agreeing_posture": {
                "source": "floor_posture_agreement.json",
                "scope": "Twelve fixed ways to combine an observed external hip decision with a direct support-model decision on the same held-person cases. The two oracle union ceilings have access to the reference and bound only this family of permitted changes.",
                "actual": {name: result["frozen"] for name, result in posture_agreement.items() if "frozen" in result},
                "oracle_union_ceilings": {mode: posture_agreement["union_ceiling/" + mode] for mode in ("errors_only", "both_decisions")},
            },
            "all_reviewed_floor_repetitions": {
                "source": "floor_forearm_bound.json, floor_remaining/results.json, floor_evidence_frame_transfer.json",
                "scope": "The earlier 260 distinct reviewed repetitions, 20 participant groups. Baseline person-held predictions only. Both items use the same native episode durations. Per-person resampling preserves the repeated participants across the four panels. The people and the visual review method were reused in development.",
                **pooled,
            },
            "floor_complete_cached_movie_screen": {
                "source": "floor_uncounted_movies/index.json, review.json and results.json",
                "scope": "All 48 source files checked for exact duplicates. Five additional distinct movies were visually screened. Sixteen eligible cycles are from one previously represented participant in another movie. One reader; both known-label subsets here only contain controls.",
                "new_movie": {"range": added["range"], "trunk": added["trunk"]},
                "five_panels": expanded,
            },
            "floor_trunk_equal_shoulder_height": {
                "source": "floor_equal_shoulder_height.json, floor_uncounted_movies/equal_height.json",
                "scope": "Same shoulder heights during descent and ascent. Both the scaler and classifier exclude all clips from the query person. The new-movie predictions fit only the earlier 260 cycles.",
                "earlier_four_panels": equal_height["panels"]["all"],
                "new_movie": equal_height_new["panels"]["all"],
            },
            "squat_symmetry_leg_pair_training": {
                "source": "paired_leg_training.json",
                "scope": "Train on genuine pairs alone or add within-repetition leg time offsets from other people. Both evaluations use only simultaneous real frontal camera frames.",
                "panels": leg_pairs["tables"]["source"],
            },
            "floor_trunk_whole_cycle_direction": {
                "source": "floor_cycle_direction.json",
                "scope": "Same four floor panels. The nested new-cue cutoff used only other people's validation controls. Direct and supplementary scoring, sparse-frame timing, and a retrospective displacement-overlap diagnostic are provided in the source.",
                "panels": {
                    name: {method: scores[method] for method in ("fixed", "nested")}
                    for name, scores in floor_cycle["panels"].items()
                },
            },
            "squat_symmetry_camera_donor_transfer": {
                "source": "capital_camera_donor_transfer.json",
                "scope": "Four Capital participants. Joint pixel corrections were fitted on other people only. Per-repetition alarms and anatomically signed frame hits are reported separately.",
                "reference_active_camera_frames": sum(
                    r["predictions"]["both"]["native_reference_active_camera_frames"]
                    for r in camera_donors["rows"] if r["truth"] == "fail"
                ),
                "methods": camera_donors["tables"],
            },
            "floor_trunk_localized_frame_transfer": {
                "source": "floor_evidence_frame_transfer.json",
                "scope": "260 reviewed repetitions across four panels with shared people. Each query person's frames were excluded from all training panels. The timing of the visual reference was used only for training.",
                "panels": floor_donors["tables"],
            },
            "floor_remaining_intervals": {
                "source": "floor_remaining/index.json, floor_remaining/review.json, floor_remaining/results.json",
                "scope": "79 previously unscored complete cycles from the remaining eligible parts of 40 cached movies. All eleven query groups were excluded from their own training folds. People were reused across panels.",
                **remaining_scores,
            },
            "floor_previously_untracked_tails": {
                "source": "floor_tail_index.json, floor_tail_review.json, floor_tail_confirmation.json",
                "scope": "Original RGB, one reviewer before tracking, native timing. Same cached study population. Each tested person was excluded from fitting. Includes reference-unknowns.",
                "reviewed_windows": len(read(e / "floor_tail_review.json")["rows"]),
                **tail_metrics,
            },
            "squat_symmetry_capital10_prospective": {
                "source": "capital10_phone_confirmation.json",
                "scope": "One new phone subject selected for known optical positives. Frozen REHAB24 temporal model. Signed overlap uses the 30-Hz sampling points of the 120-Hz two-hip-definition reference.",
                "same_side_frames": sum(r["methods"][phone_method]["same_side_frames"] for r in matches),
                "reference_active_camera_frames": sum(r["methods"][phone_method]["native_reference_active_camera_frames"] for r in matches),
                **external_score,
            },
            "previous_grouped_floor_trunk_1_7": previous_floor_trunk,
            "floor_blind_unused_repetitions": {
                "source": "floor_unused_review.json, floor_sustained_trunk.json, floor_phase_public.json",
                "scope": "29 previously unscored intervals in 19 known groups. One unseen interval per recording, 28 complete cycles; single model image review. Each scored person is held out throughout training. This cohort shares recordings and people with the primary cohort.",
                "trunk_1_8": {**blind_trunk, "person_resampled_metric": subject_interval(blind_series)},
                "range_1_6": sustained["panels"]["unused"]["range"],
                "trunk_1_7": release["unused"]["metrics"]["held_17"],
                "trunk_1_8_excluding_021": release["unused"]["without_021"]["held_18"],
                "sustained_window_supplement": sustained["panels"]["unused"]["metrics"]["anchored"],
                "external_spatial_diagnostics": sustained["fms_single_frames"]["metrics"],
            },
            "squat_depth_expert_kinect_episodes": {
                "source": "fms_timed_depth.json",
                "scope": "Native side-sensor complete second episodes in eight different people outside fitting. Four clear shallow and four expert normal selected by rating and compressed size. Figures on single frames and on complete episodes are separate.",
                "methods": timed_fms["metrics"],
            },
            "pushup_trunk_expert_fms_keyframes": {
                "source": "fms_trunk_frames.json",
                "scope": "Eight expert FMS images. All show anatomically side-on palm/toe support. A one-frame geometric trunk angle confronts a generic alignment grade. Direction, severity and whole-repetition motion are not labeled.",
                "methods": trunk_fms["metrics"],
            },
            "pushup_trunk_nested_frame_supplement": {
                "source": "fms_trunk_nested.json",
                "scope": "Mendeley only for all training and threshold selection. Extra held-person error detections all occur in participant 021. FMS still images separately test the frame model and are outside the complete-rep protocol.",
                "methods": {
                    name: {
                        "floor": result["floor"]["metrics"],
                        "floor_without_021": result["floor"]["without_021"],
                        "fms": result["fms"]["metrics"],
                    }
                    for name, result in frame_transfer["methods"].items()
                },
            },
            "squat_depth_previous_unadjusted_height": previous_depth,
            "squat_depth_unseen_expert_keyframes": {
                "source": "fms_confirmed_depth.json",
                "scope": "Prospective confirmation on one actual side image from each of 20 further people, rated by a certified FMS expert. No per-minute quantity or duration can be estimated from a still.",
                "primary_method": keyframes["primary_method"],
                "methods": keyframes["metrics"],
                "meets_numeric_target_in_this_panel": keyframes["metrics"][
                    keyframes["primary_method"]
                ]["macro_f1"]
                >= TARGET,
            },
            "squat_depth_reviewed_expert_keyframes": {
                "source": "fms_posture_features.json",
                "scope": "Retrospective after reviewing the 20-person confirmation. Geometry rejects corroborated inverted poses. Raw geometry omits the inversion check. The 45-person comparison refits the band on each training fold.",
                "blocks": {
                    name: block["metrics"] for name, block in posture["blocks"].items()
                },
            },
            "squat_symmetry_previous_rep_classifier": previous_symmetry,
            "squat_symmetry_native_calibration": {
                "source": "native_knee_duration.json",
                "scope": "76 paired Kinect and Vicon movements in ten people, using separate native clocks. Orthographic Kinect projections and depth-device estimates are separate input conditions.",
                "midpoint_metrics": {
                    k: v["by_reference"]["midpoint"]
                    for k, v in native_knees["methods"].items()
                },
            },
            "squat_symmetry_two_source_calibration": {
                "source": "front_knee_crosscalibration.json",
                "scope": "The optical calibration and any query subject in the image model are grouped independently.",
                "references_by_source": {
                    k: v["metrics"] for k, v in crosscalibration["panels"].items()
                },
            },
            "squat_symmetry_external_phones": {
                "source": "frontal_stance_geometry.json/capital_phones",
                "scope": "32 matched frontal phone squats. The three optical hip definitions agree on 25 normal episodes. Seven references are indeterminate.",
                "models": {
                    k: v["metrics"] for k, v in frontal_stance["capital_phones"].items()
                },
            },
            "squat_symmetry_four_fms_cameras": {
                "source": "fms_four_rgb.json",
                "scope": "Four squats selected by the side depth device. The author clock pairs both devices. All four lack an agreed reference. Keep the single-device scores separate.",
                "models_by_reference": four_cameras["metrics"],
            },
            "squat_symmetry_knee_free_endpoint_check": {
                "source": "four_endpoint_knees.json, four_endpoint_scaled.json",
                "scope": "Four cached paired FMS recordings and a separate Kinect/Vicon check on 76 prior repetitions. Inferred angles share each depth skeleton's hip and ankle estimates. None of the seven FMS right-knee windows gained an independent reference.",
                "methods": endpoints,
            },
            "squat_symmetry_vicon_training": {
                "source": "vicon_angle_transfer.json",
                "scope": "Calibrate from 76 Vicon trials; test the same 31 actual frontal RGB intervals. A correct error label also needs time overlap to count as localized.",
                "blocks": {
                    name: {
                        k: m[k]
                        for k in (
                            "metrics",
                            "detected_reference_errors",
                            "localized_error_reps",
                        )
                    }
                    for name, m in optical_transfer["methods"].items()
                },
            },
            "pushup_trunk_external_fallback": {
                "source": "external_floor_hips.json",
                "scope": "External fixed hip-only classifier on Lite landmarks, alone and on unresolved guarded queries only. Error detections gained are clustered in participant 021. Offline transfer, original labels and same 20 groups.",
                "meets_numeric_target_in_this_panel": external_blocks["supplement"][
                    "macro_f1"
                ]
                >= TARGET,
                "blocks": external_blocks,
            },
            "squat_torso_control_public_single_view": {
                "source": "move4d_public_torso.json",
                "scope": "Same-person anatomical scan versus a rendered single view. The first exploratory panel, the prospectively selected following panel and the two indeterminate first-person trials stay separate. No phone population estimate.",
                "blocks": scan_blocks,
            },
        },
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    data = build()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, indent=2, sort_keys=True, allow_nan=False)
        f.write("\n")
    for k, r in data["current_six_item_summary"]["items"].items():
        print(
            k,
            r["macro_f1"],
            r["false_positive"],
            r["rejected_known"],
            r["false_corrections_per_minute_of_rated_control_intervals"],
        )
