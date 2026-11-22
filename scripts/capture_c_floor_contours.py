"""Measure six cross-sections of the foreground silhouette on previously reviewed source frames."""

import argparse
import gzip
import json
from pathlib import Path

import numpy as np
from capture_c_floor_support_chain import MEMBERS, capture_archived, catalog
from prepare_c_uncounted_floor import REVIEW as EXTRA_REVIEW
from study_c_external_floor_panels import EVIDENCE, floor, inputs
from study_c_uncounted_floor import POSES, loaded

PLAN = floor.ROOT / "configs/c_floor_silhouette_transfer.json"
TRACKS = EVIDENCE / "floor_contours.jsonl.gz"
STATIONS = np.array([0.15, 0.30, 0.45, 0.60, 0.75, 0.85])
OFFSETS = np.arange(-70, 71) / 200
MISSING_REASONS = {
    "axis_geometry",
    "hip_outside_axis",
    "implausible_width",
    "joint_visibility",
    "landmark_mismatch",
    "missing_body",
    "no_foreground",
    "separate_component",
    "unobserved_edge",
}


def all_segments(*, with_closing=False):
    yield from inputs(with_closing=with_closing)
    clips, tracks, owners = loaded(POSES)
    for k, c in sorted(clips.items()):
        for r in c["reps"]:
            yield "uncounted", k, c, tracks[k][r["first"] : r["last"] + 1 + with_closing], owners[k]


def visible_edges(foreground, observed, seed):
    runs = np.diff(np.r_[0, foreground.astype(np.int8), 0])
    starts = np.flatnonzero(runs == 1)
    ends = np.flatnonzero(runs == -1) - 1
    if not len(starts):
        return None, "missing_body"
    distance = np.maximum.reduce(
        (OFFSETS[starts] - seed, seed - OFFSETS[ends], np.zeros(len(starts)))
    )
    k = int(
        np.lexsort((abs((OFFSETS[starts] + OFFSETS[ends]) / 2 - seed), distance))[0]
    )
    a, b = starts[k], ends[k]
    if distance[k] > 0.04 + 1e-12:
        return None, "separate_component"
    if a == 0 or b == len(observed) - 1 or not observed[a - 1] or not observed[b + 1]:
        return None, "unobserved_edge"
    width = OFFSETS[b] - OFFSETS[a]
    if not 0.015 - 1e-12 <= width <= 0.35 + 1e-12:
        return None, "implausible_width"
    # Integers count multiples of 0.005 of the projected shoulder-to-ankle length.
    return [int(a) - 70, int(b) - 70], None


def profile(mask, roi, xy):
    shoulder, hip, ankle = np.asarray(xy, dtype=float)
    axis = ankle - shoulder
    length = np.linalg.norm(axis)
    if not np.isfinite(xy).all() or length < 40 or abs(axis[0]) <= abs(axis[1]):
        return "axis_geometry"
    u = axis / length
    up = np.sign(u[0]) * np.array([u[1], -u[0]])
    hx, hy = (hip - shoulder) @ np.column_stack((u, up)) / length
    if not 0.15 <= hx <= 0.75:
        return "hip_outside_axis"
    # xy and the sampling grid are in original movie pixels; masks are relative to the crop.
    pos = shoulder + length * (
        STATIONS[:, None, None] * u + OFFSETS[None, :, None] * up
    )
    x0, y0, x1, y1 = roi
    h, w = mask.shape
    ij = np.floor((pos - [x0, y0] + 0.5) * [w / (x1 - x0), h / (y1 - y0)]).astype(int)
    x, y = ij[:, :, 0], ij[:, :, 1]
    visible = (x >= 0) & (x < w) & (y >= 0) & (y < h)
    values = mask[y.clip(0, h - 1), x.clip(0, w - 1)]
    visible &= np.isfinite(values)
    fg = visible & (values >= 0.50)
    seeds = np.where(STATIONS <= hx, hy * STATIONS / hx, hy * (1 - STATIONS) / (1 - hx))
    result = []
    for body, seen, seed in zip(fg, visible, seeds, strict=True):
        edges, reason = visible_edges(body, seen, seed)
        if edges is None:
            return reason
        result.extend(edges)
    return result


def measure(det, points, clip, frame, agrees):
    if not agrees:
        return ["landmark_mismatch"] * 2
    if not det.segmentation_masks or not floor.foreground(frame, clip):
        return ["no_foreground"] * 2
    mask = det.segmentation_masks[0].numpy_view()
    if mask.ndim == 3 and mask.shape[-1] == 1:
        mask = mask[:, :, 0]
    if mask.ndim != 2:
        raise ValueError("Unexpected silhouette dimensions")
    dims = np.array(frame[2:4])
    result = []
    for side in (0, 1):
        joints = np.array([points[j + side] for j in (11, 23, 27)])
        if not (
            np.isfinite(joints).all()
            and (joints[:, :2] >= 0).all()
            and (joints <= 1).all()
            and (joints[:, 2] >= 0.6).all()
            and (joints[:, 3] >= 0.5).all()
        ):
            result.append("joint_visibility")
        else:
            result.append(profile(mask, clip["roi"], joints[:, :2] * dims))
    return result


def identity():
    return {
        "kind": "floor_contours",
        "plan_sha256": floor.sha256(PLAN),
        "earlier_membership_sha256": floor.sha256(MEMBERS),
        "last_review_sha256": floor.sha256(EXTRA_REVIEW),
    }


def read_contours(path):
    records = {}
    with gzip.open(path, "rt", encoding="utf8") as f:
        header = json.loads(next(f))
        if (
            any(header.get(k) != v for k, v in identity().items())
            or header.get("model_sha256") != floor.MODEL_SHA
            or header.get("stations") != STATIONS.tolist()
            or header.get("distance_unit") != 0.005
        ):
            raise ValueError("Contours do not match the registered study")
        for line in f:
            key, frame, t, matched, values = json.loads(line)
            if (
                (key, frame) in records
                or len(values) != 2
                or key not in header["movies"]
            ):
                raise ValueError("Repeated or unidentified silhouette sample")
            for v in values:
                if isinstance(v, str):
                    if v not in MISSING_REASONS:
                        raise ValueError("Unknown silhouette rejection reason")
                    continue
                if (
                    not matched
                    or not isinstance(v, list)
                    or len(v) != 12
                    or any(type(i) is not int or abs(i) >= 70 for i in v)
                    or any(
                        not 3 <= b - a <= 70
                        for a, b in zip(v[::2], v[1::2], strict=True)
                    )
                ):
                    raise ValueError("Invalid silhouette edges")
            records[key, frame] = t, matched, values
    if any(
        sum(k == key for k, _ in records) != m["unique_action_frames"]
        for key, m in header["movies"].items()
    ):
        raise ValueError("Incomplete source movie contours")
    return header, records


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--workers", type=int, default=3)
    args = p.parse_args()
    capture_archived(
        args.model,
        args.out,
        args.workers,
        catalog(all_segments()),
        identity(),
        measure,
        {"stations": STATIONS.tolist(), "distance_unit": 0.005},
        masks=True,
    )
