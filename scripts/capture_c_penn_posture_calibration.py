"""Recover sparse Penn side-view frames and pair released human joints with fixed Lite observations."""

import argparse
import gzip
import json
from pathlib import Path

import numpy as np
from fetch_c_penn_floor import acquire, pushup
from study_c_external_floor_panels import EVIDENCE, floor
from study_c_penn_floor import PENN, ROSTER

PLAN = floor.ROOT / "configs/c_penn_posture_calibration.json"
EPISODE_PLAN = floor.ROOT / "configs/c_penn_calibration_episode_review.json"
IDS = (11, 12, 23, 24, 27, 28)


def selection(roster):
    keys = [
        k
        for k, r in sorted(roster["index"].items())
        if k not in roster["selected"]
        and pushup(r)
        and r["train"] == -1
        and r["view"] in ("left", "right")
    ]
    return {
        k: np.rint(
            np.linspace(
                1, roster["index"][k]["nframes"], min(16, roster["index"][k]["nframes"])
            )
        )
        .astype(int)
        .tolist()
        for k in keys
    }


def relative_name(key, i):
    return f"frames/{key}/{i:06}.jpg"


def fetch(cache, out, *, episodes=False):
    roster = floor.read(ROSTER)
    samples = selection(roster)
    plan = EPISODE_PLAN if episodes else PLAN
    limit = 9_500_000 if episodes else floor.read(plan)["additional_limit"]
    previous = set()
    if episodes:
        original = floor.read(EVIDENCE / "penn_calibration_sources.json")
        for k, member in original["members"].items():
            for f in member["frames"]:
                path = cache / relative_name(k, f["frame"])
                if floor.sha256(path) != f["sha256"]:
                    raise ValueError(
                        "Previously acquired spatial calibration frame changed"
                    )
                previous.add(path)
        samples = {
            k: list(range(1, roster["index"][k]["nframes"] + 1)) for k in samples
        }
    names = [
        relative_name(k, indices[j])
        for j in range(max(map(len, samples.values())))
        for k, indices in samples.items()
        if j < len(indices)
    ]
    targets = {cache / n for n in names} - previous
    baseline = sum(
        f.stat().st_size
        for pat in ("labels/*.mat", "frames/*/*.jpg")
        for f in cache.glob(pat)
        if f not in targets
    )
    cap = baseline + limit
    pending = list(names)
    unavailable = {}
    while pending:
        try:
            acquire(cache, pending, 192000, cap)
            break
        except OSError as exc:
            # The mirror can omit a JPEG listed by the original annotation.
            # Continue in the registered order and keep each permanent miss.
            message = str(exc)
            missing = [n for n in pending if message.startswith(f"Cannot read {n}:")]
            if len(missing) != 1 or "404" not in message:
                raise
            name = missing[0]
            unavailable[name] = message
            pending.remove(name)
    rows = {}
    for k, selected in samples.items():
        mat = cache / "labels" / (k + ".mat")
        if floor.sha256(mat) != roster["index"][k]["sha256"]:
            raise ValueError("Original Penn annotation changed")
        frames = []
        for i in selected:
            path = cache / relative_name(k, i)
            if path.exists():
                frames.append(
                    {
                        "frame": i,
                        "sha256": floor.sha256(path),
                        "bytes": path.stat().st_size,
                    }
                )
        rows[k] = {
            "selected": selected,
            "frames": frames,
            "label_sha256": floor.sha256(mat),
        }
    added = sum(
        f["bytes"]
        for k, r in rows.items()
        for f in r["frames"]
        if cache / relative_name(k, f["frame"]) not in previous
    )
    if added > limit:
        raise ValueError("Crossed the registered additional limit")
    floor.write_json(
        out,
        {
            "plan_sha256": floor.sha256(plan),
            "roster_sha256": floor.sha256(ROSTER),
            "members": rows,
            "unavailable": unavailable,
            "additional_unique_source_bytes": added,
        },
    )
    print(
        "clips, acquired, source bytes:",
        len(rows),
        sum(len(r["frames"]) for r in rows.values()),
        added,
    )


def crop(boxes, width, height):
    if (
        np.asarray(boxes).ndim != 2
        or boxes.shape[1] != 4
        or not np.isfinite(boxes).all()
    ):
        raise ValueError("Invalid native person rectangles")
    left, top = np.min(boxes[:, :2], axis=0) - 1
    right, bottom = np.max(boxes[:, 2:], axis=0)
    dx, dy = 0.15 * (right - left), 0.15 * (bottom - top)
    return (
        max(0, int(np.floor(left - dx))),
        max(0, int(np.floor(top - dy))),
        min(width, int(np.ceil(right + dx))),
        min(height, int(np.ceil(bottom + dy))),
    )


def capture(cache, source, model, out):
    import mediapipe as mp
    from PIL import Image
    from scipy.io import loadmat

    source_info = floor.read(source)
    if (
        source_info["plan_sha256"] != floor.sha256(PLAN)
        or floor.sha256(model) != floor.MODEL_SHA
    ):
        raise ValueError("Unregistered input or model")
    opt = mp.tasks.vision.PoseLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=str(model)),
        running_mode=mp.tasks.vision.RunningMode.IMAGE,
        num_poses=1,
    )
    with (
        floor.pose_output(out) as stream,
        mp.tasks.vision.PoseLandmarker.create_from_options(opt) as tracker,
    ):

        def emit(obj):
            stream.write(
                (
                    json.dumps(obj, separators=(",", ":"), allow_nan=False) + "\n"
                ).encode()
            )

        emit(
            {
                "source_sha256": floor.sha256(source),
                "plan_sha256": floor.sha256(PLAN),
                "model_sha256": floor.MODEL_SHA,
                "mediapipe": mp.__version__,
                "joints": IDS,
                "mode": "IMAGE",
                "clock": "one-based source image, spatial only",
            }
        )
        for key, member in source_info["members"].items():
            mat = cache / "labels" / (key + ".mat")
            if floor.sha256(mat) != member["label_sha256"]:
                raise ValueError("Original joint file changed")
            labels = loadmat(
                mat, variable_names=("x", "y", "visibility", "bbox"), squeeze_me=True
            )
            for f in member["frames"]:
                i = f["frame"]
                path = cache / relative_name(key, i)
                if floor.sha256(path) != f["sha256"]:
                    raise ValueError("Native JPEG changed")
                with Image.open(path) as img:
                    w, h = img.size
                    roi = crop(labels["bbox"], w, h)
                    image = np.ascontiguousarray(img.crop(roi).convert("RGB"))
                result = tracker.detect(
                    mp.Image(image_format=mp.ImageFormat.SRGB, data=image)
                )
                detected, marked = [], []
                x0, y0, x1, y1 = roi
                for j in IDS:
                    col = PENN[j]
                    x, y = map(
                        float,
                        (labels["x"][i - 1, col] - 1, labels["y"][i - 1, col] - 1),
                    )
                    marked.append(
                        [x, y]
                        if labels["visibility"][i - 1, col]
                        and 0 <= x < w
                        and 0 <= y < h
                        else None
                    )
                    if result.pose_landmarks:
                        p = result.pose_landmarks[0][j]
                        detected.append(
                            [
                                round(x0 + (x1 - x0) * p.x, 5),
                                round(y0 + (y1 - y0) * p.y, 5),
                                round((x1 - x0) * p.z, 5),
                                round(p.visibility, 7),
                                round(p.presence, 7),
                            ]
                        )
                emit([key, i, w, h, roi, detected, marked])


def load_capture(path, source):
    with gzip.open(path, "rt", encoding="utf8") as stream:
        header = json.loads(next(stream))
        if (
            header["plan_sha256"] != floor.sha256(PLAN)
            or header["source_sha256"] != floor.sha256(source)
            or header["model_sha256"] != floor.MODEL_SHA
            or header["joints"] != list(IDS)
        ):
            raise ValueError("Human calibration header differs")
        expected = {
            (key, r["frame"])
            for key, m in floor.read(source)["members"].items()
            for r in m["frames"]
        }
        for line in stream:
            row = json.loads(line)
            expected.remove((row[0], row[1]))
            yield row
        if expected:
            raise ValueError("Original calibrated frames missing")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("task", choices=("fetch", "fetch-episodes", "capture"))
    for name in ("cache", "out", "source", "model"):
        p.add_argument("--" + name, type=Path, required=name in ("cache", "out"))
    a = p.parse_args()
    if a.out.exists():
        raise FileExistsError(a.out)
    if a.task in ("fetch", "fetch-episodes"):
        fetch(a.cache, a.out, episodes=a.task == "fetch-episodes")
    else:
        if not a.source or not a.model:
            p.error("capture requires --model and --source")
        capture(a.cache, a.source, a.model, a.out)
