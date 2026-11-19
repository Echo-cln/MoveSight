"""Replay visually screened external floor push-up controls through the frozen C rules."""
from argparse import ArgumentParser
import hashlib
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import quote
from urllib.request import urlopen

from study_c_side_pushups import (CHECKS, JOINTS, MODEL_SHA, ROOT, SetContext, decoded_frames,
                                  load_config, score_rep, sha256)

SCREEN = ROOT / "docs/C/evidence/external_pilot/pushup_screen.json"


def local_video(row, dataset, cache, fetch):
    path = cache / (row["clip"] + ".mp4")
    if not path.exists() and (cache / row["member"]).is_file():
        path = cache / row["member"]
    if not path.exists() and fetch:
        url = ("https://api.kaggle.com/v1/datasets/download/" + dataset["dataset"] + "/"
               + quote(row["member"], safe="") + "?datasetVersionNumber=" + str(dataset["version"]))
        with urlopen(url, timeout=30) as stream:
            data = stream.read(row["bytes"] + 1)
        if len(data) != row["bytes"] or hashlib.sha256(data).hexdigest() != row["sha256"]:
            raise ValueError("Unexpected video response: " + row["member"])
        cache.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=cache, delete=False) as partial:
            partial.write(data)
        Path(partial.name).replace(path)
    if sha256(path) != row["sha256"]:
        raise ValueError("Video checksum mismatch: " + row["member"])
    return path


def score(model_path, cache, fetch, fit_path=None):
    import mediapipe as mp
    import numpy as np

    if sha256(model_path) != MODEL_SHA:
        raise ValueError("Use the locked MediaPipe Pose Landmarker Lite model")
    cfg = load_config(ROOT / "configs/experimental_shoulder_travel.json")
    if fit_path is not None:
        from c_floor_group_features import features
        from replay_c_grouped_range import public_final
        from study_c_floor_supplement import supplement
        from study_c_grouped_floor import predict
        from study_c_side_pushups import rep_inputs
        fits = json.loads(fit_path.read_text(encoding="utf-8"))["full_models"]
        range_cfg = load_config(ROOT / "configs/experimental_grouped_floor_range.json")
    dataset = json.loads(SCREEN.read_text(encoding="utf8"))
    options = mp.tasks.vision.PoseLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=str(model_path)),
        running_mode=mp.tasks.vision.RunningMode.VIDEO, num_poses=1)
    rows = []
    for row in dataset["clips"]:
        if "reviewed_rep" not in row:
            continue
        ref = row["reviewed_rep"]
        frames = []
        path = local_video(row, dataset, cache, fetch)
        with mp.tasks.vision.PoseLandmarker.create_from_options(options) as detector:
            for i, pts, image in decoded_frames(path, 0, ref["last"] + 1):
                w, h = image.size
                if row["roi"] != [0, 0, w, h]:
                    raise ValueError("Expected a full-frame crop")
                rgb = np.ascontiguousarray(image.convert("RGB"))
                result = detector.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), pts)
                points = {}
                if result.pose_landmarks:
                    for j in JOINTS:
                        point = result.pose_landmarks[0][j]
                        points[j] = [round(x, 7) for x in (point.x, point.y, point.visibility, point.presence)]
                frames.append((i, pts, w, h, points))
        if len(frames) != ref["last"] + 2:
            raise ValueError("Missing closing frame: " + row["clip"])
        context = SetContext(row["clip"], "set", 1, "pushup", "manual", "pushup_side_v1",
                             CHECKS, cfg.digest(), "offline")
        result = score_rep(frames, row, ref["first"], ref["last"], context, cfg, 1)
        if fit_path is not None:
            from dataclasses import replace
            context = replace(context, config_hash=range_cfg.digest())
            _, pairs, close = rep_inputs(frames, row, ref["first"], ref["last"], context, range_cfg, 1)
            core = result["checks"]["pushup_trunk_control"]["verdict"]
            sample = {"features": features(pairs, cfg.rules), "baseline_trunk": core}
            label, prob = predict(sample, "trunk", fits["trunk"]["models"])
            result["grouped"] = {
                "range": public_final(context, pairs, close, range_cfg).verdict,
                "trunk": supplement(sample, "trunk", label if prob >= fits["trunk"]["threshold"] else "unknown"),
                "reference": {k: ref[k] for k in ("range", "trunk")},
                "range_config": range_cfg.digest(), "fit_sha256": sha256(fit_path),
            }
        rows.append(dict(clip=row["clip"], first=ref["first"], last=ref["last"], **result))
    return dict(config_sha256=cfg.digest(), model_sha256=MODEL_SHA, mediapipe=mp.__version__, controls=rows)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--videos", type=Path, default=ROOT / "data/public/c_external_pilot/pushup")
    parser.add_argument("--fetch", action="store_true", help="Fetch only reviewed controls missing from the cache")
    parser.add_argument("--fit", type=Path, help="Also evaluate the grouped floor supplement and public range profile")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    results = score(args.model, args.videos, args.fetch, args.fit)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf8") as out:
        json.dump(results, out, indent=2, allow_nan=False)
        out.write("\n")
