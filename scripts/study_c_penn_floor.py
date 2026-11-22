"""Check floor posture and landmark localization against blind RGB and independent 2D joint marks."""

import argparse
from collections import Counter
import gzip
import json
from pathlib import Path

import numpy as np

from capture_c_floor_contours import all_segments
from capture_c_floor_relative_depth import load_depths
from fetch_c_penn_floor import PLAN
from study_c_external_floor_panels import EVIDENCE, LABEL, floor
from study_c_floor_causal_posture import FROZEN
from study_c_floor_relative_depth import aggregate, fit, geometry, predict, predictors
from study_c_upper_arm import CONFIG

# MATLAB columns below are zero-based. Source images use MATLAB's one-based pixel centers.
PENN = dict(zip(floor.JOINTS, (1, 2, 3, 4, 5, 6, 7, 8, 11, 12), strict=True))
REVIEW = EVIDENCE / "penn_blind_review.json"
SOURCES = EVIDENCE / "penn_frame_sources.json"
ROSTER = EVIDENCE / "penn_roster.json"


def identity(review=REVIEW, sources=SOURCES, plan=PLAN):
    return dict(
        plan_sha256=floor.sha256(plan),
        review_sha256=floor.sha256(review),
        source_sha256=floor.sha256(sources),
        roster_sha256=floor.sha256(ROSTER),
    )


def capture(cache, model, out, *, review=REVIEW, sources_path=SOURCES, plan=PLAN):
    import mediapipe as mp
    from PIL import Image
    from scipy.io import loadmat

    if floor.sha256(model) != floor.MODEL_SHA:
        raise ValueError("Unexpected pose model")
    refs, sources, roster = (floor.read(f) for f in (review, sources_path, ROSTER))
    if refs["source_sha256"] != floor.sha256(sources_path) or sources[
        "roster_sha256"
    ] != floor.sha256(ROSTER):
        raise ValueError("External review and source roster differ")
    if sources["plan_sha256"] != floor.sha256(plan):
        raise ValueError("Unexpected Penn selection protocol")
    frames = sources.get("frames")
    if frames is None:
        frames = {k: r["frames"] for k, r in sources["members"].items()}
    options = mp.tasks.vision.PoseLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=str(model)),
        running_mode=mp.tasks.vision.RunningMode.IMAGE,
        num_poses=1,
    )
    with (
        floor.pose_output(out) as stream,
        mp.tasks.vision.PoseLandmarker.create_from_options(options) as tracker,
    ):

        def emit(value):
            stream.write(
                (
                    json.dumps(value, separators=(",", ":"), allow_nan=False) + "\n"
                ).encode()
            )

        emit(
            {
                **identity(review, sources_path, plan),
                "model_sha256": floor.MODEL_SHA,
                "mediapipe": mp.__version__,
                "clock": "native one-based image number, no acquisition FPS asserted",
                "mode": "IMAGE",
            }
        )
        for key, info in refs["clips"].items():
            episodes = info["reps"]
            if not episodes:
                continue
            mat = cache / "labels" / (key + ".mat")
            if floor.sha256(mat) != roster["index"][key]["sha256"]:
                raise ValueError("Independent annotation file changed")
            joints = loadmat(
                mat, variable_names=("x", "y", "visibility"), squeeze_me=True
            )
            selected = {i for r in episodes for i in range(r["first"], r["last"] + 1)}
            x0, y0, x1, y1 = info["roi"]
            emitted = set()
            for entry in frames[key]:
                i = entry["frame"]
                if i not in selected:
                    continue
                file = cache / "frames" / key / f"{i:06}.jpg"
                if floor.sha256(file) != entry["sha256"]:
                    raise ValueError("Reviewed JPEG changed")
                with Image.open(file) as image:
                    w, h = image.size
                    if not (0 <= x0 < x1 <= w and 0 <= y0 < y1 <= h):
                        raise ValueError("Crop outside source image")
                    data = np.ascontiguousarray(image.crop(info["roi"]).convert("RGB"))
                result = tracker.detect(
                    mp.Image(image_format=mp.ImageFormat.SRGB, data=data)
                )
                measured, human = [], []
                for j, col in PENN.items():
                    if result.pose_landmarks:
                        point = result.pose_landmarks[0][j]
                        measured.append(
                            [
                                round((x0 + point.x * (x1 - x0)) / w, 7),
                                round((y0 + point.y * (y1 - y0)) / h, 7),
                                round(point.visibility, 7),
                                round(point.presence, 7),
                                round(point.z * (x1 - x0), 5),
                            ]
                        )
                    visible = bool(joints["visibility"][i - 1, col])
                    x = float(joints["x"][i - 1, col]) - 1
                    y = float(joints["y"][i - 1, col]) - 1
                    human.append(
                        [x, y] if visible and 0 <= x < w and 0 <= y < h else None
                    )
                emit([key, i, w, h, measured, human])
                emitted.add(i)
            if emitted != selected:
                raise ValueError("A reviewed frame was not acquired")


def confusion(rows, name):
    counts = {
        c: dict(Counter(r[name]["decision"] for r in rows if LABEL[r["label"]] == c))
        for c in ("pass", "fail", "unknown")
    }
    known = sum(sum(counts[c].values()) for c in ("pass", "fail"))
    return dict(
        confusion=counts,
        known_reference=known,
        false_positive=counts["pass"].get("fail", 0),
        wrong_pass=counts["fail"].get("pass", 0),
        rejected_known=sum(counts[c].get("unknown", 0) for c in ("pass", "fail")),
    )


def marked_side_comparison(key, frames, observed, human, models):
    """Keep the source-visible limb fixed when comparing both detector side assignments."""
    sides = []
    for side in (0, 1):
        ids = [j + side for j in (11, 23, 27)]
        sides.append(
            sum(all(human[key, f[0]][j] is not None for j in ids) for f in frames)
        )
    side = int(sides[1] > sides[0])
    result = {"marked_side": ("left", "right")[side], "visible_triples_by_side": sides}
    reference = []
    for f in frames:
        values = [human[key, f[0]][j + side] for j in (11, 23, 27)]
        reference.append(
            geometry(np.array(values)) if all(v is not None for v in values) else None
        )
    vector = aggregate(reference, np.array([f[0] for f in frames]))
    pred = predict({"xy": vector, "held_18": "unknown"}, "xy", models["xy"])
    result["marked_xy"] = dict(
        decision=pred["decisions"]["standalone"], probabilities=pred["probabilities"]
    )
    shared = [[], []]
    for f, pts in zip(frames, observed, strict=True):
        for j in (11, 13, 15, 23, 27):
            annotated = human[key, f[0]][j + side]
            pair = [pts.get(j + s) for s in (side, 1 - side)]
            if annotated is not None and all(
                p is not None and p[2] >= 0.6 and p[3] >= 0.5 for p in pair
            ):
                for v, p in zip(shared, pair, strict=True):
                    v.append(
                        float(np.linalg.norm(np.array(p[:2]) * f[2:4] - annotated))
                    )
    result["same_observed_joint_and_frame"] = dict(
        pairs=len(shared[0]),
        median_distance_px={
            name: float(np.median(v)) if v else None
            for name, v in zip(("same_named", "opposite_named"), shared, strict=True)
        },
    )
    for label, det_side in (("same_named", side), ("opposite_named", 1 - side)):
        distances, offsets, elbows = [], [], []
        for f, pts, ref in zip(frames, observed, reference, strict=True):
            i, _, w, h, _ = f
            src = human[key, i]
            for j in (11, 13, 15, 23, 27):
                p = pts.get(j + det_side)
                if (
                    src[j + side] is not None
                    and p is not None
                    and p[2] >= 0.6
                    and p[3] >= 0.5
                ):
                    distances.append(
                        float(np.linalg.norm(np.array(p[:2]) * [w, h] - src[j + side]))
                    )

            def matched(ids):
                vp = [pts.get(j + det_side) for j in ids]
                return (
                    np.array(vp)[:, :2] * [w, h]
                    if all(q is not None and q[2] >= 0.6 and q[3] >= 0.5 for q in vp)
                    else None
                )

            body = matched((11, 23, 27))
            if ref is not None and body is not None:
                obs = geometry(body)
                if obs is not None:
                    offsets.append(abs(ref[0] - obs[0]))
            arm = matched((11, 13, 15))
            src_arm = [src[j + side] for j in (11, 13, 15)]
            if arm is not None and all(v is not None for v in src_arm):
                x, y = floor.angle_degrees(*arm), floor.angle_degrees(*src_arm)
                if x is not None and y is not None:
                    elbows.append(abs(x - y))
        result[label] = {
            k: {"n": len(v), "median": float(np.median(v)) if v else None}
            for k, v in (
                ("joint_distance_px", distances),
                ("hip_offset_error_fraction", offsets),
                ("elbow_error_deg", elbows),
            )
        }
    return result


def evaluate(poses, out):
    manual = floor.read(REVIEW)["clips"]
    tracks, depths, human = {}, {}, {}
    with gzip.open(poses, "rt", encoding="utf8") as f:
        header = json.loads(next(f))
        if (
            any(header.get(k) != v for k, v in identity().items())
            or header["model_sha256"] != floor.MODEL_SHA
        ):
            raise ValueError("Penn capture identity changed")
        for line in f:
            k, i, w, h, points, ann = json.loads(line)
            if (
                (k, i) in human
                or len(points) not in (0, len(PENN))
                or len(ann) != len(PENN)
            ):
                raise ValueError("Repeated or incomplete Penn joint row")
            tracks[k, i] = (i, i, w, h, dict(zip(PENN, [p[:4] for p in points])))
            depths[k, i] = i, dict(zip(PENN, [p[4] for p in points]))
            human[k, i] = dict(zip(PENN, ann, strict=True))
    fields = ("person", "label", "held_18", "duration_seconds")
    refs = {
        (r["clip"], *r["frames"]): {k: r[k] for k in fields}
        for r in floor.read(FROZEN)["floor"]["rows"]
    }
    training = predictors(
        all_segments(), load_depths(EVIDENCE / "floor_relative_depths.jsonl.gz"), refs
    )
    fitted = {f: fit(training, f) for f in ("xy", "xyz")}
    rules = floor.load_config(CONFIG).rules
    output = []
    for key, info in manual.items():
        for rep in info["reps"]:
            a, b = rep["first"], rep["last"]
            frames = [tracks[key, i] for i in range(a, b + 1)]
            tag = (key, a, b)
            target = {tag: dict(person=key, label=rep["trunk"], held_18="unknown")}
            feature = predictors([("penn", key, info, frames, key)], depths, target)[0]
            side, turn, observed = floor.side_and_turn(frames, info, rules)
            row = dict(
                clip=key,
                frames=[a, b],
                bottom=rep["bottom"],
                label=rep["trunk"],
                range_label=rep["range"],
                measured_turn=turn,
                tracked_side=("left", "right")[side],
            )
            row["visible_side_comparison"] = marked_side_comparison(
                key, frames, observed, human, fitted
            )
            errors = {j: [] for j in (11, 13, 15, 23, 27)}
            shape = []
            residual_error = []
            elbow_error = []
            for f, points in zip(frames, observed, strict=True):
                i, _, w, h, _ = f
                src = human[key, i]
                body = [src[j + side] for j in (11, 23, 27)]
                body_ok = all(v is not None for v in body)
                independent = geometry(np.array(body)) if body_ok else None
                shape.append(independent)
                for j, values in errors.items():
                    point = points.get(j + side)
                    if (
                        point is not None
                        and point[2] >= 0.6
                        and point[3] >= 0.5
                        and src[j + side] is not None
                    ):
                        values.append(
                            float(
                                np.linalg.norm(
                                    np.array(point[:2]) * [w, h] - src[j + side]
                                )
                            )
                        )

                def both(ids):
                    ref = [src[j + side] for j in ids]
                    obs = [points.get(j + side) for j in ids]
                    if all(v is not None for v in ref) and all(
                        v is not None and v[2] >= 0.6 and v[3] >= 0.5 for v in obs
                    ):
                        return np.array(ref), np.array(obs)[:, :2] * [w, h]
                    return None

                pair = both((11, 23, 27))
                if pair is not None:
                    u, v = map(geometry, pair)
                    if u is not None and v is not None:
                        residual_error.append(v[0] - u[0])
                arm = both((11, 13, 15))
                if arm is not None:
                    u, v = (floor.angle_degrees(*p) for p in arm)
                    if u is not None and v is not None:
                        elbow_error.append(abs(u - v))
            row["median_joint_errors_px"] = {
                str(j + side): dict(n=len(v), median=float(np.median(v)) if v else None)
                for j, v in errors.items()
            }
            row["hip_offset_error_fraction"] = dict(
                n=len(residual_error),
                median_absolute=float(np.median(np.abs(residual_error)))
                if residual_error
                else None,
            )
            row["elbow_angle_error_deg"] = dict(
                n=len(elbow_error),
                median_absolute=float(np.median(elbow_error)) if elbow_error else None,
            )
            human_xy = aggregate(shape, np.arange(a, b + 1))
            for name, field, inputs in (
                ("xy", "xy", feature),
                ("xyz", "xyz", feature),
                ("marked_xy", "xy", {"xy": human_xy, "held_18": "unknown"}),
            ):
                d = predict(inputs, field, fitted[field])
                row[name] = dict(
                    decision=d["decisions"]["standalone"],
                    probabilities=d["probabilities"],
                )
            output.append(row)
    tables = {k: confusion(output, k) for k in ("xy", "xyz", "marked_xy")}
    tables["visible_marked_xy"] = confusion(
        [
            {**r, "visible_marked_xy": r["visible_side_comparison"]["marked_xy"]}
            for r in output
        ],
        "visible_marked_xy",
    )
    floor.write_json(
        out,
        dict(
            **identity(), poses_sha256=floor.sha256(poses), rows=output, tables=tables
        ),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("task", choices=("capture", "evaluate"))
    for k in ("cache", "model", "poses"):
        p.add_argument("--" + k, type=Path)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    if args.out.exists():
        raise FileExistsError(args.out)
    if args.task == "capture":
        capture(args.cache, args.model, args.out)
    else:
        evaluate(args.poses, args.out)
