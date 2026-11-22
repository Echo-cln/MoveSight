"""Score cached front/side phone tracks on every newly screened optical squat cycle."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from c_squat_optical_pelvis import capture_reference
from confirm_c_capital10_phone_knees import phone, view_clock
from confirm_c_external_squat import optical_data
from confirm_c_knee_cached_tail import PRIOR, front_predictions, recover
from fetch_c_external_motion import EVIDENCE, OPTICAL, PHONE
from study_c_continuous_leg_optics import smooth_supported
from study_c_dual_squat import DIMS
from study_c_expanded_camera_knees import additional
from study_c_frontal_knee_alignment import RULES
from study_c_knee_cycle_limits import classifiers
from study_c_paired_leg_training import score
from study_c_profile_knee_transfer import (
    clock,
    gap,
    pixel_joints,
    profile_angles,
    screen,
)
from study_c_side_pushups import ROOT, load_config, read, sha256, write_json
from study_c_signed_knee_state import observations
from study_c_temporal_optical_knees import signed_comparison

PLAN = ROOT / "configs/c_knee_cached_optical_windows.json"
TAIL = EVIDENCE / "knee_cached_tail.json"


def phone_interval(lo, hi, lag):
    if lo % 4 or (hi + 1) % 4:
        raise ValueError("Optical interval is off the complete 30 Hz frame grid")
    return lo // 4 - lag, (hi + 1) // 4 - 1 - lag


def overlaps(a, b, intervals):
    return any(a <= last and first <= b for first, last in intervals)


def side_predictions(raw, time, rules):
    angles = profile_angles(*pixel_joints(raw, DIMS[-1], False))
    return {
        name: screen(gap(smooth_supported(values)), time, rules)
        for name, values in zip(("unseparated", "separated"), angles, strict=True)
    }


def run(cache, extension, phones, out):
    tail, old = read(TAIL), read(PRIOR)
    rules = load_config(RULES).rules
    train = observations(extension, phones, rules) + additional(cache, rules)
    result, exclusions, clocks, training = [], [], {}, {}
    with TemporaryDirectory() as temp:
        work = Path(temp)
        archive = recover(cache, extension, phones, work)
        if archive != tail["archives"]:
            raise ValueError("Changed source bytes since optical screening")
        side = recover(cache, extension, phones, work, view="side")[PHONE]
        for person, cycles in sorted(tail["screening"].items()):
            if not cycles:
                continue
            detail = archive[OPTICAL][person]
            signals, height = optical_data(work, detail, detail["seconds"])
            group = "Capital/" + person
            known = [r["frames"] for r in old["rows"] if r["person"] == group]
            primary = [
                r["optical_frames"] for r in tail["rows"] if r["person"] == group
            ]
            for view, members in (("front", archive[PHONE]), ("side", side)):
                tag = group + "/" + view
                if person not in members:
                    exclusions.append(
                        {
                            "view": tag,
                            "cycles": len(cycles),
                            "reason": "no cached phone member",
                        }
                    )
                    continue
                member = members[person]
                raw = phone(work / member["member"], person, view, member["seconds"])
                sec = min(detail["seconds"], member["seconds"])
                qa, _ = view_clock(raw[: 30 * sec], height[: 120 * sec], rules)
                clocks[tag] = qa
                if not qa["accepted"]:
                    exclusions.append(
                        {"view": tag, "cycles": len(cycles), "reason": "clock"}
                    )
                    continue
                if view == "front":
                    if qa != tail["clocks"][person]:
                        raise ValueError("Front phone alignment changed")
                    fit = [r for r in train if r["person"] != group]
                    training[group] = sorted({r["person"] for r in fit})
                    model = classifiers(fit)
                    calibration = old["folds"][group]["cutoffs"]["pooled"]
                for cycle in cycles:
                    lo, hi = cycle["frames"]
                    a, b = phone_interval(lo, hi, qa["lag_frames"])
                    if a < 0 or b >= len(raw):
                        exclusions.append(
                            {
                                "view": tag,
                                "optical_frames": [lo, hi],
                                "reason": "outside phone coverage",
                            }
                        )
                        continue
                    if known:
                        front_clock = tail["clocks"].get(person, {})
                        if not front_clock.get("accepted"):
                            raise ValueError("Cannot audit prior camera overlap")
                        if overlaps(
                            *phone_interval(lo, hi, front_clock["lag_frames"]), known
                        ):
                            raise ValueError("Previously scored phone interval")
                    ref, mask, _ = capture_reference(signals, lo, hi, 120, rules)
                    if ref["anatomical"]["agreement"] != {
                        k: v for k, v in cycle.items() if k != "frames"
                    }:
                        raise ValueError("Changed optical reference")
                    t = clock(a, b)
                    section = raw[a : b + 1]
                    methods = (
                        front_predictions(section, t, model, calibration, rules)
                        if view == "front"
                        else side_predictions(section, t, rules)
                    )
                    if len(t) * 4 != len(mask):
                        raise ValueError("Incomplete time mapping")
                    for pred in methods.values():
                        pred.update(signed_comparison(pred, mask[::4], t, rules))
                    result.append(
                        {
                            "person": group,
                            "view": view,
                            "frames": [a, b],
                            "optical_frames": [lo, hi],
                            "reference": cycle["verdict"],
                            "overlaps_primary": overlaps(lo, hi, primary),
                            "methods": methods,
                        }
                    )
    tables = {}
    for view in ("front", "side"):
        subset = [{**r, **r["methods"]} for r in result if r["view"] == view]
        tables[view] = (
            {name: score(subset, name) for name in subset[0]["methods"]}
            if subset
            else {}
        )
    write_json(
        out,
        {
            "plan_sha256": sha256(PLAN),
            "optical_screen_sha256": sha256(TAIL),
            "earlier_sha256": sha256(PRIOR),
            "source_bytes_added": 0,
            "side_files": side,
            "clocks": clocks,
            "training_people": training,
            "exclusions": exclusions,
            "rows": result,
            "tables": tables,
        },
    )
    for row in result:
        print(
            row["person"],
            row["view"],
            row["frames"],
            row["reference"],
            {
                k: (v["decision"], v["sustained_same_side"])
                for k, v in row["methods"].items()
            },
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("cache", "previous-optical", "previous-phones", "out"):
        parser.add_argument("--" + key, type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        raise FileExistsError(args.out)
    run(args.cache, args.previous_optical, args.previous_phones, args.out)
