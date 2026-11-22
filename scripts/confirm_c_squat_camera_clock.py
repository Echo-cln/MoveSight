"""Estimate RGB/OptiTrack lag without knee signals and transport previously locked alarms."""

import argparse
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from capture_c_frontal_rgb import IMAGE_SIZE
from compare_c_trunk_views import verify
from fetch_c_symmetry_floor import CACHE
from study_c_frontal_knee_alignment import RULES, marked_sides
from study_c_frontal_rgb import EVIDENCE, OPTICAL_IDS, load_capture, segments
from study_c_knee_phase_progress import signed_gap
from study_c_side_pushups import ROOT, load_config, read, sha256, write_json
from study_c_temporal_optical_knees import signed_comparison

PLAN = ROOT / "configs/c_squat_clock_confirmation.json"
PREVIOUS = ROOT / "docs/C/evidence/effectiveness/knee_phase_progress.json"
LAGS = np.arange(-45, 46, dtype=int)


def heights(points):
    return (points[:, 2:, 1] - points[:, :2, 1]).mean(axis=1)


def estimate(height, optical, ids):
    indices = ids[:, None] + LAGS[None, :]
    inside = (indices[:, 0] >= 0) & (indices[:, -1] < len(optical))
    target = optical[np.clip(indices, 0, len(optical) - 1)]
    ok = inside & np.isfinite(height) & np.isfinite(target).all(axis=1)
    if ok.sum() < 12:
        return None, int(ok.sum())
    x, y = height[ok], target[ok]
    x, y = x - x.mean(), y - y.mean(axis=0)
    den = np.linalg.norm(x) * np.linalg.norm(y, axis=0)
    if (den == 0).any():
        return None, int(ok.sum())
    return (x @ y) / den, int(ok.sum())


def choose(rows):
    supported = [r["curve"] for r in rows if r["curve"] is not None]
    if not supported:
        return None
    median = np.median(supported, axis=0)
    i = max(range(len(LAGS)), key=lambda j: (median[j], -abs(LAGS[j]), -LAGS[j]))
    return {
        "lag_frames": int(LAGS[i]),
        "training_repetitions": len(supported),
        "median_correlation": float(median[i]),
        "at_zero": float(median[45]),
    }


def shifted(windows, lag):
    def instant(ms):
        frame = round(ms * 30 / 1000)
        if ms != round(frame * 1000 / 30):
            raise ValueError("Alarm is not on a native frame")
        return round((frame + lag) * 1000 / 30)

    return [
        {"ms": [instant(t) for t in w["ms"]], "more_flexed": w["more_flexed"]}
        for w in windows
    ]


def run(out):
    rules = load_config(RULES).rules
    files = read(ROOT / "docs/C/evidence/v080/symmetry_sources.json")
    prior = {
        (r["person"].split("/")[1], *r["frames"]): r
        for r in read(PREVIOUS)["rows"]
        if r["source"] == "REHAB24"
    }
    pose_file = EVIDENCE / "frontal_poses.jsonl.gz"
    detections = load_capture(pose_file)
    by_movie = defaultdict(list)
    for movie, poses in detections.items():
        member = "Ex6/" + movie + "-c17-30fps.npy"
        uv = np.load(
            verify(CACHE / "squat2d" / member, files[member]["sha256"]),
            allow_pickle=False,
        )
        points = uv[:, [OPTICAL_IDS[i] for i in (0, 1, 4, 5)]].astype(float)
        finite = ((points >= 0) & (points < IMAGE_SIZE)).all(axis=(1, 2))
        optical = heights(points)
        optical[~finite] = np.nan
        for rep in sorted(
            (s for s in segments() if s["video_id"] == movie),
            key=lambda s: int(s["first_frame"]),
        ):
            a, b = int(rep["first_frame"]), int(rep["last_frame"])
            ids = np.arange(a, b + 1)
            raw = np.stack([poses[m][[0, 1, 4, 5]] for m in ids])
            good = (
                ((raw[:, :, :2] >= 0) & (raw[:, :, :2] <= 1)).all(axis=(1, 2))
                & (raw[:, :, 3] >= rules.min_visibility).all(axis=1)
                & (raw[:, :, 4] >= rules.min_presence).all(axis=1)
            )
            height = heights(raw[:, :, :2] * IMAGE_SIZE)
            height[~good] = np.nan
            curve, n = estimate(height, optical, ids)
            old = prior.pop((rep["person_id"], a, b))
            by_movie[movie].append(
                {
                    "person": "REHAB24/" + rep["person_id"],
                    "frames": [a, b],
                    "curve": curve,
                    "common_frames": n,
                    "previous": old,
                }
            )
    if prior:
        raise ValueError("Unmatched camera repetitions")
    output, diagnoses = {}, []
    for movie, rows in by_movie.items():
        split = len(rows) // 2
        output[movie] = {
            name: choose(subset)
            for name, subset in (
                ("all", rows),
                ("first_half", rows[:split]),
                ("second_half", rows[split:]),
                ("odd", rows[::2]),
                ("even", rows[1::2]),
            )
        }
        for i, r in enumerate(rows):
            fit = choose(rows[:i] + rows[i + 1 :])
            base = r["previous"]
            reference = base["optical_windows"]
            a, b = r["frames"]
            t = np.rint(np.arange(a, b + 1) * 1000 / 30).astype(int)
            mask = np.zeros(len(t), int)
            for w in reference:
                x, y = w["ms"]
                mask[(t >= x) & (t <= y)] = 1 if w["side"] == "right" else -1
            before = base["methods"]["prior_cycle_limit"]
            trials = {}
            for name, lag in (
                ("native", 0),
                ("non_knee_clock", fit["lag_frames"] if fit else None),
            ):
                if lag is None:
                    continue
                windows = shifted(before["windows_ms"], lag)
                match = signed_comparison({"windows_ms": windows}, mask, t, rules)
                if name == "native" and any(before[k] != v for k, v in match.items()):
                    raise ValueError("Frozen signed overlap changed")
                gaps = [
                    signed_gap([w["ms"][0], w["ms"][-1]], v["ms"])
                    for w in windows
                    for v in reference
                ]
                nearest = min(gaps, key=abs) if gaps else None
                trials[name] = {
                    **match,
                    "alarm_ms": windows,
                    "nearest_gap_ms": nearest,
                    "any_overlap_frames": int(
                        np.sum((marked_sides(windows, t) != 0) & (mask != 0))
                    ),
                }
            diagnoses.append(
                {
                    "movie": movie,
                    "person": r["person"],
                    "frames": r["frames"],
                    "reference": base["reference"],
                    "common_frames": r["common_frames"],
                    "held_lag": fit,
                    "trials": trials,
                }
            )
    flagged = [
        r
        for r in diagnoses
        if r["reference"] == "fail"
        and r["trials"]["native"]["nearest_gap_ms"] is not None
    ]
    summary = {}
    for name in ("native", "non_knee_clock"):
        gaps = [
            r["trials"][name]["nearest_gap_ms"] for r in flagged if name in r["trials"]
        ]
        summary[name] = {
            "available": len(gaps),
            "median_absolute_gap_ms": float(np.median(np.abs(gaps))) if gaps else None,
            "signed_gap_ms": gaps,
            "same_side_frames": sum(
                r["trials"][name]["same_side_frames"]
                for r in flagged
                if name in r["trials"]
            ),
            "sustained_signed_hits": sum(
                r["trials"][name]["sustained_same_side"]
                for r in flagged
                if name in r["trials"]
            ),
        }
    print("Recording lags", {k: v["all"] for k, v in output.items()})
    print(
        "Held camera lags",
        dict(Counter(r["held_lag"]["lag_frames"] for r in diagnoses if r["held_lag"])),
    )
    print("Earlier alarms", summary)
    write_json(
        out,
        {
            "plan_sha256": sha256(PLAN),
            "prior_sha256": sha256(PREVIOUS),
            "poses_sha256": sha256(pose_file),
            "per_movie": output,
            "summary": summary,
            "rows": diagnoses,
        },
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", required=True, type=Path)
    a = p.parse_args()
    if a.out.exists():
        raise FileExistsError(a.out)
    run(a.out)
