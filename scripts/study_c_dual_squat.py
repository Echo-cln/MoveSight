"""Pair unseen squat repetitions using only gross motion before comparing bilateral knees."""

import csv
import json
from argparse import ArgumentParser
from collections import Counter
from itertools import pairwise
from pathlib import Path

import numpy as np
from fetch_c_dual_prefixes import CACHE, HASHES
from study_c_frontal_rgb import current_result
from study_c_rotation_order import band, knee_gap
from study_c_side_pushups import ROOT, SetContext, load_config, sha256, write_json

DIMS = ((900, 1600), (1080, 1920), (1440, 2560), (2160, 3840))
COCO = (11, 12, 13, 14, 15, 16)


def optical_markers(path, seconds=30):
    lines = [s for s in path.read_text(encoding="utf8").splitlines() if s.strip()]
    if lines[2].split()[:2] != ["120", "120"] or lines[2].split()[4] != "m":
        raise ValueError("Unexpected source TRC rate/units")
    names = lines[3].split()[2:]
    records = np.genfromtxt(lines[5:], delimiter="\t", usecols=range(2 + 3 * len(names)))
    count = len(records) if seconds is None else seconds * 120
    if (
        len(set(names)) != len(names)
        or not np.array_equal(records[:, 0], np.arange(1, count + 1))
        or not np.allclose(records[:, 1], np.arange(count) / 120, atol=1e-5, rtol=0)
    ):
        raise ValueError("TRC timeline mismatch")
    xyz = records[:, 2:].reshape(len(records), len(names), 3)
    xyz[np.all(xyz == 0, axis=2)] = np.nan
    front = xyz[:, [names.index(s + "ASI") for s in "LR"]]
    rear = xyz[:, [names.index(s + "PSI") for s in "LR"]]
    knees = xyz[:, [names.index(s + "KNE") for s in "LR"]]
    ankles = xyz[:, [names.index(s + "ANK") for s in "LR"]]
    return np.concatenate((front, rear), axis=1), knees, ankles


def optical(path, seconds=30):
    pelvis, knees, ankles = optical_markers(path, seconds)
    front, rear = pelvis[:, :2], pelvis[:, 2:]
    center = (front + rear) / 2
    heights = np.mean(center[:, :, 1] - ankles[:, :, 1], axis=1)
    signals = {
        k: knee_gap(np.concatenate((hips, knees, ankles), axis=1))
        for k, hips in (("midpoint", center), ("anterior", front), ("posterior", rear))
    }
    return heights, signals


def camera(path, person, seconds=30, *, joints=COCO):
    samples = np.full((seconds * 30, len(joints), 3), np.nan)
    with path.open(encoding="utf8", newline="") as stream:
        for r in csv.DictReader(stream):
            if not r["frame"]:
                continue
            key, n = int(r["keypoint"]), int(r["frame"])
            if (
                int(r["subject_id"]) != int(person)
                or r["view_type"] != "f"
                or r["person"] != "0"
                or not 0 <= n < len(samples)
            ):
                raise ValueError("Front source participant or frame changed")
            if key in joints:
                joint = joints.index(key)
                if np.isfinite(samples[n, joint]).any():
                    raise ValueError("Repeated keypoint")
                samples[n, joint] = [float(r[k]) for k in ("x", "y", "confidence")]
    if not np.isfinite(samples).all():
        raise ValueError("Incomplete front data")
    return samples


def smooth(values):
    from scipy.ndimage import median_filter

    good = np.flatnonzero(np.isfinite(values))
    if len(good) < 0.95 * len(values) or np.diff(np.r_[0, good, len(values) - 1]).max() > 4:
        raise ValueError("Incomplete gross motion clock signal")
    return median_filter(np.interp(np.arange(len(values)), good, values[good]), size=5, mode="nearest")


def valleys_and_cycles(h):
    from scipy.signal import find_peaks

    standing = float(np.quantile(h, 0.9))
    if standing <= 0:
        raise ValueError("Vertical hip-above-ankle reference is inverted")
    troughs, _ = find_peaks(-h, distance=18, prominence=0.12 * standing)
    bounds = [0, *map(int, troughs), len(h) - 1]
    tops = []
    for left, right in pairwise(bounds):
        local = h[left : right + 1]
        peak = int(local.argmax())
        threshold = max(0.9 * standing, local[peak] - 0.025 * standing)
        above = np.flatnonzero(local >= threshold)
        groups = np.split(above, np.flatnonzero(np.diff(above) > 1) + 1)
        plateau = next((g for g in groups if peak in g), [])
        tops.append(left + int(np.median(plateau)) if len(plateau) >= 3 else None)
    cycles = []
    for i, trough in enumerate(troughs):
        lo, hi = tops[i], tops[i + 1]
        if lo is None or hi is None or not lo < trough < hi or not 18 <= hi - lo <= 240:
            continue
        if min(h[lo], h[hi]) - h[trough] >= 0.12 * standing:
            cycles.append((lo + 1, int(trough), hi))
    return troughs, cycles


def align(cam, opt):
    scores = {}
    for lag in range(-150, 151):
        start, end = max(0, -lag), min(len(cam), len(opt) - lag)
        if end - start < 30:
            continue
        a, b = cam[start:end], opt[start + lag : end + lag]
        if np.std(a) > 0 and np.std(b) > 0:
            scores[lag] = float(np.corrcoef(a, b)[0, 1])
    if not scores:
        return {"accepted": False, "reason": "flat gross motion"}, None, [], []
    best = max(scores, key=scores.get)
    alternative = max(score for lag, score in scores.items() if abs(lag - best) >= 15)
    cv, cycles = valleys_and_cycles(cam)
    ov, _ = valleys_and_cycles(opt)
    matched = []
    rejected = []
    for first, turn, last in cycles:
        if not len(ov) or first + best < 0 or last + best >= len(opt):
            rejected.append([first, turn, last, "outside paired observation"])
            continue
        nearest = int(ov[np.argmin(abs(ov - turn - best))])
        if abs(nearest - turn - best) > 4.5:
            rejected.append([first, turn, last, "optical turn >150ms away"])
            continue
        matched.append([first, turn, last, nearest])
    unique = len({m[3] for m in matched}) == len(matched)
    accepted = scores[best] >= 0.85 and scores[best] - alternative >= 0.05 and len(matched) >= 2 and unique
    qa = {
        "accepted": accepted,
        "lag_frames": best,
        "lag_ms": round(best * 1000 / 30),
        "correlation": round(scores[best], 5),
        "alternative": round(alternative, 5),
        "margin": round(scores[best] - alternative, 5),
        "camera_valleys": list(map(int, cv)),
        "optical_valleys_on_30hz": list(map(int, ov)),
        "camera_complete_cycles": len(cycles),
        "timed_matches": len(matched),
        "one_to_one": unique,
        "rejected": rejected,
    }
    return qa, best, matched, cycles


def classify(camera_points, first, last, subject, cfg):
    sub = camera_points[first : last + 1]
    times = np.rint(np.arange(first, last + 2) * 1000 / 30).astype(int)
    ctx = SetContext(
        subject, "set", 1, "squat", "manual", "squat_front_v1", ("squat_symmetry",), cfg.digest(), "offline"
    )
    out = {}
    for w, h in DIMS:
        coords = np.zeros((len(sub), 6, 4))
        coords[:, :, :2] = sub[:, :, :2] / [w, h]
        coords[:, :, 3] = sub[:, :, 2]
        result = current_result(
            coords, first, times, ctx, cfg, image_size=(w, h), has_presence=False, components=True
        )
        out[f"{w}x{h}"] = result
    return out


def paired_study(people, cache, seconds):
    cfg = load_config(ROOT / "configs/experimental_shoulder_travel.json")
    results = []
    probes = []
    for person in people:
        points = camera(cache / f"03_markerless_data/{person}/front/Squat.csv", person, seconds)
        height, signals = optical(cache / f"02_markerbased_data/{person}/Squat.trc", seconds)
        valid = (points[:, [0, 1, 4, 5], 2] >= cfg.rules.min_visibility).all(axis=1)
        cam = (points[:, 4:, 1] - points[:, :2, 1]).mean(axis=1)
        cam[~valid] = np.nan
        ch, oh = smooth(cam), smooth(height[::4])
        qa, lag, matched, cycles = align(ch, oh)
        _, independent = valleys_and_cycles(oh)
        opt_clock = np.arange(len(height)) * 1000 / 120
        optical_only = []
        for first, turn, last in independent:
            lo, hi = first * 4, (last + 1) * 4
            optical_only.append(
                {
                    "first": lo,
                    "turn": turn * 4,
                    "last": hi - 1,
                    "optical": band(signals["midpoint"][lo:hi], opt_clock[lo:hi], cfg.rules),
                }
            )
        probes.append({"person": person, "clock": qa, "independent_optical_cycles": optical_only})
        if not qa["accepted"]:
            continue
        for first, turn, last, opt_turn in matched:
            lo, hi = (first + lag) * 4, (last + lag + 1) * 4
            refs = {k: band(v[lo:hi], opt_clock[lo:hi], cfg.rules) for k, v in signals.items()}
            tested = classify(points, first, last, person, cfg)
            results.append(
                {
                    "person": person,
                    "camera_first": first,
                    "camera_turn": turn,
                    "camera_last": last,
                    "matched_optical_valley_frame": opt_turn * 4,
                    "optical_first": lo,
                    "optical_last": hi - 1,
                    "reference": refs,
                    "resolutions": tested,
                    "verdict_agreement_across_dimensions": len({v["verdict"] for v in tested.values()})
                    == 1,
                }
            )
    tables = {
        k: dict(
            Counter(
                r["resolutions"]["1080x1920"]["verdict"]
                for r in results
                if r["reference"]["midpoint"]["verdict"] == k
            )
        )
        for k in ("pass", "fail", "unknown")
    }
    return {
        "profile": cfg.digest(),
        "subjects": probes,
        "matched_reps": results,
        "tables_1080x1920": tables,
    }


def study(out):
    files = json.loads(HASHES.read_text(encoding="utf8"))
    for n, v in files.items():
        if sha256(CACHE / n) != v["sha256"]:
            raise ValueError("Changed source " + n)
    plan = json.loads((ROOT / "configs/c_dual_sensor_scout.json").read_text(encoding="utf8"))
    result = paired_study(plan["subjects"], CACHE, 30)
    write_json(
        out,
        dict(
            source=str(19720803), plan="configs/c_dual_sensor_scout.json", source_prefixes=files, **result
        ),
    )
    print(len(result["matched_reps"]), result["tables_1080x1920"], flush=True)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    if args.out.exists():
        p.error("Use a new output file")
    study(args.out)
