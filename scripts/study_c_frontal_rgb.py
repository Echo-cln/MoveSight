"""Compare actual frontal RGB detections with synchronized, independently measured OptiTrack knees."""

import gzip
import json
from argparse import ArgumentParser
from collections import Counter, defaultdict
from dataclasses import replace
from itertools import pairwise
from pathlib import Path

import numpy as np
from capture_c_frontal_rgb import (
    FIELDS,
    IMAGE_SIZE,
    JOINTS,
    LOCK,
    MODEL_SHA,
    ROI,
    SEG_SHA,
    segments,
)
from compare_c_trunk_views import angles_3d, verify
from fetch_c_symmetry_floor import CACHE
from study_c_rotation_order import band, knee_gap
from study_c_side_pushups import ROOT, pose_output, read, sha256, write_json

from movesight.coaching._core.contracts.reference import (
    AnalysisContext,
    EventMeta,
    FrameMeta,
    Landmark,
    MotionFrame,
    PoseFrame,
    RepEvent,
    SetContext,
)
from movesight.coaching._core.rules import evaluate_checks
from movesight.coaching._core.rules.side_view import _evaluate
from movesight.coaching.config import load_config

EVIDENCE = ROOT / "docs/C/evidence/camera_followup"
OPTICAL_IDS = (16, 21, 17, 22, 18, 23)
METHODS = ("current_xy", "image_xyz", "model_world")


def media_lock():
    return {name: row["sha256"] for name, row in read(LOCK)["camera"]["members"].items()}


def emit(stream, value):
    stream.write((json.dumps(value, separators=(",", ":"), allow_nan=False) + "\n").encode())


def extract_reference(out):
    catalog = read(ROOT / "docs/C/evidence/v080/symmetry_sources.json")
    names = {Path(k).name.split("-")[0] for k in media_lock()}
    rows = segments()
    with pose_output(out) as stream:
        emit(stream, {"version": 1, "segments": SEG_SHA, "joints": OPTICAL_IDS})
        for key in sorted(names):
            a, b = f"Ex6/{key}-c17-30fps.npy", f"Ex6/{key}-30fps.npy"
            xy = np.load(
                verify(CACHE / "squat2d" / a, catalog[a]["sha256"]), mmap_mode="r", allow_pickle=False
            )
            xyz = np.load(
                verify(CACHE / "squat3d" / b, catalog[b]["sha256"]), mmap_mode="r", allow_pickle=False
            )
            if xy.shape != (len(xyz), 26, 2) or xyz.shape[1:] != (26, 4):
                raise ValueError("Unexpected optical dimensions")
            for r in (r for r in rows if r["video_id"] == key):
                first, last = int(r["first_frame"]), int(r["last_frame"])
                if not 0 <= first <= last < len(xyz):
                    raise ValueError("Invalid source bounds")
                six = xyz[first : last + 1, OPTICAL_IDS]
                gap = angles_3d(six, [0, 2, 4]) - angles_3d(six, [1, 3, 5])
                proj = xy[first : last + 1, OPTICAL_IDS]
                emit(
                    stream,
                    {
                        "clip": key,
                        "person": r["person_id"],
                        "rep": int(r["repetition_number"]),
                        "first": first,
                        "last": last,
                        "extra_person": r["extra_person_in_cam17"],
                        "optical_sha": catalog[b]["sha256"],
                        "xy_sha": catalog[a]["sha256"],
                        "signed_deg": [float(g) if np.isfinite(g) else None for g in gap],
                        "projected_pixels": [
                            [p.round(2).tolist() if np.isfinite(p).all() else None for p in frame]
                            for frame in proj
                        ],
                    },
                )


def load_capture(path, *, mirror=False):
    clips = defaultdict(dict)
    with gzip.open(path, "rt", encoding="utf8") as stream:
        header = json.loads(next(stream))
        expected = {
            "version": 1,
            "model": MODEL_SHA,
            "segments": SEG_SHA,
            "media": media_lock(),
            "size": list(IMAGE_SIZE),
            "fields": list(FIELDS),
            "roi": list(ROI),
            "joints": list(JOINTS),
        }
        if any(header.get(k) != v for k, v in expected.items()) or header.get("horizontal_flip_corrected", False) != mirror:
            raise ValueError("Detector fixture does not match the acquisition protocol")
        for line in stream:
            key, i, t, pts = json.loads(line)
            arr = np.array(pts, dtype=float)
            if (
                i in clips[key]
                or t != round(i * 1000 / 30)
                or (pts and (arr.shape != (len(JOINTS), len(FIELDS)) or not np.isfinite(arr).all()))
            ):
                raise ValueError("Invalid detector timeline: " + key)
            clips[key][i] = arr if pts else np.full((len(JOINTS), len(FIELDS)), np.nan)
    return clips


def current_result(
    raw, first, times, context, cfg, *, image_size=IMAGE_SIZE, has_presence=True, components=False,
    frame_ids=None, public=False
):
    ids = list(range(first, first + len(raw))) if frame_ids is None else list(frame_ids)
    if len(ids) != len(raw) or not ids or ids[0] != first or any(a >= b for a, b in pairwise(ids)):
        raise ValueError("Invalid original frame IDs for frontal replay")
    analysis = AnalysisContext(context)
    name = f"{context.session_id}-{first}"
    pairs = []
    for n, points in enumerate(raw):
        ts = int(times[n])
        meta = FrameMeta("1.0.1", context.session_id, ids[n], ts, *image_size, ts * 1_000_000)
        joints = [None] * 33
        for j, point in zip(JOINTS, points, strict=True):
            if np.isfinite(point[: 5 if has_presence else 4]).all():
                joints[j] = Landmark(*map(float, point[:4]), float(point[4]) if has_presence else None)
        tracked = any(p is not None for p in joints)
        pose = PoseFrame(
            meta,
            tuple(joints),
            "tracked" if tracked else "no_person",
            "front",
            "manual",
            None,
            (),
            analysis,
        )
        motion = MotionFrame(
            meta,
            context.set_id,
            "squat",
            "unknown",
            int(times[0]),
            name,
            0,
            tracked,
            (),
            None,
            None,
            analysis,
        )
        pairs.append((pose, motion))
    end = int(times[-1])
    em = EventMeta(
        "1.0.1", name + "-closed", context.session_id, context.set_id, 1, end, end * 1_000_000, "motion"
    )
    closed = RepEvent(
        em,
        "rep.closed",
        name,
        "squat",
        1,
        "completed",
        int(times[0]),
        end,
        first,
        ids[-1] + 1,
        1,
        None,
    )
    if public:
        from replay_c_grouped_range import public_final
        check = public_final(context, pairs, closed, cfg, "squat_symmetry")
    else:
        (check,) = evaluate_checks(pairs, closed, context, cfg.rules)
    result = {
        "verdict": check.verdict,
        "reason": check.reason_code,
        "metrics": {m.code: m.value for m in check.metrics},
    }
    if components:
        for mode in ("projected_knee_angles", "bilateral_shortening"):
            component = _evaluate(
                "squat_symmetry", pairs, closed, context, replace(cfg.rules, squat_symmetry_mode=mode), True
            )
            result[mode] = {"verdict": component.verdict, "reason": component.reason_code}
    return result


def observed_band(signal, times, rules):
    """Consecutive valid samples establish duration; missing samples break the run."""
    mask = np.isfinite(signal)
    borders = np.r_[times[0], times[:-1][mask], times[-1]]
    gap = int(np.diff(borders).max())
    base = band(signal, times[:-1], rules)
    adequate = (
        mask.sum() >= rules.min_valid_samples
        and mask.mean() >= rules.min_valid_coverage
        and gap <= rules.max_gap_ms
    )
    verdict = base["verdict"]
    if not adequate:
        verdict = "unknown"
    elif base["max_gap_deg"] is not None and np.nanmax(np.abs(signal)) <= rules.squat_symmetry_pass_max_deg:
        verdict = "pass"
    return dict(base, verdict=verdict, coverage=round(float(mask.mean()), 4), longest_unobserved_gap_ms=gap)


def compare(row, raw, cfg):
    key, first, last = row["clip"], row["first"], row["last"]
    times = np.rint(np.arange(first, last + 2) * 1000 / 30).astype(int)
    ref = np.asarray(row["signed_deg"], dtype=float)
    if ref.shape != (len(raw),) or len(times) != len(raw) + 1:
        raise ValueError("Mismatched reference and camera interval")
    ctx = SetContext(
        key, "set", 1, "squat", "manual", "squat_front_v1", ("squat_symmetry",), cfg.digest(), "offline"
    )
    current = current_result(raw, first, times, ctx, cfg)
    rules = cfg.rules
    observed = (
        (raw[:, :, 3] >= rules.min_visibility)
        & (raw[:, :, 4] >= rules.min_presence)
        & (raw[:, :, :2] >= 0).all(axis=2)
        & (raw[:, :, :2] <= 1).all(axis=2)
    ).all(axis=1)
    xy_depth = raw[:, :, :3] * [IMAGE_SIZE[0], IMAGE_SIZE[1], IMAGE_SIZE[0]]
    diagnostics = {}
    for method, points in (("image_xyz", xy_depth), ("model_world", raw[:, :, 5:])):
        values = knee_gap(points)
        values[~observed] = np.nan
        diagnostics[method] = observed_band(values, times, rules)
    projected = np.array(
        [[p if p is not None else [np.nan, np.nan] for p in f] for f in row["projected_pixels"]]
    )
    screen = xy_depth[:, :, :2]
    ids = [1, 0, 3, 2, 5, 4]
    # Compare subject location without allowing optical points into detector inference or C input.
    distances = np.linalg.norm(screen - projected, axis=2)
    swapped = np.linalg.norm(screen - projected[:, ids], axis=2)

    def residual(a):
        vals = a[np.isfinite(a)]
        return [round(float(np.quantile(vals, p)), 2) for p in (0.5, 0.9)] if len(vals) else [None, None]

    both = np.isfinite(screen).all(axis=(1, 2)) & np.isfinite(projected).all(axis=(1, 2))
    centers = np.linalg.norm(np.mean(screen[both], axis=1) - np.mean(projected[both], axis=1), axis=1)
    association = {
        "same_side_px_p50_p90": residual(distances),
        "swapped_px_p50_p90": residual(swapped),
        "center_px_p50_p90": residual(centers),
        "frames_with_six_joints": int(both.sum()),
    }
    reference = band(ref, times[:-1], rules)
    if not np.isfinite(ref).all():
        reference["verdict"] = "unknown"
    return {k: row[k] for k in ("clip", "person", "rep", "first", "last", "extra_person")} | dict(
        frames=len(raw),
        valid_frames=int(observed.sum()),
        reference=reference,
        current_xy=current,
        **diagnostics,
        association=association,
    )


def score(poses, references, out):
    clips = load_capture(poses)
    cfg = load_config(ROOT / "configs/experimental_shoulder_travel.json")
    rows = []
    used = defaultdict(set)
    with gzip.open(references, "rt", encoding="utf8") as stream:
        if json.loads(next(stream)) != {"version": 1, "segments": SEG_SHA, "joints": list(OPTICAL_IDS)}:
            raise ValueError("Wrong optical fixture")
        for line in stream:
            row = json.loads(line)
            key, first, last = row["clip"], row["first"], row["last"]
            indices = set(range(first, last + 1))
            if used[key] & indices:
                raise ValueError("Overlap in segmentation")
            used[key].update(indices)
            raw = np.stack([clips[key][i] for i in range(first, last + 1)])
            rows.append(compare(row, raw, cfg))
    expected = {Path(k).name.split("-")[0] for k in media_lock()}
    if set(clips) != expected or set(used) != expected:
        raise ValueError("Incomplete recording selection")
    for key, indices in used.items():
        bounds = {r["last"] + 1 for r in rows if r["clip"] == key}
        if set(clips[key]) != indices | bounds:
            raise ValueError("Source timeline mismatch")
    tables = {
        m: {
            label: dict(Counter(r[m]["verdict"] for r in rows if r["reference"]["verdict"] == label))
            for label in ("pass", "fail", "unknown")
        }
        for m in METHODS
    }
    write_json(
        out,
        {
            "profile": cfg.digest(),
            "detector_sha": sha256(poses),
            "reference_sha": sha256(references),
            "people": sorted({r["person"] for r in rows}),
            "reps": len(rows),
            "tables": tables,
            "rows": rows,
        },
    )
    print(len(rows), tables, flush=True)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--extract-reference", action="store_true")
    parser.add_argument("--poses", type=Path, default=EVIDENCE / "frontal_poses.jsonl.gz")
    parser.add_argument("--references", type=Path, default=EVIDENCE / "frontal_optical.jsonl.gz")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        parser.error("Use a new output file")
    if args.extract_reference:
        extract_reference(args.references)
    score(args.poses, args.references, args.out)
