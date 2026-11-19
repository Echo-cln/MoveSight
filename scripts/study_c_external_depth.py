"""Calibrate on REHAB26 or an exposed external pilot, and score locked Jiangxi squat identities."""

import argparse
from pathlib import Path

import numpy as np
from fetch_c_yao_depth import CACHE, EVIDENCE, acquire, load_clip
from run_c_candidate_study import PEOPLE
from study_c_grouped_floor import score
from study_c_side_camera_squat import COCO_TO_MP, camera_checks
from study_c_side_pushups import ROOT, load_config, read, sha256, write_json

from movesight.coaching.research import _prepare
from movesight.coaching.vertical_depth import classify_depth, vertical_depth

LABELS = ("pass", "fail")
ASPECTS = ((900, 1600), (1080, 1080), (1920, 1080))
RATES = (24, 30, 60)


def sensor(rows, side):
    xyv = rows[:, [23 + side, 25 + side, 27 + side]][:, :, [0, 1, 3]]
    return xyv.tolist()


def train_rows():
    items, _ = _prepare(ROOT / "data/public/rehab26", list(PEOPLE), "exposed")
    out = []
    for rep in items:
        if rep.check != "squat_depth":
            continue
        side = int(rep.view == "right_side")
        data = []
        ids = []
        for pose, _ in rep.samples:
            pts = [pose.landmarks[j + side] for j in (23, 25, 27)]
            data.append([None if p is None else (p.x, p.y, p.visibility) for p in pts])
            ids.append(pose.meta.frame_id)
        out.append(
            {
                "clip": rep.identity,
                "group": rep.person,
                "truth": rep.truth,
                "feature": vertical_depth(ids, data),
            }
        )
    return out


def calibrate(data):
    limits = np.round(np.arange(-0.15, 0.901, 0.025), 4)
    truth = [r["truth"] for r in data]
    trials = []
    for i, low in enumerate(limits):
        for high in limits[i + 1 :]:
            pred = [classify_depth(r["feature"], low, high) for r in data]
            stats = score(truth, pred, LABELS)
            rank = (
                stats["macro_f1"],
                -stats["classes"]["fail"]["fp"],
                stats["coverage"],
                high - low,
                -low,
            )
            trials.append((rank, float(low), float(high)))
    _, low, high = max(trials)
    return {"low": low, "high": high, "grid_points": len(trials)}


def external_baseline(ids, pose, side, cfg):
    if np.any(np.diff(ids) != 1):
        return {"consensus": "unknown", "reason": "missing_source_frames"}
    raw = np.zeros((len(ids), 17, 3))
    for coco, mp in COCO_TO_MP.items():
        raw[:, coco] = pose[:, mp][:, [0, 1, 3]]
    all_predictions = {}
    for w, h in ASPECTS:
        points = raw.copy()
        points[:, :, :2] *= [w, h]
        leg = points[:, [11 + side, 13 + side, 15 + side]]
        u, v = leg[:, 0, :2] - leg[:, 1, :2], leg[:, 2, :2] - leg[:, 1, :2]
        denom = np.linalg.norm(u, axis=1) * np.linalg.norm(v, axis=1)
        good = (leg[:, :, 2] >= cfg.rules.min_visibility).all(axis=1) & (denom > 0)
        good &= (raw[:, [11 + side, 13 + side, 15 + side], :2] >= 0).all(axis=(1, 2))
        good &= (raw[:, [11 + side, 13 + side, 15 + side], :2] <= 1).all(axis=(1, 2))
        angle = np.arccos(
            np.clip(
                np.divide(
                    np.sum(u * v, axis=1), denom, out=np.zeros_like(denom), where=good
                ),
                -1.0,
                1.0,
            )
        )
        angle[~good] = np.nan
        candidates = []
        for n in range(len(ids)):
            win = angle[max(0, n - 3) : n + 4]
            if good[n] and np.isfinite(win).sum() >= 3:
                candidates.append((float(np.nanmedian(win)), int(ids[n])))
        if candidates:
            _, turn = min(candidates)
            for hz in RATES:
                chk = camera_checks(
                    points,
                    "source",
                    int(ids[0]),
                    turn,
                    ("left_side", "right_side")[side],
                    (w, h),
                    cfg,
                    hz=hz,
                )
                all_predictions[f"{w}x{h}@{hz}"] = chk["squat_depth"]["verdict"]
        else:
            for hz in RATES:
                all_predictions[f"{w}x{h}@{hz}"] = "unknown"
    seen = set(all_predictions.values())
    return {
        "consensus": next(iter(seen)) if len(seen) == 1 else "unknown",
        "conditions": all_predictions,
    }


def labels_report(rows, field):
    return score([r["truth"] for r in rows], [r[field] for r in rows], LABELS)


def external(partition, thresholds, fetch=False):
    if fetch:
        acquire(partition)
    cfg = load_config(ROOT / "configs/experimental_shoulder_travel.json")
    rows = []
    for name, meta in read(EVIDENCE / "yao_members.json")[partition].items():
        path = CACHE / name
        # CRC of the registered ZIP member is checked on reads, including local cache replays.
        import zlib

        data = path.read_bytes()
        if len(data) != meta["bytes"] or f"{zlib.crc32(data):08x}" != meta["crc32"]:
            raise ValueError("Changed external source")
        ids, pose, person, truth = load_clip(name)
        visibility = [
            np.median(np.min(pose[:, [23 + s, 25 + s, 27 + s], 3], axis=1))
            for s in (0, 1)
        ]
        side = int(visibility[1] > visibility[0])
        f = [vertical_depth(ids.tolist(), sensor(pose, s)) for s in (0, 1)]
        baseline = external_baseline(ids, pose, side, cfg)
        rating = [classify_depth(x, thresholds["low"], thresholds["high"]) for x in f]
        rows.append(
            {
                "clip": name,
                "group_code": person,
                "sha256": sha256(path),
                "frames": len(ids),
                "bounds": [int(ids[0]), int(ids[-1])],
                "truth": truth,
                "side": ("left", "right")[side],
                "feature": f[side],
                "candidate": rating[side],
                "opposite_side": rating[1 - side],
                "baseline": baseline["consensus"],
                "baseline_conditions": baseline,
            }
        )
    return {
        "thresholds": thresholds,
        "rows": rows,
        "candidate": labels_report(rows, "candidate"),
        "baseline_sensitivity_consensus": labels_report(rows, "baseline"),
        "by_code": {
            p: labels_report([r for r in rows if r["group_code"] == p], "candidate")
            for p in sorted({r["group_code"] for r in rows})
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("calibrate", "development", "confirmation"))
    parser.add_argument("--limits", type=Path)
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        parser.error("Use a new output filename")
    if args.mode == "calibrate":
        train = train_rows()
        limits = calibrate(train)
        for r in train:
            r["candidate"] = classify_depth(r["feature"], limits["low"], limits["high"])
        result = {
            "limits": limits,
            "calibration": labels_report(train, "candidate"),
            "rows": train,
        }
    else:
        if args.limits is None:
            parser.error("--limits must identify a frozen calibration")
        result = external(args.mode, read(args.limits)["limits"], args.fetch)
    write_json(args.out, result)
    print(
        result.get("limits", result.get("thresholds")),
        result.get("calibration", result.get("candidate")),
    )
