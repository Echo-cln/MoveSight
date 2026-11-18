"""Frozen cross-corpus squat comparison on author-labelled EC3D 3D sequences."""
import argparse
from collections import Counter, defaultdict
from dataclasses import replace
import hashlib
import io
import json
from pathlib import Path
import pickle
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from movesight.coaching.config import load_config
from movesight.coaching._core.rules.side_view import _Observation, _stable
from movesight.coaching.io import write_json, write_jsonl
from movesight.coaching.knee_spacing import measure_spacing, personal_cue
from run_c_transfer_probe import decide, geometry
from run_c_candidate_study import metrics
from study_c_personal_knee import ELIGIBLE

PLAN = ROOT / "configs/c_view_transfer_plan.json"
DATA = ROOT / "data/public/ec3d/data_3D.pickle"
DIGEST = "a05c8b4f55f2f43637d2d6cbf40722807ea780f47e84090470bd100c927ebbdf"
LEGS = {"left": (12, 13, 14), "right": (9, 10, 11)}
SHOULDER = {"left": 5, "right": 2}


class ArrayReader(pickle.Unpickler):
    """The pinned author's protocol-3 file contains just two NumPy arrays."""
    def find_class(self, module, name):
        try:
            from numpy._core.multiarray import _reconstruct
        except ImportError:  # NumPy 1.x
            from numpy.core.multiarray import _reconstruct
        allowed = {("numpy.core.multiarray", "_reconstruct"): _reconstruct,
                   ("numpy", "ndarray"): np.ndarray, ("numpy", "dtype"): np.dtype}
        if (module, name) not in allowed:
            raise pickle.UnpicklingError("Unexpected global in EC3D source")
        return allowed[module, name]


def sequences(path, plan):
    if path.stat().st_size != plan["source_bytes"]:
        raise ValueError("Unexpected EC3D file size")
    raw = path.read_bytes()
    blob = hashlib.sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest()
    if hashlib.sha256(raw).hexdigest() != DIGEST or blob != plan["source_blob"]:
        raise ValueError("EC3D file differs from the pinned author release")
    source = ArrayReader(io.BytesIO(raw)).load()
    labels, positions = source["labels"], source["poses"]
    if (labels.shape != (29789, 5) or labels.dtype.kind != "U"
            or positions.shape != (len(labels), 3, 25) or positions.dtype.kind != "f"):
        raise ValueError("Unexpected EC3D arrays")
    groups = defaultdict(list)
    for index, (exercise, person, instruction, rep, frame) in enumerate(labels):
        if exercise == "SQUAT":
            groups[str(person), int(instruction), int(rep)].append((int(frame), index))
    selected = {}
    for key, frames in groups.items():
        if key[1] not in (1, 3, 4, 5):
            continue
        frames.sort()
        ids = np.array([f for f, _ in frames])
        if len(set(ids)) != len(ids) or ids[-1] - ids[0] > 1800:
            raise ValueError(f"Implausible or duplicated source frame IDs for {key}")
        # Missing source frames keep their original elapsed time and lose geometry.
        points = np.full((int(ids[-1] - ids[0]) + 1, 25, 3), np.nan)
        points[ids - ids[0]] = positions[[idx for _, idx in frames]].transpose(0, 2, 1)
        selected[key] = (int(ids[0]), points, len(ids))
    return selected, dict(sorted(Counter(k[1] for k in groups).items()))


def anatomical_planes(support, shoulder_ids=(5, 2), ankle_ids=(14, 11)):
    edges = []
    for points in support:
        n = max(1, int(.1 * len(points)))
        edges.extend((points[:n], points[-n:]))
    edges = np.concatenate(edges)
    shoulders = edges[:, shoulder_ids].mean(axis=1)
    ankles = edges[:, ankle_ids].mean(axis=1)
    valid = np.isfinite(shoulders - ankles).all(axis=1)
    if not valid.any():
        raise ValueError("No usable standing reference for projection axes")
    vertical = np.median((shoulders - ankles)[valid], axis=0)
    length = np.linalg.norm(vertical)
    if not np.isfinite(length) or length < 1e-9:
        raise ValueError("Degenerate standing height")
    up = vertical / length
    left, right = shoulder_ids
    across = np.median((edges[:, left] - edges[:, right])[valid], axis=0)
    across -= (across @ up) * up
    if np.linalg.norm(across) < 1e-9:
        raise ValueError("Degenerate standing shoulder line")
    lateral = across / np.linalg.norm(across)
    return np.stack((lateral, np.cross(lateral, up), -up), axis=1) * (500 / length)


def bottom_spacing(points, first):
    hips, ankles = points[:, (12, 9)], points[:, (14, 11)]
    descent = hips[:, :, 1].mean(axis=1) - ankles[:, :, 1].mean(axis=1)
    if len(points) < 5 or not np.isfinite(descent).all():
        return None, None
    i = int(np.argmax(np.convolve(descent, np.ones(5) / 5, mode="valid")))
    window = slice(i, i + 5)
    width = np.abs(ankles[:, 0, 0] - ankles[:, 1, 0])
    valid = np.isfinite(points[:, (9, 10, 11, 12, 13, 14)]).all(axis=(1, 2)) & (width >= 20)
    if valid.mean() < .75 or not valid[window].all():
        return None, first + i
    knee_span = np.abs(points[window, 13, 0] - points[window, 10, 0])
    return float(np.median(knee_span / width[window])), first + i


def knee_line(frame, settings):
    lh, rh, lk, rk, la, ra = frame[[12, 9, 13, 10, 14, 11]]
    size = abs(rh[0] - lh[0])
    if (not np.isfinite([lh, rh, lk, rk, la, ra]).all()
            or size < max(settings.min_reference_length_px, 1000 * settings.min_hip_width_ratio)
            or (rh[0] - lh[0]) * (ra[0] - la[0]) <= 0):
        return None
    deviations = []
    sign = np.sign(rh[0] - lh[0])
    for hip, knee, ankle, direction in ((lh, lk, la, sign), (rh, rk, ra, -sign)):
        length = ankle[1] - hip[1]
        if length < settings.min_reference_length_px or not hip[1] <= knee[1] <= ankle[1]:
            return None
        position = (knee[1] - hip[1]) / length
        line = hip[0] + position * (ankle[0] - hip[0])
        deviations.append(direction * (knee[0] - line) / size)
    return float(max(0, *deviations))


def whole_rep(values, first, settings, low, high, *, conservative=False, torso=False):
    """Geometric counterpart of the existing whole-repetition timing/decision gates."""
    rows = [_Observation(i, round((first + i) * 1000 / 30), "unknown", v, None, (), None)
            for i, v in enumerate(values)]
    valid = [r for r in rows if r.angle is not None]
    if len(valid) < settings.min_valid_samples or len(valid) / len(rows) < settings.min_valid_coverage:
        return "unknown", "INSUFFICIENT_GEOMETRY"
    edges = [rows[0].t_ms, *[r.t_ms for r in valid], round((first + len(rows)) * 1000 / 30)]
    gap = max(b - a for a, b in zip(edges, edges[1:]))
    if gap > settings.max_gap_ms:
        return "unknown", "TRACKING_GAP"
    if torso:
        initial = []
        for row in rows:
            if row.angle is None or row.t_ms - rows[0].t_ms > settings.baseline_window_ms:
                break
            initial.append(row.angle)
            if len(initial) >= settings.min_valid_samples and row.t_ms - rows[0].t_ms >= settings.stable_window_ms:
                break
        if len(initial) < settings.min_valid_samples or rows[len(initial)-1].t_ms - rows[0].t_ms < settings.stable_window_ms:
            return "unknown", "INSUFFICIENT_BASELINE"
        delta = (np.asarray(initial) - initial[0] + 180) % 360 - 180
        if np.ptp(delta) > settings.baseline_max_spread_deg:
            return "unknown", "UNSTABLE_BASELINE"
        center = initial[0] + float(np.median(delta))
        rows = [replace(r, angle=abs((r.angle - center + 180) % 360 - 180)) if r.angle is not None else r for r in rows]
        valid = [r for r in rows if r.angle is not None]
    if _stable(rows, lambda v: v >= high, settings):
        return "fail", "EXPERIMENTAL_PROJECTION_DEVIATION"
    if sum(r.angle <= low for r in valid) / len(valid) >= settings.min_valid_coverage and _stable(rows, lambda v: v <= low, settings):
        if conservative and _stable(rows, lambda v: v > low, settings):
            return "unknown", "UNRESOLVED_ALIGNMENT_DEVIATION"
        if gap > settings.stable_window_ms:
            return "unknown", "OBSERVATION_WINDOW_UNOBSERVED"
        return "pass", None
    return "unknown", "BORDERLINE_OR_UNSTABLE_EVIDENCE"


def consensus(sides):
    values = set(sides)
    return next(iter(values)) if len(values) == 1 else "unknown"


def prepare(entry, planes, cfg):
    first, xyz, count = entry
    coords = xyz @ planes
    front, side = coords[:, :, (0, 2)], coords[:, :, (1, 2)]
    spacing, bottom = bottom_spacing(front, first)
    six = front[:, (12, 9, 13, 10, 14, 11)]
    # EC3D supplies reconstructed coordinates only. This mask asserts finite
    # geometry; it cannot supply a camera visibility score.
    separate_spacing = measure_spacing(six, np.isfinite(six).all(axis=2), 1000, first)
    line, reason = whole_rep([knee_line(f, cfg) for f in front], first, cfg,
                             cfg.squat_knee_pass_max_ratio, cfg.squat_knee_fail_min_ratio, conservative=True)
    torso, depth, tilt_spans = {}, {}, {}
    for name, joints in LEGS.items():
        vector = side[:, SHOULDER[name]] - side[:, joints[0]]
        angle = np.degrees(np.arctan2(vector[:, 0], -vector[:, 1]))
        values = [float(v) if np.isfinite(v) and length >= cfg.min_reference_length_px else None
                  for v, length in zip(angle, np.linalg.norm(vector, axis=1))]
        torso[name] = whole_rep(values, first, cfg, cfg.squat_torso_pass_max_deg, cfg.squat_torso_fail_min_deg, torso=True)
        finite = [v for v in values if v is not None]
        tilt_spans[name] = float(np.ptp(np.degrees(np.unwrap(np.radians(finite))))) if finite else None
        depth[name] = geometry(side, first, joints, cfg)
    return {"first": first, "last": first + len(xyz) - 1, "source_frames": count, "spacing": spacing,
            "bottom_window_first": bottom, "line": line, "line_reason": reason, "torso": torso, "depth": depth,
            "separate_spacing": separate_spacing, "tilt_spans": tilt_spans}


def depth_score(prepared, refs, cfg):
    sides = {}
    for name, (rows, spans, extension, excursion, bottom) in prepared["depth"].items():
        ref = refs[name]
        personal = "unknown"
        if ref is not None and extension is not None and extension >= cfg.min_reference_length_px:
            deficit = [replace(r, angle=1 - max(0, 1 - r.angle / extension) / ref) if r.angle is not None else r for r in spans]
            personal = decide(deficit, cfg.squat_depth_deficit_pass_max, cfg.squat_depth_deficit_fail_min, cfg)
        sides[name] = {"angle": decide(rows, cfg.squat_depth_pass_max_deg, cfg.squat_depth_fail_min_deg, cfg),
                       "personal": personal, "excursion": excursion,
                       "bottom_frame": prepared["first"] + bottom if bottom is not None else None}
    return dict(sides=sides, **{v: consensus(s[v] for s in sides.values()) for v in ("angle", "personal")})


def error_metrics(labelled, predictions):
    result = metrics(labelled, predictions)
    hits, false_alarms, released = result["tp"], result["fp"], result["fn_pass"]
    def ratio(n, d):
        return n / d if d else None
    result["unknown_on_error"] = result["gt_fail"] - hits - released
    result["unknown_on_correct"] = result["unknown"] - result["unknown_on_error"]
    result["error_precision"] = ratio(hits, hits + false_alarms)
    result["decided_error_recall"] = ratio(hits, hits + released)
    result["decided_error_f1"] = ratio(2 * hits, 2 * hits + false_alarms + released)
    result["operational_error_f1"] = ratio(2 * hits, hits + false_alarms + result["gt_fail"])
    return result


def summarize(rows):
    results = {}
    for rule, variants in (("knee", ("line", "augmented")), ("depth", ("angle", "personal")), ("torso", ("verdict",))):
        eligible = [r for r in rows if rule in r]
        labelled = [dict(truth=r[rule]["truth"]) for r in eligible]
        results[rule] = {v: error_metrics(labelled, [r[rule][v] for r in eligible]) for v in variants}
        if rule == "knee":
            results[rule]["cue_only"] = {truth: dict(Counter(r[rule]["cue"] for r in eligible if r[rule]["truth"] == truth))
                                          for truth in ("pass", "fail")}
    return results


def run(path, out):
    plan = json.loads(PLAN.read_text(encoding="utf8"))["ec3d"]
    cfg = load_config(ROOT / "configs/experimental_projection_research.json").rules
    traces, inventory = sequences(path, plan)
    rows, references = [], []
    for person in sorted({k[0] for k in traces}):
        keys = sorted(k for k in traces if k[0] == person)
        support = [k for k in keys if k[1] == 1][:2]
        if len(support) != 2:
            raise ValueError(f"Expected two known correct reference trials for {person}")
        planes = anatomical_planes([traces[k][1] for k in support])
        cooked = {k: prepare(traces[k], planes, cfg) for k in keys}
        spacing_pair = [cooked[k]["spacing"] for k in support]
        ref = sum(spacing_pair) / 2 if all(v is not None and v > 0 for v in spacing_pair) else None
        refs = {}
        for side in LEGS:
            pair = [cooked[k]["depth"][side][3] for k in support]
            refs[side] = sum(pair) / 2 if all(v is not None and v > .03 for v in pair) else None
        references.append({"person": person, "correct_rep_ids": [k[2] for k in support],
                           "frame_ranges": [[cooked[k]["first"], cooked[k]["last"]] for k in support],
                           "spacing": ref, "excursion": refs, "axis_columns_scaled": planes.tolist()})
        for key in keys:
            if key in support:
                continue
            item = cooked[key]
            if item["first"] <= max(cooked[k]["last"] for k in support):
                raise ValueError("Reference repetitions must precede every scored trial in this release")
            code = key[1]
            truth = "pass" if code == 1 else "fail"
            row = {"person": person, "instruction": code, "rep_id": key[2],
                   **{f: item[f] for f in ("first", "last", "source_frames")}}
            if code in (1, 3):
                x = item["spacing"]
                deficit = 1 - x / ref if ref is not None and x is not None else None
                cue = "unavailable" if deficit is None or item["line_reason"] not in ELIGIBLE else (
                    "trigger" if deficit >= .175 else "no_trigger")
                row["knee"] = {"truth": truth, "line": item["line"], "line_reason": item["line_reason"], "cue": cue,
                               "augmented": "fail" if cue == "trigger" else item["line"], "shortfall": deficit,
                               "spacing": x, "bottom_window_first": item["bottom_window_first"]}
                row["post_hoc_spacing"] = personal_cue(item["separate_spacing"], [cooked[k]["separate_spacing"] for k in support])
            if code in (1, 4):
                row["depth"] = dict(truth=truth, **depth_score(item, refs, cfg))
            if code in (1, 5):
                sides = item["torso"]
                row["torso"] = {"truth": truth, "sides": sides, "verdict": consensus(v[0] for v in sides.values())}
                row["torso_span_degrees"] = item["tilt_spans"]
            rows.append(row)
    spacing_diagnostic = {truth: dict(Counter(r["post_hoc_spacing"]["cue"] for r in rows
                          if "knee" in r and r["knee"]["truth"] == truth)) for truth in ("pass", "fail")}
    tilt_diagnostic = {}
    for truth in ("pass", "fail"):
        spans = [max(r["torso_span_degrees"].values()) for r in rows if "torso" in r and r["torso"]["truth"] == truth
                 and all(v is not None for v in r["torso_span_degrees"].values())]
        tilt_diagnostic[truth] = {"n": len(spans), "median_deg": float(np.median(spans)), "maximum_deg": max(spans)}
    report = {"source_commit": plan["source_commit"], "source_blob": plan["source_blob"],
              "sha256": DIGEST, "bytes": path.stat().st_size, "author_squat_reps_by_code": inventory,
              "cohort": "EC3D author instructions; fixed constructed planes, no image visibility or individual camera. Authors centered on the hip and rotated each pose to a vertical spine.",
              "known_correct_support_excluded": sum(len(p["correct_rep_ids"]) for p in references),
              "references": references, "unique_queries": len(rows), "results": summarize(rows),
              "post_hoc_spacing_only": spacing_diagnostic, "within_rep_torso_span": tilt_diagnostic,
              "per_person": {p["person"]: summarize([r for r in rows if r["person"] == p["person"]]) for p in references},
              "missing_frames_in_queries": sum(r["last"] - r["first"] + 1 - r["source_frames"] for r in rows)}
    out.mkdir(parents=True, exist_ok=False)
    write_json(out / "report.json", report)
    write_jsonl(out / "repetitions.jsonl", rows)
    print(json.dumps({k: report[k] for k in ("author_squat_reps_by_code", "results", "missing_frames_in_queries")}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=DATA)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    run(args.source, args.out)
