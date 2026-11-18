"""Test standing-foot references with independent same-trial Vicon knee measurements."""

import json
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path

import numpy as np
from compare_c_optical_knees import CACHE, marker_measurements
from compare_c_optical_knees import EVIDENCE as PILOT
from compare_c_optical_knees import SIDES as MARKERS
from fetch_c_optical_transfer import ARCHIVES, LOCK, PLAN
from study_c_bilateral_shortening import (
    ROOT,
    rehab_segments,
    score,
    write_json,
    write_jsonl,
)
from study_c_calibrated_symmetry import kinect_legs, load_config, ui_inputs, verify

FPS = 30
CONTACT_FRACTION = 0.10


def intervals_ms(mask):
    """Longest elapsed time between adjacent observations including both trial boundaries."""
    good = np.flatnonzero(mask)
    times = np.r_[0, np.rint(good * 1000 / FPS).astype(int), round(len(mask) * 1000 / FPS)]
    return int(np.diff(times).max())


def evaluate(xy, space, rules, first=0):
    homogeneous = np.concatenate((space, np.ones((*space.shape[:-1], 1))), axis=-1)
    result = score(xy, homogeneous, first, rules)
    return result["agreement_guard"]


def stance_reference(xy, rules):
    """Build two endpoint ankle anchors and measure how well the observed feet support them."""
    count = len(xy)
    edge = max(4, count // 5)
    if count < 2 * edge:
        return None, {"reason": "INSUFFICIENT_STANDING_FRAMES"}
    hip, knee, ankle = xy[:, :2], xy[:, 2:4], xy[:, 4:]
    ordered = (hip[:, 1, 0] - hip[:, 0, 0]) * (ankle[:, 1, 0] - ankle[:, 0, 0]) > 0
    upright = np.min(knee[:, :, 1] - hip[:, :, 1], axis=1) >= rules.min_reference_length_px
    upright &= np.min(ankle[:, :, 1] - knee[:, :, 1], axis=1) >= rules.min_reference_length_px
    good = np.isfinite(xy).all(axis=(1, 2)) & ordered & upright
    endpoints, lengths = [], []
    for indices in (np.arange(edge), np.arange(count - edge, count)):
        use = indices[good[indices]]
        if len(use) < rules.min_valid_coverage * edge:
            return None, {"reason": "INSUFFICIENT_STANDING_FRAMES"}
        stretches = np.split(use, np.flatnonzero(np.diff(use) != 1) + 1)
        if max((len(s) - 1) * 1000 / FPS for s in stretches) < rules.stable_window_ms:
            return None, {"reason": "NO_STABLE_STANDING_WINDOW"}
        endpoints.append(np.median(ankle[use], axis=0))
        lengths.append(np.median(np.linalg.norm(hip[use] - ankle[use], axis=2), axis=0))
    length = np.mean(lengths, axis=0)
    if np.min(length) <= rules.min_reference_length_px:
        return None, {"reason": "DEGENERATE_STANDING_REFERENCE"}
    anchor = np.mean(endpoints, axis=0)
    spread = np.linalg.norm(endpoints[0] - endpoints[1], axis=1) / length
    offsets = np.linalg.norm(ankle - anchor, axis=2) / length
    observed = np.all(np.isfinite(offsets) & (offsets <= CONTACT_FRACTION), axis=1)
    complete = offsets[np.isfinite(offsets).all(axis=1)]
    detail = {
        "endpoint_drift_ratio": round(float(spread.max()), 4),
        "foot_motion_p90_ratio": round(float(np.quantile(complete.max(axis=1), 0.90)), 4),
        "frames_with_both_feet_near_anchor": int(observed.sum()),
        "frames": count,
        "maximum_unconfirmed_gap_ms": intervals_ms(observed),
        "contact_supported": bool(
            spread.max() <= CONTACT_FRACTION
            and observed.mean() >= rules.min_valid_coverage
            and intervals_ms(observed) <= rules.stable_window_ms
        ),
    }
    return anchor, detail


def form_predictions(xy, xyz, rules, first=0):
    original = evaluate(xy, xyz, rules, first)
    anchors, quality = stance_reference(xy, rules)
    if anchors is None:
        trial = {"verdict": "unknown", "reason": quality["reason"]}
    else:
        adjusted = xy.copy()
        adjusted[:, 4:] = anchors
        trial = evaluate(adjusted, xyz, rules, first)
    guarded = (
        trial
        if quality.get("contact_supported")
        else {"verdict": "unknown", "reason": "FOOT_CONTACT_UNCONFIRMED"}
    )
    fallback = original if original["verdict"] != "unknown" else guarded
    return {
        "current": original,
        "fixed_feet": trial,
        "checked_fixed_feet": guarded,
        "fallback": fallback,
        "stance": quality,
    }


def optical_control(path, rules):
    markers = np.loadtxt(path, delimiter=",").reshape(-1, 39, 3)
    legs = []
    for a, b, k, n in MARKERS:
        legs.append(((markers[:, a - 1] + markers[:, b - 1]) / 2, markers[:, k - 1], markers[:, n - 1]))
    points = np.stack([p for pair in zip(*legs) for p in pair], axis=1)
    if np.any(~np.isfinite(points)) or np.any(
        np.all(markers[:, np.array(MARKERS).ravel() - 1] == 0, axis=2)
    ):
        return {"verdict": "unknown", "reason": "MISSING_OPTICAL_MARKER"}
    direction = np.median(
        points[: max(1, len(points) // 5), 1, :2] - points[: max(1, len(points) // 5), 0, :2], axis=0
    )
    if np.linalg.norm(direction) < 1:
        return {"verdict": "unknown", "reason": "UNOBSERVABLE_OPTICAL_FRONTAL_AXIS"}
    direction /= np.linalg.norm(direction)
    # Interpolate tracker samples onto 30 Hz so the same time-based C rule is used.
    clock = np.arange(len(points)) / 100
    target = np.arange(int(np.floor(clock[-1] * FPS)) + 1) / FPS
    values = np.stack(
        [np.interp(target, clock, s) for s in points.reshape(len(points), -1).T], axis=1
    ).reshape(-1, 6, 3)
    xy = np.stack((values[:, :, :2] @ direction, -values[:, :, 2]), axis=-1)
    decision = evaluate(xy, values, rules)
    _, observed_stance = stance_reference(xy, rules)
    return dict(decision, stance=observed_stance)


def trial(form, person, rep, pos, rot, optical, rules):
    xyz = kinect_legs(pos, rot)
    predicted = form_predictions(xyz[:, :, :2] * [10.0, -10.0], xyz, rules)
    measured, _ = marker_measurements(optical, rules)
    if measured["sustained_difference"] is None:
        ref = "unobserved"
    elif measured["sustained_difference"]:
        ref = "error"
    elif measured["max_difference_deg"] <= rules.squat_symmetry_pass_max_deg:
        ref = "small"
    else:
        ref = "intermediate"
    return dict(
        person=person,
        author_form=form,
        rep=rep,
        optical_band=ref,
        optical=measured,
        **predicted,
        optical_projection_control=optical_control(optical, rules),
    )


def summarize(rows, methods):
    summary = {}
    for method in methods:
        table = {}
        for band in ("small", "intermediate", "error", "unobserved"):
            outcomes = Counter(r[method]["verdict"] for r in rows if r["optical_band"] == band)
            table[band] = {v: outcomes[v] for v in ("pass", "fail", "unknown")}
        summary[method] = table
    return summary


def run(panel, out):
    rules = load_config(ROOT / "configs/experimental_shoulder_travel.json").rules
    rows = []
    methods = ("current", "fixed_feet", "checked_fixed_feet", "fallback")
    if panel != "camera":
        methods += ("optical_projection_control",)
    if panel == "reviewed":
        frozen = json.loads((PILOT / "optical_knees.json").read_text(encoding="utf8"))["repetitions"]
        lookup = {(r["author_form"], r["person"], r["rep"]): r for r in frozen}
        locks = json.loads((PILOT / "vicon_sources.json").read_text(encoding="utf8"))["positions"]
        for meta, pos, rot in ui_inputs(transfer=True):
            key = meta["author_form"], meta["person"], meta["rep"]
            old = lookup.pop(key)
            member = old["member"]
            optical = verify(CACHE / ("vicon_transfer_" + key[0]) / member, locks[member]["sha256"])
            row = trial(*key, pos, rot, optical, rules)
            if row["optical"] != old["optical"] or row["current"]["verdict"] != old["c_frontal"]:
                raise ValueError("Reference or existing rule changed: " + member)
            rows.append(row)
        if lookup:
            raise ValueError("Missing reviewed trials")
    elif panel == "new":
        plan = json.loads(PLAN.read_text(encoding="utf8"))["squat"]
        locks = json.loads(LOCK.read_text(encoding="utf8"))["members"]
        for form, (folder, _) in ARCHIVES.items():
            suffix = "_inc" if form == "incorrect" else ""
            for person in plan["new_people"]:
                for rep in plan["episodes"][form]:
                    sources = {}
                    for sensor, kind in (
                        ("Kinect", "Positions"),
                        ("Kinect", "Angles"),
                        ("Vicon", "Positions"),
                    ):
                        member = (
                            f"{folder}/{sensor}/{kind}/m01_{person}_e{rep:02}_{kind.lower()}{suffix}.txt"
                        )
                        sources[sensor, kind] = verify(
                            CACHE / "stance_transfer" / member, locks[form][member]["sha256"]
                        )
                    pos, rot = [
                        np.loadtxt(sources["Kinect", k], delimiter=",") for k in ("Positions", "Angles")
                    ]
                    rows.append(trial(form, person, rep, pos, rot, sources["Vicon", "Positions"], rules))
    else:
        prior = ROOT / "docs/C/evidence/v090/segment_flexion/queries.jsonl"
        lookup = {
            (r["recording"], r["rep"]): r
            for line in prior.read_text(encoding="utf8").splitlines()
            if (r := json.loads(line))["group"]
            in ("exposed_pm126", "new_camera_subjects", "additional_camera_subjects")
        }
        for meta, xy, xyz in rehab_segments():
            key = meta["recording"], meta["rep"]
            if key not in lookup:
                continue
            old = lookup.pop(key)
            predictions = form_predictions(xy, xyz[:, :, :3], rules, meta["first"])
            if predictions["current"] != old["baseline"]:
                raise ValueError("Original camera baseline differs from frozen comparison")
            geom = old["reference_3d"]
            band = {"pass": "small", "fail": "error", "unknown": "intermediate"}[geom["verdict"]]
            rows.append(
                dict(
                    person=meta["person"],
                    recording=key[0],
                    rep=key[1],
                    first=meta["first"],
                    last=meta["last"],
                    optical_band=band,
                    reference_3d=geom,
                    **predictions,
                )
            )
        if lookup:
            raise ValueError("Missing frozen original-camera trials")
    out.mkdir(parents=True, exist_ok=False)
    write_jsonl(out / "repetitions.jsonl", rows)
    write_json(
        out / "report.json",
        {
            "panel": panel,
            "subjects": sorted({r["person"] for r in rows}),
            "reps": len(rows),
            "by_person": {
                p: summarize([r for r in rows if r["person"] == p], methods)
                for p in sorted({r["person"] for r in rows})
            },
            "counts": summarize(rows, methods),
        },
    )
    print(json.dumps(summarize(rows, methods)))


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("panel", choices=("reviewed", "new", "camera"))
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    run(args.panel, args.out)
