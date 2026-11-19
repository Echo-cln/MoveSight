"""Score an independently timed side-phone squat against 120 Hz optical knee and trunk motion."""

import argparse
import csv
from pathlib import Path

import numpy as np
from fetch_c_dual_prefixes import CACHE, fetch_prefix
from study_c_dual_squat import DIMS, align, smooth
from study_c_frontal_rgb import (
    AnalysisContext,
    EventMeta,
    FrameMeta,
    Landmark,
    MotionFrame,
    PoseFrame,
    RepEvent,
    SetContext,
    evaluate_checks,
    load_config,
)
from study_c_grouped_floor import score
from study_c_side_pushups import ROOT, read, sha256, write_json

EVIDENCE = ROOT / "docs/C/evidence/effectiveness"
OLD = ROOT / "docs/C/evidence/camera_followup"
CHECKS = ("squat_depth", "squat_torso_control")
WINDOWS = {"02": 30, "04": 30, "08": 12}
COCO_TO_MP = {5: 11, 6: 12, 11: 23, 12: 24, 13: 25, 14: 26, 15: 27, 16: 28}


def source_files(person, fetch):
    seconds = WINDOWS[person]
    cache = CACHE if seconds == 30 else CACHE / "first_12s"
    side = f"03_markerless_data/{person}/side/Squat.csv"
    optical = f"02_markerbased_data/{person}/Squat.trc"
    side_hash = read(EVIDENCE / "side_prefixes.json")[side]["sha256"]
    lock = read(EVIDENCE / "side_sources.json")
    if fetch:
        fetch_prefix(
            (lock["archive"], side, lock["size"], lock["members"][side]),
            seconds=seconds,
            cache=cache,
        )
        archive = "02_markerbased_data.zip"
        marker_lock = read(
            OLD
            / ("dual_sources.json" if seconds == 30 else "dual_scout_inventory.json")
        )[archive]
        fetch_prefix(
            (archive, optical, marker_lock["bytes"], marker_lock["members"][optical]),
            seconds=seconds,
            cache=cache,
        )
    if sha256(cache / side) != side_hash:
        raise ValueError("Changed camera source")
    if seconds == 30:
        opt_hash = read(OLD / "dual_prefixes.json")[optical]["sha256"]
    else:
        opt_hash = read(OLD / "dual_error_screen.json")["confirmation_sha"][optical][
            "sha256"
        ]
    if sha256(cache / optical) != opt_hash:
        raise ValueError("Changed optical source")
    return cache / side, cache / optical


def camera(path, person, seconds):
    array = np.full((seconds * 30, 17, 3), np.nan)
    with path.open(encoding="utf8", newline="") as f:
        for r in csv.DictReader(f):
            i, j = int(r["frame"]), int(r["keypoint"])
            if (
                not 0 <= i < len(array)
                or not 0 <= j < 17
                or r["person"] != "0"
                or int(r["subject_id"]) != int(person)
                or r["view_type"] != "s"
                or r["action_type"].lower() not in {"squat", "蹲起"}
            ):
                raise ValueError("Unexpected side-camera record")
            if np.isfinite(array[i, j]).any():
                raise ValueError("Duplicate camera record")
            array[i, j] = [float(r[k]) for k in ("x", "y", "confidence")]
    if not np.isfinite(array).all() or np.any(
        (array[:, :, 2] < 0) | (array[:, :, 2] > 1)
    ):
        raise ValueError("Incomplete side-camera table")
    return array


def optical(path, seconds, *, extra_markers=()):
    lines = [s for s in path.read_text(encoding="utf8").splitlines() if s.strip()]
    if lines[2].split()[:2] != ["120", "120"] or lines[2].split()[4] != "m":
        raise ValueError("Unexpected optical rate or units")
    names = lines[3].split()[2:]
    data = np.genfromtxt(lines[5:], delimiter="\t", usecols=range(2 + 3 * len(names)))
    if (
        len(set(names)) != len(names)
        or len(data) != seconds * 120
        or not np.array_equal(data[:, 0], np.arange(1, len(data) + 1))
        or not np.allclose(data[:, 1], np.arange(len(data)) / 120, atol=1.0e-5, rtol=0)
    ):
        raise ValueError("Unexpected optical timeline")
    xyz = data[:, 2:].reshape(len(data), len(names), 3)
    xyz[(xyz == 0).all(axis=2)] = np.nan
    return {
        name: xyz[:, names.index(name)]
        for name in (
            "LASI",
            "RASI",
            "LPSI",
            "RPSI",
            "LKNE",
            "RKNE",
            "LANK",
            "RANK",
            "LSHO",
            "RSHO",
            *extra_markers,
        )
    }


def streak(mask, hz=120):
    ids = np.flatnonzero(mask)
    groups = np.split(ids, np.flatnonzero(np.diff(ids) != 1) + 1)
    return max(((len(g) - 1) * 1000 / hz for g in groups if len(g)), default=0.0)


def marker_series(p, kind):
    anterior, posterior, knee, ankle, shoulder = (
        np.stack([p[side + name] for side in "LR"], axis=1)
        for name in ("ASI", "PSI", "KNE", "ANK", "SHO")
    )
    hip = {
        "midpoint": (anterior + posterior) / 2,
        "anterior": anterior,
        "posterior": posterior,
    }[kind]
    u, v = hip - knee, ankle - knee
    product = np.linalg.norm(u, axis=-1) * np.linalg.norm(v, axis=-1)
    cosine = np.divide(
        (u * v).sum(axis=-1),
        product,
        out=np.full_like(product, np.nan),
        where=product > 1.0e-8,
    )
    angles = np.rad2deg(np.arccos(np.clip(cosine, -1, 1)))
    forward = (anterior - posterior).mean(axis=1)[:, [0, 2]]
    length = np.linalg.norm(forward, axis=1)
    axis = np.divide(
        forward,
        length[:, None],
        out=np.full_like(forward, np.nan),
        where=length[:, None] > 0.025,
    )
    line = shoulder.mean(axis=1) - hip.mean(axis=1)
    pitch = np.rad2deg(np.arctan2((axis * line[:, [0, 2]]).sum(axis=1), line[:, 1]))
    height = (hip[:, :, 1] - ankle[:, :, 1]).mean(axis=1)
    return angles, pitch, height


def optical_labels(knees, pitch, rules):
    enough = knees.shape[0] > 12 and np.isfinite(knees).all()
    deep_ms = streak((knees <= rules.squat_depth_pass_max_deg).all(axis=1))
    shallow = enough and (knees >= rules.squat_depth_fail_min_deg).all()
    depth = (
        "pass"
        if enough and deep_ms >= rules.stable_window_ms
        else "fail"
        if shallow
        else "unknown"
    )
    anchor = pitch[: 1 + int(np.ceil(rules.stable_window_ms * 0.12))]
    d = np.abs((pitch - np.median(anchor) + 180) % 360 - 180)
    stable = (
        len(pitch) > len(anchor)
        and np.isfinite(anchor).all()
        and np.ptp(anchor) <= rules.baseline_max_spread_deg
    )
    torso = "unknown"
    if stable and streak(d >= rules.squat_torso_fail_min_deg) >= rules.stable_window_ms:
        torso = "fail"
    elif (
        stable and np.isfinite(d).all() and (d <= rules.squat_torso_pass_max_deg).all()
    ):
        torso = "pass"
    return {
        CHECKS[0]: depth,
        CHECKS[1]: torso,
        "deep_span_ms": round(deep_ms, 3),
        "minimum_internal_deg": [
            round(float(v), 3) if np.isfinite(v) else None
            for v in np.min(knees, axis=0)
        ],
        "maximum_pitch_change_deg": round(float(d.max()), 3)
        if np.isfinite(d).all()
        else None,
        "baseline_stable": bool(stable),
    }


def facing(points, rules):
    # Nose direction relative to visible ear(s) on a true side view determines the anatomical near side.
    signs = []
    for frame in points:
        ears = [p for p in frame[[3, 4]] if p[2] >= rules.min_visibility]
        if not ears or frame[0, 2] < rules.min_visibility:
            continue
        delta = frame[0, 0] - np.median([p[0] for p in ears])
        if abs(delta) >= rules.min_reference_length_px:
            signs.append(int(np.sign(delta)))
    if len(signs) < len(points) * rules.min_valid_coverage or abs(np.mean(signs)) < 0.8:
        return None
    return "right_side" if sum(signs) > 0 else "left_side"


def camera_inputs(raw, person, first, turn, side, size, cfg, *, hz=30):
    ctx = SetContext(
        person,
        "side",
        1,
        "squat",
        "manual",
        "squat_side_v1",
        CHECKS,
        cfg.digest(),
        "offline",
    )
    ctx_frame = AnalysisContext(ctx)
    w, h = size
    pairs = []
    prev = None
    start = round(first * 1000 / hz)
    rep_id = f"{person}-{first}"
    for i, coords in enumerate(raw, first):
        t = round(i * 1000 / hz)
        m = FrameMeta("1.0.1", person, i, t, w, h, t * 1_000_000)
        joints = [None] * 33
        for coco, mp in COCO_TO_MP.items():
            x, y, conf = map(float, coords[coco])
            joints[mp] = Landmark(x / w, y / h, 0.0, conf, None)
        pose = PoseFrame(
            m,
            tuple(joints),
            "tracked",
            side or "unknown",
            "manual",
            None,
            (),
            ctx_frame,
        )
        phase = "lowering" if i < turn - 3 else "rising" if i > turn + 3 else "turning"
        if phase != prev:
            onset = t
            prev = phase
        motion = MotionFrame(
            m, "side", "squat", phase, onset, rep_id, 0, True, (), None, None, ctx_frame
        )
        pairs.append((pose, motion))
    stop = first + len(raw)
    end = round(stop * 1000 / hz)
    event = EventMeta(
        "1.0.1", rep_id + "-close", person, "side", 1, end, end * 1_000_000, "motion"
    )
    rep = RepEvent(
        event,
        "rep.closed",
        rep_id,
        "squat",
        1,
        "completed",
        start,
        end,
        first,
        stop,
        1,
        None,
    )
    return ctx, pairs, rep


def camera_checks(raw, person, first, turn, side, size, cfg, *, hz=30):
    ctx, pairs, rep = camera_inputs(raw, person, first, turn, side, size, cfg, hz=hz)
    return {
        r.check_id: {
            "verdict": r.verdict,
            "reason": r.reason_code,
            "evidence_ms": [r.start_ms, r.end_ms],
        }
        for r in evaluate_checks(pairs, rep, ctx, cfg.rules)
    }


def supported_sizes(cam, rules):
    points = cam[cam[:, :, 2] >= rules.min_visibility, :2]
    if not len(points) or (points < 0).any():
        return [], None
    high = points.max(axis=0)
    return [(w, h) for w, h in DIMS if high[0] < w and high[1] < h], high.tolist()


def study(out, fetch=False):
    if out.exists():
        raise FileExistsError("Use a new output name")
    cfg = load_config(ROOT / "configs/experimental_shoulder_travel.json")
    probes, rows = [], []
    for person, seconds in WINDOWS.items():
        cam_path, opt_path = source_files(person, fetch)
        cam, markers = camera(cam_path, person, seconds), optical(opt_path, seconds)
        sizes, largest = supported_sizes(cam, cfg.rules)
        possible = [f"{w}x{h}" for w, h in sizes]
        signals = {
            k: marker_series(markers, k) for k in ("midpoint", "anterior", "posterior")
        }
        # Independently check the side phone clock. An occluded far leg cannot stand in for a measured signal.
        leg = cam[:, [11, 12, 15, 16]]
        valid = (leg[:, :, 2] >= cfg.rules.min_visibility).all(axis=1)
        ch = (leg[:, 2:, 1] - leg[:, :2, 1]).mean(axis=1)
        ch[~valid] = np.nan
        try:
            clock, lag, matches, _ = align(
                smooth(ch), smooth(signals["midpoint"][2][::4])
            )
        except ValueError as exc:
            clock, lag, matches = {"accepted": False, "reason": str(exc)}, 0, []
        probes.append(
            {
                "person": person,
                "seconds": seconds,
                "clock": clock,
                "valid_clock_frames": int(valid.sum()),
                "largest_confident_xy": largest,
                "compatible_candidate_canvases": possible,
            }
        )
        if not clock["accepted"]:
            continue
        for first, turn, last, opt_turn in matches:
            window = slice(first, last + 1)
            optical_window = slice((first + lag) * 4, (last + lag + 1) * 4)
            if optical_window.start < 0 or optical_window.stop > len(markers["LASI"]):
                raise ValueError("Clock match outside source")
            side = facing(cam[window], cfg.rules)
            refs = {
                k: optical_labels(a[optical_window], b[optical_window], cfg.rules)
                for k, (a, b, _) in signals.items()
            }
            preds = {
                f"{w}x{h}": camera_checks(
                    cam[window], person, first, turn, side, (w, h), cfg
                )
                for w, h in DIMS
            }
            other = {"left_side": "right_side", "right_side": "left_side"}.get(side)
            opposite = (
                camera_checks(cam[window], person, first, turn, other, sizes[0], cfg)
                if other and sizes
                else None
            )
            agreed = {}
            for c in CHECKS:
                votes = {preds[dim][c]["verdict"] for dim in possible}
                agreed[c] = votes.pop() if len(votes) == 1 else "unknown"
            rows.append(
                {
                    "group": person,
                    "first": first,
                    "last": last,
                    "turn": turn,
                    "side": side,
                    "optical_frames": [optical_window.start, optical_window.stop - 1],
                    "optical_turn": int(opt_turn * 4),
                    "reference": refs,
                    "camera": preds,
                    "compatible_canvas_consensus": agreed,
                    "opposite_side_sensitivity": opposite,
                }
            )
    tables = {
        c: score(
            [r["reference"]["midpoint"][c] for r in rows],
            [r["camera"]["1080x1920"][c]["verdict"] for r in rows],
            ("pass", "fail"),
        )
        for c in CHECKS
    }
    consensus = {
        c: score(
            [r["reference"]["midpoint"][c] for r in rows],
            [r["compatible_canvas_consensus"][c] for r in rows],
            ("pass", "fail"),
        )
        for c in CHECKS
    }
    write_json(
        out,
        {
            "configuration": cfg.digest(),
            "people": probes,
            "repetitions": rows,
            "tables_1080x1920": tables,
            "compatible_canvases": consensus,
        },
    )
    print(len(rows), {c: v["confusion"] for c, v in consensus.items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    study(args.out, args.fetch)
