"""Evaluate the published PosePro hip model on C's fixed side-floor repetitions."""

import argparse
import base64
import importlib
import json
import pickle
import sys
import types
from collections import Counter
from hashlib import sha256
from itertools import pairwise
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen

import numpy as np
import pandas as pd
import sklearn
from joblib.numpy_pickle import NumpyArrayWrapper, NumpyUnpickler
from report_c_effectiveness import summarize
from study_c_floor_knee_axis import EVIDENCE, panels
from study_c_upper_arm import CONFIG, floor, landmarks_valid

PLAN = floor.ROOT / "configs/c_floor_external_hips.json"
WEIGHT = "fitness_app/core/models/best_model_hips.pkl"
FILES = {
    "fitness_app/core/compute_signals.py": "bb3ae6f02234b16c7b575c26899ff5c5fc837ad9443dd06d4a0d5d41bed174fd",
    "fitness_app/metrics/report_repetition_tools_plank.py": "d97db27ed342f800d6d7656298afa4c26e2fbd5ac5e3cf56f8afcc4d23415b8c",
    "fitness_app/utils/interpolation.py": "5ce5a54f512080c544d62fe0ef627655873f6fb6c159df598588ef43874fd35e",
    "fitness_app/utils/visibility_utils.py": "82ca8def15fcc47f1daf1553ca8b8d6e1a42e767ddaf9c85865ef2a4be0bcf0b",
}

ARRAY_GLOBALS = {
    ("numpy", "ndarray"),
    ("numpy", "dtype"),
    ("numpy.core.multiarray", "_reconstruct"),
    ("numpy.core.multiarray", "scalar"),
}
MODEL_GLOBALS = {
    ("sklearn.pipeline", "Pipeline"),
    ("sklearn.compose._column_transformer", "ColumnTransformer"),
    ("sklearn.preprocessing._data", "QuantileTransformer"),
    ("sklearn.feature_selection._univariate_selection", "SelectKBest"),
    ("sklearn.feature_selection._mutual_info", "mutual_info_classif"),
    ("sklearn.linear_model._logistic", "LogisticRegression"),
    ("builtins", "slice"),
}


class FeatureNamesReader(pickle.Unpickler):
    def find_class(self, module, name):
        if (module, name) not in ARRAY_GLOBALS:
            raise ValueError(f"Unexpected feature-array class {module}.{name}")
        return super().find_class(module, name)


class FeatureArray(NumpyArrayWrapper):
    def read_array(self, unpickler, ensure_native_byte_order):
        if self.dtype.hasobject:
            return FeatureNamesReader(unpickler.file_handle).load()
        return super().read_array(unpickler, ensure_native_byte_order)


class HipModelReader(NumpyUnpickler):
    def find_class(self, module, name):
        if (module, name) == ("joblib.numpy_pickle", "NumpyArrayWrapper"):
            return FeatureArray
        if (module, name) not in ARRAY_GLOBALS | MODEL_GLOBALS:
            raise ValueError(f"Unexpected hip model class {module}.{name}")
        return super().find_class(module, name)


def fetch_release_file(name, revision, digest):
    project = "Michael-Pytel/PosePro"
    urls = (
        f"https://raw.githubusercontent.com/{project}/{revision}/{name}",
        f"https://api.github.com/repos/{project}/contents/{name}?ref={revision}",
        f"https://github.com/{project}/raw/{revision}/{name}",
    )
    last = None
    for url in urls:
        try:
            req = Request(url, headers={"User-Agent": "MoveSight-research"})
            with urlopen(req, timeout=20) as response:
                content = response.read(390000)
                if "application/json" in response.headers.get("Content-Type", ""):
                    entry = json.loads(content)
                    if entry["encoding"] != "base64":
                        raise ValueError("Unexpected GitHub contents encoding")
                    content = base64.b64decode(entry["content"])
        except (OSError, URLError) as exc:
            last = exc
            continue
        if sha256(content).hexdigest() != digest:
            raise ValueError(f"Download digest mismatch for {name}")
        return content
    raise OSError(f"Could not obtain the pinned PosePro file {name}") from last


def load_external(root, fetch, plan):
    root = root.resolve()
    for name, digest in {**FILES, WEIGHT: plan["weight_sha256"]}.items():
        path = root / name
        if not path.is_file() and fetch:
            content = fetch_release_file(name, plan["source_commit"], digest)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        if floor.sha256(path) != digest:
            raise ValueError(f"Unexpected PosePro release file {name}")
    # The published module uses the NumPy 1.x import location for nanstd.
    try:
        importlib.import_module("numpy.lib.nanfunctions")
    except ModuleNotFoundError:
        compat = types.ModuleType("numpy.lib.nanfunctions")
        compat.nanstd = np.nanstd
        sys.modules[compat.__name__] = compat
    sys.path.insert(0, str(root))
    from fitness_app.core.compute_signals import compute_pushup_signals
    from fitness_app.metrics.report_repetition_tools_plank import get_plank

    path = root / WEIGHT
    with path.open("rb") as handle:
        model = HipModelReader(str(path), handle, ensure_native_byte_order=True).load()
    if list(model.classes_) != [0, 1] or len(model.feature_names_in_) != 32:
        raise ValueError("Unexpected PosePro class order or feature schema")
    return compute_pushup_signals, get_plank, model


def compact_signals(frames):
    """Reconstruct the hip-model inputs from the six archived 2D joints."""
    from fitness_app.utils.interpolation import interpolate_nans

    signals, visibility = {}, {}
    for side, address in enumerate(("left", "right")):
        coords = []
        for j, name in zip((11, 23, 27), ("shoulder", "hip", "ankle"), strict=True):
            joint = j + side
            raw = [f[4].get(joint) for f in frames]
            scores = [p[2] for p in raw if p is not None]
            visibility[joint] = float(np.mean(scores)) if scores else 0.0
            xy = np.array([p[:2] if p is not None else [np.nan, np.nan] for p in raw])
            for axis, letter in enumerate("xy"):
                signals[f"{address}_{name}_{letter}"] = interpolate_nans(xy[:, axis])
            coords.append(xy)
        shoulder, hip, ankle = coords
        a, b = shoulder - hip, ankle - hip
        tilt = np.degrees(np.arctan2(abs(a[:, 1]), abs(a[:, 0])))
        denom = np.linalg.norm(a, axis=1) * np.linalg.norm(b, axis=1) + 1e-8
        bend = np.degrees(np.arccos(np.clip((a * b).sum(axis=1) / denom, -1, 1)))
        signals[f"torso_{address}_angle"] = interpolate_nans(tilt)
        signals[f"body_{address}_angle"] = interpolate_nans(bend)
    return signals, visibility


def predict(loaded, captured, observed, frames, side, turn, rules, flatten_z=False):
    compute, get_plank, model = loaded
    items, usable = [], []
    first = frames[0][0]
    for frame, points in zip(frames, observed, strict=True):
        idx, t, _, _, _ = frame
        if captured is None:
            if points:
                near = [
                    floor.Landmark(*points[j + side][:2], 0.0, *points[j + side][2:])
                    for j in (11, 23, 27)
                ]
                if landmarks_valid(near, rules):
                    usable.append((idx, t))
            continue
        row = captured[str(idx)]
        if row["t_ms"] != t:
            raise ValueError("Capture clock changed")
        pose = row["pose"]
        if len(pose) not in (0, 33):
            raise ValueError("Incomplete landmark array")
        if (
            len(pose) == 33
            and points
            and landmarks_valid(
                [floor.Landmark(*pose[j + side]) for j in (11, 23, 27)], rules
            )
        ):
            usable.append((idx, t))
        landmarks = [
            dict(zip(("x", "y", "z", "visibility", "presence"), point, strict=True))
            for point in pose
        ]
        if flatten_z:
            for landmark in landmarks:
                landmark["z"] = 0.0
        items.append(
            {
                "frame": idx - first,
                "time": (t - frames[0][1]) / 1000,
                "landmarks": landmarks,
            }
        )
    observed_turn = turn in {idx for idx, _ in usable}
    timestamps = [frames[0][1], *(t for _, t in usable), frames[-1][1]]
    gap = max(b - a for a, b in pairwise(timestamps))
    evidence = {
        "side": floor.SIDES[side],
        "turn": turn,
        "supported_frames": len(usable),
        "frames": len(frames),
        "max_observation_gap_ms": gap,
        "observed_turn": observed_turn,
        "guard_passed": observed_turn
        and len(usable) >= 0.75 * len(frames)
        and gap <= 100,
    }
    if turn is None:
        return {
            **evidence,
            "external": "unknown",
            "reason": "missing_camera_turn",
            "p_error": None,
        }
    span = frames[-1][1] - frames[0][1]
    fps = 1000 * (len(frames) - 1) / span
    signals, vis = compact_signals(frames) if captured is None else compute(items, fps)
    features = get_plank(
        signals,
        vis,
        {"start_frame": 0, "end_frame": len(frames) - 1, "bottom_frame": turn - first},
        fps,
    )
    if set(features) != set(model.feature_names_in_):
        raise ValueError("The published features and weights disagree")
    values = pd.DataFrame([features], columns=model.feature_names_in_)
    if not np.isfinite(values.to_numpy()).all():
        return {
            **evidence,
            "external": "unknown",
            "reason": "nonfinite_features",
            "p_error": None,
        }
    classification = int(model.predict(values)[0])
    return {
        **evidence,
        "external": ("pass", "fail")[classification],
        "reason": None,
        "p_error": round(float(model.predict_proba(values)[0][1]), 8),
    }


def study(external, cache, out, fetch, flatten_z=False):
    if out.exists():
        raise FileExistsError(out)
    plan = floor.read(PLAN)
    loaded = load_external(external, fetch, plan)
    if cache is None:
        selected_names = loaded[2][:-1].get_feature_names_out()
        if not all(
            n.startswith(("scaler__hip_deviation_", "scaler__torso_angle_"))
            for n in selected_names
        ):
            raise ValueError(
                "This release requires features outside the compact 2D archive"
            )
    rules = floor.load_config(CONFIG).rules
    fit = EVIDENCE / "floor_supplement.json"
    prior = {
        (r["clip"], r["first"], r["last"]): r
        for r in floor.read(fit)["rows"]
        if r["cohort"] == "mendeley"
    }
    rows, capture_hashes = [], {}
    for _, key, _, clip, frames, reps, offset in panels():
        if offset:
            raise ValueError("Unexpected source clock offset")
        capture = None
        if cache is not None:
            path = cache / (key + ".json")
            capture = floor.read(path)
            if (
                capture["source"] != clip["source_sha256"]
                or capture["model"] != floor.MODEL_SHA
                or capture["roi"] != clip["roi"]
                or capture.get("format") != "image_xy_z_visibility_presence"
            ):
                raise ValueError(f"Wrong capture for {key}")
            capture_hashes[key] = floor.sha256(path)
        for rep in reps:
            first, last = rep["first"], rep["last"]
            original = prior.pop((key, first, last))
            if (
                original["trunk"] != rep["trunk"]
                or original["source"] != clip["source_sha256"]
            ):
                raise ValueError("Frozen clip or rating changed")
            selected = frames[first : last + 1]
            side, turn, observations = floor.side_and_turn(selected, clip, rules)
            result = predict(
                loaded,
                None if capture is None else capture["frames"],
                observations,
                selected,
                side,
                turn,
                rules,
                flatten_z,
            )
            base = original["trunk_final"]
            combined = (
                result["external"]
                if base == "unknown" and result["guard_passed"]
                else base
            )
            rows.append(
                {
                    "clip": key,
                    "first": first,
                    "last": last,
                    "group": original["group"],
                    "time_ms": original["time_ms"],
                    "subtype": rep["trunk"],
                    "reference": {
                        "straight": "pass",
                        "sag": "fail",
                        "pike": "fail",
                        "unknown": "unknown",
                    }[rep["trunk"]],
                    "original": base,
                    "supplement": combined,
                    **result,
                }
            )
    if prior or len(rows) != 132:
        raise ValueError("The frozen cohort was not covered exactly once")

    def metrics(field):
        return summarize(
            [
                (
                    r["reference"],
                    r[field],
                    (r["time_ms"][1] - r["time_ms"][0]) / 1000,
                    r["group"],
                )
                for r in rows
            ]
        )

    fields = ("original", "external", "supplement")
    summaries = {field: metrics(field) for field in fields}
    subtypes = {
        kind: {
            field: dict(Counter(r[field] for r in rows if r["subtype"] == kind))
            for field in fields
        }
        for kind in ("straight", "sag", "pike", "unknown")
    }
    parity = {}
    if cache is None:
        full_path = EVIDENCE / "external_floor_hips.json"
        measured = floor.read(full_path)
        if rows != measured["rows"] or summaries != measured["metrics"]:
            raise ValueError(
                "Archived 2D inference differs from the measured full-video replay"
            )
        parity = {
            "pose_input": "six archived 2D shoulder/hip/ankle tracks",
            "matched_full_capture_rows": len(rows),
            "full_capture_report_sha256": floor.sha256(full_path),
        }
    floor.write_json(
        out,
        {
            "plan_sha256": floor.sha256(
                PLAN
                if not flatten_z
                else floor.ROOT / "configs/c_floor_landmark_depth.json"
            ),
            "source_commit": plan["source_commit"],
            "feature_files": FILES,
            "weight_sha256": plan["weight_sha256"],
            "original_sha256": floor.sha256(fit),
            "detector_sha256": floor.MODEL_SHA,
            "sklearn": sklearn.__version__,
            "capture_sha256": capture_hashes,
            **parity,
            "metrics": summaries,
            "subtypes": subtypes,
            "rows": rows,
        },
    )
    for field in fields:
        print(field, summaries[field]["macro_f1"], summaries[field]["confusion"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--external", type=Path, required=True, help="Cache of the pinned PosePro files"
    )
    parser.add_argument(
        "--cache",
        type=Path,
        help="Optional C all-joint capture directory; by default use archived 2D tracks",
    )
    parser.add_argument(
        "--fetch",
        action="store_true",
        help="Fetch missing PosePro source files and weights",
    )
    parser.add_argument(
        "--flatten-z",
        action="store_true",
        help="Run the registered zero-depth ablation",
    )
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    study(args.external, args.cache, args.out, args.fetch, args.flatten_z)
