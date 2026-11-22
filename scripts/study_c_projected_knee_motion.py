"""Train with real optical squat motions rendered in frontal views and test actual camera observations."""

import argparse
import hashlib
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from compare_c_optical_knees import HZ, SIDES, knee_flexion
from screen_c_rehab_squat_references import load_recording
from study_c_continuous_leg_optics import (
    frontal_features,
    frontal_trials,
    typical_length,
)
from study_c_frontal_knee_alignment import RULES, marked_sides, signed_runs
from study_c_frontal_rgb import OPTICAL_IDS
from study_c_paired_leg_training import score
from study_c_rotation_order import band, knee_gap, sources
from study_c_side_camera_squat import EVIDENCE
from study_c_side_pushups import ROOT, load_config, read, sha256, write_json
from study_c_signed_knee_state import (
    CUTOFFS,
    balanced_samples,
    decide,
    fit_classifiers,
    observations,
    probabilities,
)
from study_c_temporal_optical_knees import feature_sets, signed_comparison

PLAN = ROOT / "configs/c_knee_motion_projection.json"
PREVIOUS = EVIDENCE / "signed_knee_states.json"
YAWS = (-12, 0, 12)


def training_motions():
    rehab = read(EVIDENCE / "rehab_optical_inventory.json")
    manifest = read(ROOT / "docs/C/evidence/v080/symmetry_sources.json")
    by_name = defaultdict(list)
    for r in rehab["rows"]:
        if not r["mocap_erroneous"]:
            by_name[r["recording"]].append(r)
    for name, reps in sorted(by_name.items()):
        full, meta = load_recording(name, manifest)
        if meta["sha256"] != rehab["sources"][name]["sha256"]:
            raise ValueError("Optical recording differs from the frozen inventory")
        raw = full[:, OPTICAL_IDS]
        xyz = np.where(np.isclose(raw[:, :, 3:], 1), raw[:, :, :3], np.nan)
        for r in reps:
            a, b = r["frames"]
            sl = slice(a, b + 1)
            times = np.rint(np.arange(a, b + 1) * 1000 / 30).astype(int)
            meta_ = {
                "person": "REHAB24/" + r["person"],
                "motion": name + "/" + str(r["rep"]),
                "orientation": r["cam17"],
                "source_sha256": meta["sha256"],
                "frames": [a, b],
                "reference": r["symmetry"]["verdict"],
            }
            yield meta_, xyz[sl], knee_gap(xyz[sl]), times, 1
    ui = {
        (r["form"], r["person"], r["rep"]): r
        for r in read(EVIDENCE / "vicon_angle_transfer.json")["training_episodes"]
    }
    for panel in ("reviewed", "confirmation"):
        for key, paths in sorted(sources(panel, False, False).items()):
            old = ui.pop(key)
            if sha256(paths[2]) != old["sha256"]:
                raise ValueError("Vicon marker content changed")
            orig = np.loadtxt(paths[2], delimiter=",").reshape(-1, 39, 3)
            markers = np.where(np.any(orig != 0, axis=2)[:, :, None], orig, np.nan)
            front, back, knee, ankle = (
                markers[:, [s[j] - 1 for s in SIDES]] for j in range(4)
            )
            xyz = np.concatenate(((front + back) / 2, knee, ankle), axis=1)
            delta = knee_flexion(orig, SIDES[1]) - knee_flexion(orig, SIDES[0])
            np.testing.assert_allclose(knee_gap(xyz), delta, rtol=0, atol=1e-6)
            form, person, rep = key
            meta = {
                "person": "UI-PRMD/" + person,
                "motion": form + "/" + str(rep),
                "orientation": "marker coordinates",
                "source_sha256": old["sha256"],
                "frames": [0, len(xyz) - 1],
            }
            yield (
                meta,
                xyz,
                delta,
                np.rint(np.arange(len(xyz)) * 1000 / HZ).astype(int),
                2,
            )
    if ui:
        raise ValueError("Incomplete auxiliary Vicon cohort")


def canonical(xyz, vertical):
    good = np.isfinite(xyz).all(axis=(1, 2))
    edge = max(3, int(np.ceil(0.2 * len(xyz))))
    stand = np.r_[np.arange(edge), np.arange(len(xyz) - edge, len(xyz))]
    stand = np.unique(stand[good[stand]])
    if len(stand) < edge or good.sum() < 5:
        return None
    neutral = xyz[stand]
    length = float(
        np.median(
            np.linalg.norm(neutral[:, :2] - neutral[:, 2:4], axis=2)
            + np.linalg.norm(neutral[:, 2:4] - neutral[:, 4:], axis=2)
        )
    )
    up = np.eye(3)[vertical]
    left = np.median(neutral[:, 0] - neutral[:, 1], axis=0)
    left -= up * (left @ up)
    magnitude = np.linalg.norm(left)
    if (
        length <= 0
        or magnitude <= 0.02 * length
        or np.median((neutral[:, :2] - neutral[:, 4:]) @ up) <= 0
    ):
        return None
    left /= magnitude
    forward = np.cross(left, up)
    middle = xyz[good]
    height = ((middle[:, :2] - middle[:, 4:]) @ up).mean(axis=1)
    low = middle[height <= np.quantile(height, 1 / 3)]
    extension = low[:, 2:4] - (low[:, :2] + low[:, 4:]) / 2
    toward = np.median(extension @ forward)
    if abs(toward) < 1e-4 * length:
        return None
    forward *= np.sign(toward)
    center = np.median(neutral[:, [0, 1, 4, 5]].mean(axis=1), axis=0)
    return (xyz - center) @ np.column_stack((left, up, forward)) / length


def project(front, yaw):
    a = np.deg2rad(yaw)
    across = front[:, :, 0] * np.cos(a) - front[:, :, 2] * np.sin(a)
    depth = 5 - (front[:, :, 0] * np.sin(a) + front[:, :, 2] * np.cos(a))
    xy = np.stack((across, -front[:, :, 1]), axis=2)
    return np.divide(
        1000 * xy,
        depth[:, :, None],
        out=np.full_like(xy, np.nan),
        where=depth[:, :, None] > 1e-6,
    ) + [960, 540]


def label_samples(gap, times, rules):
    verdict = band(gap, times, rules)["verdict"]
    side = marked_sides(signed_runs(gap, times, rules), times)
    labels = np.where(
        side != 0,
        side,
        np.where(np.abs(gap) <= rules.squat_symmetry_pass_max_deg, 0.0, np.nan),
    )
    if verdict == "unknown":
        labels[:] = np.nan
    return verdict, labels


def at_camera_rate(times):
    # The nearest true native sample to each 30 Hz camera instant.
    if np.allclose(np.diff(times), 1000 / 30, atol=1, rtol=0):
        return np.arange(len(times))
    ticks = (
        times[0]
        + np.arange(int(np.floor((times[-1] - times[0] + 0.51) * 30 / 1000)) + 1)
        * 1000
        / 30
    )
    idx = np.searchsorted(times, ticks).clip(0, len(times) - 1)
    prev = (idx - 1).clip(0)
    chosen = np.where(abs(times[prev] - ticks) < abs(times[idx] - ticks), prev, idx)
    if len(np.unique(chosen)) != len(chosen):
        raise ValueError("Optical data are too sparse for this frame rate")
    return chosen


def collected(rules):
    items, ledger = [], []
    for meta, xyz, gap, times, axis in training_motions():
        verdict, labels = label_samples(gap, times, rules)
        if meta.get("reference", verdict) != verdict:
            raise ValueError("Optical reference drift")
        coord = canonical(xyz, axis)
        idx = at_camera_rate(times)
        entry = {
            **meta,
            "reference": verdict,
            "usable_stance": coord is not None,
            "native_frames": len(xyz),
            "camera_frames": len(idx),
        }
        ledger.append(entry)
        if coord is not None and verdict != "unknown":
            items.append(
                {
                    "person": meta["person"],
                    "motion": meta["motion"],
                    "xyz": coord[idx],
                    "y": labels[idx],
                    "times": times[idx],
                }
            )
    if len({(r["person"], r["motion"]) for r in ledger}) != len(ledger):
        raise ValueError("Repeated optical motion")
    return items, ledger


def leg_scale(xy):
    lengths = []
    for i in (0, 1):
        a = typical_length(np.linalg.norm(xy[:, i] - xy[:, 2 + i], axis=1))
        b = typical_length(np.linalg.norm(xy[:, 2 + i] - xy[:, 4 + i], axis=1))
        lengths.append(a + b)
    return np.mean(lengths)


def detector_residuals(rules):
    trials, _ = frontal_trials(rules, retain_points=True)
    result = []
    for r in trials:
        if "image" not in r:
            continue
        # No donor asymmetry label, target angle, or test-person optical readout enters this error field.
        ref = r["optical_pixels"]
        obs = np.where(r["image_observed"][:, :, None], r["image"], np.nan)
        scale = leg_scale(ref)
        sign = np.sign(np.nanmedian(ref[:, 0, 0] - ref[:, 1, 0]))
        if not np.isfinite(scale) or scale <= 0 or not np.isfinite(sign) or not sign:
            continue
        field = (obs - ref) * [sign, 1] / scale
        result.append(
            {
                "person": "REHAB24/" + r["person"],
                "motion": r["recording"] + "/" + str(r["frames"][0]),
                "field": field,
                "times": r["t"],
            }
        )
    return sorted(result, key=lambda r: (r["person"], r["motion"]))


def residual_indices(source, target):
    q = source[0] + (target - target[0]) / (target[-1] - target[0]) * (
        source[-1] - source[0]
    )
    pos = np.searchsorted(source, q).clip(0, len(source) - 1)
    before = (pos - 1).clip(0)
    return np.where(abs(source[before] - q) < abs(source[pos] - q), before, pos)


def design(xy):
    valid = np.isfinite(xy).all(axis=2)
    legs = frontal_features(xy, valid)
    return np.column_stack((feature_sets(legs)["temporal"], legs.mean(axis=1)))


def auxiliary(items, errors, held):
    donors = [e for e in errors if e["person"] != held]
    if not donors:
        raise ValueError("No independent real detector errors available")
    panels = {"clean": [], "noisy": []}
    selections = Counter()
    for r in items:
        if r["person"] == held:
            continue
        own_excluded = [e for e in donors if e["person"] != r["person"]]
        by_mode = {k: [] for k in panels}
        for yaw in YAWS:
            xy = project(r["xyz"], yaw)
            seed = hashlib.sha256(
                f"{r['person']}/{r['motion']}/{yaw}".encode()
            ).digest()
            error = own_excluded[int.from_bytes(seed[:8], "big") % len(own_excluded)]
            field = error["field"][residual_indices(error["times"], r["times"])]
            scale = leg_scale(xy)
            selections[error["person"], error["motion"]] += 1
            for mode, observed in (("clean", xy), ("noisy", xy + scale * field)):
                by_mode[mode].append(design(observed)[::3])
        # Viewing the same optical repetition at three angles does not create three independent repetitions.
        for k, xx in by_mode.items():
            panels[k].append(
                {
                    "person": r["person"],
                    "x": np.vstack(xx),
                    "y": np.tile(r["y"][::3], len(xx)),
                }
            )
    return panels, {p + "/" + m: n for (p, m), n in sorted(selections.items())}


def study(extension, phones, out):
    if out.exists():
        raise FileExistsError(out)
    rules = load_config(RULES).rules
    trials = observations(extension, phones, rules)
    aux, ledger = collected(rules)
    errors = detector_residuals(rules)
    old = {(r["person"], *r["frames"]): r for r in read(PREVIOUS)["rows"]}
    rows = []
    folds = {}
    for held in sorted({r["person"] for r in trials}):
        real = [r for r in trials if r["person"] != held]
        rx, ry, rw, rm = balanced_samples(real)
        panels, selected = auxiliary(aux, errors, held)
        fitted = {"camera": fit_classifiers(rx, ry, rw, ("fourier",))["fourier"]}
        details = {"real": rm, "residual_usage": selected}
        for k, group in panels.items():
            x, y, w, meta = balanced_samples(group)
            if any(held in g["people"] for g in meta.values()) or any(
                n.startswith(held + "/") for n in selected
            ):
                raise ValueError("Test person entered auxiliary fitting")
            weights = np.r_[0.5 * rw, 0.5 * w * rw.sum() / w.sum()]
            if not np.isclose(weights.sum(), rw.sum()):
                raise ValueError("Unbalanced fit domains")
            fitted[k] = fit_classifiers(
                np.vstack((rx, x)), np.r_[ry, y], weights, ("fourier",)
            )["fourier"]
            details[k] = meta
        folds[held] = details
        for r in (r for r in trials if r["person"] == held):
            prev = old.pop((held, *r["frames"]))
            row = {f: r[f] for f in ("source", "person", "frames", "reference")}
            row["methods"] = {}
            for k, model in fitted.items():
                probs = probabilities(model, r["x"])
                for c in CUTOFFS:
                    obs = decide(probs, r["time"], c, rules)
                    result = {
                        **obs,
                        **signed_comparison(obs, r["ref_mask"], r["time"], rules),
                    }
                    if (
                        k == "camera"
                        and result != prev["methods"][f"person/fourier/{c:.2f}"]
                    ):
                        raise ValueError("Camera-only reference failed to replicate")
                    row["methods"][f"{k}/{c:.2f}"] = result
            rows.append(row)
    if old:
        raise ValueError("Missing held camera repetitions")
    tables = {}
    for field in ("source", "person"):
        tables[field] = {}
        for val in sorted({r[field] for r in rows}):
            batch = [{**r, **r["methods"]} for r in rows if r[field] == val]
            table = {k: score(batch, k) for k in rows[0]["methods"]}
            for k, v in table.items():
                v["errors_with_emitted_same_side_run"] = sum(
                    r["reference"] == "fail"
                    and r[k]["decision"] == "fail"
                    and r[k]["sustained_same_side"]
                    for r in batch
                )
            tables[field][val] = table
            if field == "source":
                print(
                    val,
                    [
                        (
                            k,
                            round(v["macro_f1"], 3),
                            v["false_positive"],
                            v["rejected_known"],
                            v["same_side_frames"],
                            v["errors_with_emitted_same_side_run"],
                        )
                        for k, v in table.items()
                    ],
                    flush=True,
                )
    write_json(
        out,
        {
            "plan_sha256": sha256(PLAN),
            "previous_sha256": sha256(PREVIOUS),
            "training_motions": ledger,
            "training_folds": folds,
            "tables": tables,
            "rows": rows,
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capital-extension", type=Path, required=True)
    parser.add_argument("--phones", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    study(args.capital_extension, args.phones, args.out)
