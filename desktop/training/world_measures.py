'''Do the world landmarks separate the view-dependent deviations better than the image does?

usage: python training/world_measures.py ROOT
ROOT holds Segmentation.csv and ex6/, ex1/ with their 2-D and 3-D landmark files (see the top of
this README). For every annotated repetition of the squat and of the arm abduction it computes a
few geometric measures from the world landmarks, in a frame of the body itself (so they do not
depend on where the camera stands), and prints for each annotated deviation how well one measure
alone tells deviating repetitions from correct ones: pooled over everyone, and against the
person's own earlier repetitions. The last column is the leave-one-person-out AUC of the model
fitted on the image measures alone.

On the recordings nothing here beat the image measures for the squat. For the raise only the
head's sideways offset did (AUC .86 against .77), which is why the head model now reads it
(training/raise-report.json: .95 with it); the other raise measures stayed below their image
models. The numbers are in docs/优化记录_V0.17.md.
'''
import csv
import sys
from pathlib import Path

import numpy as np


def unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-9)


def body_frame(w):
    """Lateral (left hip to right hip), up and forward axes of the body per frame."""
    mid_hip = (w[:, 23] + w[:, 24]) / 2
    mid_shoulder = (w[:, 11] + w[:, 12]) / 2
    lateral = unit(w[:, 24] - w[:, 23])
    trunk = mid_shoulder - mid_hip
    up = unit(trunk - lateral * np.sum(trunk * lateral, axis=1, keepdims=True))
    return lateral, up, np.cross(up, lateral), mid_hip, mid_shoulder


def dot(a, b):
    return np.sum(a * b, axis=-1)


def squat_measures(w):
    """What the bottom of a squat shows: shins, knees against the toes, knees inward, heels, trunk."""
    lateral, up, forward, mid_hip, mid_shoulder = body_frame(w)
    out, shins, toes, valgus, heels = {}, [], [], [], []
    for hip, knee, ankle, toe, heel, sign in ((23, 25, 27, 31, 29, 1), (24, 26, 28, 32, 30, -1)):
        shank = w[:, knee] - w[:, ankle]
        length = np.linalg.norm(shank, axis=1)
        shins.append(np.where(length > .05, dot(shank, forward) / np.maximum(length, 1e-6), np.nan))
        foot = np.linalg.norm(w[:, toe] - w[:, heel], axis=1)
        toes.append(np.where(foot > .02, dot(w[:, knee] - w[:, toe], forward) / np.maximum(foot, 1e-6), np.nan))
        leg = w[:, ankle] - w[:, hip]
        span = np.sum(leg * leg, axis=1)
        share = np.where(span > 1e-6, np.sum((w[:, knee] - w[:, hip]) * leg, axis=1) / np.maximum(span, 1e-6), np.nan)
        off = (w[:, knee] - w[:, hip]) - share[:, None] * leg
        # How far the knee stands inside the line from its hip to its ankle, as a share of the leg.
        valgus.append(sign * dot(off, lateral) / np.maximum(np.sqrt(span), 1e-6))
        heels.append((w[:, toe, 1] - w[:, heel, 1]) / np.maximum(foot, 1e-6))
    with np.errstate(invalid="ignore"):
        out["shinForward"] = np.nanmean(shins, axis=0)
        out["kneePastToe"] = np.nanmean(toes, axis=0)
        out["kneeInward"] = np.nansum(valgus, axis=0)
        out["kneeInwardMax"] = np.nanmax(valgus, axis=0)
        out["heelUp"] = np.nanmax(heels, axis=0)
    trunk = mid_shoulder - mid_hip
    out["trunkToSide"] = dot(trunk, lateral) / np.maximum(np.linalg.norm(trunk, axis=1), 1e-6)
    for name, a, b in (("shoulderTilt", 12, 11), ("hipsTilt", 24, 23)):
        line = w[:, a] - w[:, b]
        out[name] = dot(line, up) / np.maximum(np.linalg.norm(line, axis=1), 1e-6)
    return out


def raise_measures(w):
    """What the top of a raise shows: where the arm points, the elbow, the head against the shoulders."""
    lateral, up, forward, mid_hip, mid_shoulder = body_frame(w)
    out = {}
    arm = w[:, 16] - w[:, 12]
    length = np.maximum(np.linalg.norm(arm, axis=1), 1e-6)
    out["armForward"] = dot(arm, forward) / length
    out["armSideways"] = np.abs(dot(arm, lateral)) / length
    out["armUp"] = -dot(arm, up) / length
    upper, fore = w[:, 14] - w[:, 12], w[:, 16] - w[:, 14]
    cosine = np.sum(upper * fore, axis=1) / np.maximum(np.linalg.norm(upper, axis=1) * np.linalg.norm(fore, axis=1), 1e-9)
    out["elbowAngle"] = np.degrees(np.arccos(np.clip(cosine, -1, 1)))
    torso = np.maximum(np.linalg.norm(mid_shoulder - mid_hip, axis=1), 1e-6)
    out["earShoulder"] = np.linalg.norm(w[:, 8] - w[:, 12], axis=1) / torso
    shoulders = w[:, 12] - w[:, 11]
    width = np.maximum(np.linalg.norm(shoulders, axis=1), 1e-6)
    # The raising arm is the right one in these recordings: positive is towards it.
    out["headToSide"] = dot((w[:, 7] + w[:, 8]) / 2 - mid_shoulder, lateral) / width
    out["noseToSide"] = dot(w[:, 0] - mid_shoulder, lateral) / width
    out["shoulderRaised"] = -dot(shoulders, up) / width
    return out


def auc(score, positive):
    """Mann-Whitney AUC with the direction chosen by the data; scores that are NaN are left out."""
    ok = np.isfinite(score)
    score, positive = score[ok], positive[ok]
    pos, neg = score[positive], score[~positive]
    if not len(pos) or not len(neg):
        return np.nan
    ranks = np.argsort(np.argsort(np.concatenate([pos, neg]))) + 1
    higher = (ranks[:len(pos)].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg))
    return max(higher, 1 - higher)


def relative(values, i):
    """z-score of repetition i against the person's earlier repetitions (at least eight; else everyone's)."""
    known = values[np.isfinite(values)]
    fallback = np.median(known) if len(known) else 0
    earlier = values[np.isfinite(values) & (np.arange(len(values)) < i)]
    if len(earlier) >= 8:
        centre = np.median(earlier)
        spread = max(1.4826 * np.median(np.abs(earlier - centre)), .05 * abs(centre), 1e-3)
    else:
        centre, spread = fallback, max(1.4826 * np.median(np.abs(known - fallback)), .05 * abs(fallback), 1e-3)
    return (values[i] - centre) / spread if np.isfinite(values[i]) else np.nan


def table(rows, title, shipped):
    print("\n%s  (repetitions %d)" % (title, len(rows)))
    print("  %-22s %5s %-28s %-28s %s" % ("deviation", "n", "absolute measure (best)", "relative to the person", "image measures alone"))
    for error, reference in shipped.items():
        positive = np.array([r["positive"] == error for r in rows])
        line = "  %-22s %5d" % (error, sum(positive))
        for mode in ("absolute", "relative"):
            best = max(((auc(np.array([r[mode][key] for r in rows]), positive), key) for key in rows[0][mode]), key=lambda item: np.nan_to_num(item[0]))
            line += "  %-13s %.3f" % (best[1], best[0])
        print(line + "   AUC %.3f" % reference)


def main():
    root = Path(sys.argv[1])
    with (root / "Segmentation.csv").open(encoding="utf-8-sig") as handle:
        segments = list(csv.DictReader(handle, delimiter=";"))
    plans = (("6", squat_measures, "bottom", {"ERR_KNEES_INSIDE": .920, "ERR_TORSO_TO_SIDE": .846, "ERR_KNEES_FORWARD": .855, "ERR_LIFTED_HEELS": .982, "ERR_SHALLOW_SQUAT": .981},
              "squat, world landmarks at the bottom"),
             ("1", raise_measures, "top", {"ERR_ARM_FORWARD": .707, "ERR_HEAD_TO_SIDE": .769, "ERR_ELEVATED_SHOULDER": .877, "ERR_BENT_ARM": .897, "ERR_LOW_ABDUCTION": .954},
              "arm abduction, world landmarks at the top"))
    for exercise, measures, phase, shipped, title in plans:
        rows = []
        folder = root / ("ex" + exercise)
        for source in sorted(folder.glob("ex%s_*_2d.npy" % exercise)):
            person = source.stem.split("_")[1]
            world_file = source.with_name(source.stem.replace("_2d", "_3d") + ".npy")
            if not world_file.exists():
                continue
            image, world = np.load(source, allow_pickle=False), np.load(world_file, allow_pickle=False)
            values = measures(world[:, :, :3])
            # The squat is followed by the hip's height, the raise by the wrist's height over the shoulder.
            if exercise == "6":
                height = (image[:, 27, 1] + image[:, 28, 1] - image[:, 23, 1] - image[:, 24, 1]) / 2
                signal = np.where((image[:, 27, 3] > 0) & (image[:, 28, 3] > 0), height, np.nan)
            else:
                torso = image[:, 23, 1] - image[:, 12, 1]
                signal = np.where((image[:, 16, 3] > .35) & (image[:, 23, 3] > 0), (image[:, 12, 1] - image[:, 16, 1]) / np.where(torso > .05, torso, 1), np.nan)
            for index, row in enumerate(r for r in segments if r["exercise_id"] == exercise and r["person"] == person):
                first, last = int(row["first_frame"]), int(row["last_frame"])
                inside = np.arange(first, last + 1)
                known = np.isfinite(signal[inside])
                if known.sum() < 5:
                    continue
                if phase == "bottom":
                    low = inside[known][np.argmin(signal[inside][known])]
                    chosen = np.arange(max(first, low - 2), min(last, low + 2) + 1)
                else:
                    chosen = inside[known][signal[inside][known] >= .9 * np.nanmax(signal[inside])]
                if len(chosen) < 3:
                    continue
                errors = [e for e in [row["error_description"]] + row["additional_errors"].split(",") if e]
                with np.errstate(invalid="ignore"):
                    rows.append({"person": person, "file": source.stem, "index": index, "errors": errors,
                                 "absolute": {k: float(np.nanmedian(v[chosen])) for k, v in values.items()}})
        names = sorted({e for r in rows for e in r["errors"]})
        for r in rows:
            # A repetition with several annotations counts for the first of them, as in form_evaluate.mjs.
            r["positive"] = next((e for e in names if e in r["errors"]), "correct")
        for r in rows:
            same = [x for x in rows if x["file"] == r["file"]]
            series = {k: np.full(max(x["index"] for x in same) + 1, np.nan) for k in r["absolute"]}
            for x in same:
                for k, v in x["absolute"].items():
                    series[k][x["index"]] = v
            r["relative"] = {k: relative(v, r["index"]) for k, v in series.items()}
        table(rows, title, shipped)


if __name__ == "__main__":
    main()
