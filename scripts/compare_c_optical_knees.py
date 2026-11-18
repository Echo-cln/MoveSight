"""Compare frozen frontal squat results with same-trial UI-PRMD Vicon markers."""
from argparse import ArgumentParser
import csv
import gzip
import io
import json
from pathlib import Path
from urllib.parse import quote

import numpy as np

from fetch_c_calibration_squats import members
from fetch_c_symmetry_floor import CACHE, fetch
from study_c_side_pushups import ROOT, load_config, sha256

DATASET = "https://zenodo.org/api/records/23104965/files/"
QUERIES = ROOT / "docs/C/evidence/v090/segment_flexion/queries.jsonl"
EVIDENCE = ROOT / "docs/C/evidence/external_pilot"
HZ = 100
# One-based marker numbers in UI-PRMD Table 2: ASIS, PSIS, lateral knee, lateral ankle.
SIDES = ((24, 26, 29, 31), (25, 27, 35, 37))


def knee_flexion(markers, numbers):
    anterior, posterior, knee, ankle = markers[:, np.array(numbers) - 1].transpose(1, 0, 2)
    pelvis = (anterior + posterior) / 2
    thigh, shank = pelvis - knee, ankle - knee
    lengths = np.linalg.norm(thigh, axis=1) * np.linalg.norm(shank, axis=1)
    valid = np.isfinite(lengths) & (lengths > 0)
    for point in (anterior, posterior, knee, ankle):
        valid &= np.isfinite(point).all(axis=1) & np.any(point != 0, axis=1)
    angles = np.full(len(knee), np.nan)
    cosine = np.sum(thigh[valid] * shank[valid], axis=1) / lengths[valid]
    angles[valid] = 180 - np.degrees(np.arccos(np.clip(cosine, -1, 1)))
    return angles


def longest_interval(mask):
    frames = np.flatnonzero(mask)
    if not len(frames):
        return None
    runs = np.split(frames, np.flatnonzero(np.diff(frames) != 1) + 1)
    longest = max(runs, key=len)
    return [int(longest[0]), int(longest[-1])]


def interval_ms(interval):
    return (interval[1] - interval[0]) * 1000 // HZ if interval else 0


def marker_measurements(path, rules):
    table = np.loadtxt(path, delimiter=",", ndmin=2)
    if table.shape[1] != 39 * 3 or len(table) < 2:
        raise ValueError(f"Expected 39 Vicon position triples per row in {path.name}")
    markers = table.reshape(-1, 39, 3)
    left, right = (knee_flexion(markers, side) for side in SIDES)
    pelvis = markers[:, [23, 24, 25, 26]]
    height = pelvis[:, :, 2].mean(axis=1)
    height[~np.isfinite(pelvis).all(axis=(1, 2)) | (pelvis == 0).all(axis=2).any(axis=1)] = np.nan
    diff = np.abs(left - right)
    valid = np.isfinite(diff)
    peak = int(np.nanargmax(diff)) if valid.any() else None
    interval = longest_interval(diff >= rules.squat_symmetry_fail_min_deg)
    duration = interval_ms(interval)
    sustained = duration >= rules.stable_window_ms
    metrics = dict(frames=len(table), usable_frames=int(valid.sum()), peak_frame=peak,
                   max_difference_deg=round(float(diff[peak]), 3) if peak is not None else None,
                   longest_above_threshold_frames=interval, above_threshold_duration_ms=duration,
                   sustained_difference=sustained if sustained or valid.all() else None)
    if sustained:
        metrics["flexion_at_peak_deg"] = {"left": round(float(left[peak]), 3), "right": round(float(right[peak]), 3)}
        metrics["lowest_pelvis_frame"] = int(np.nanargmin(np.where(valid, height, np.nan)))
        alternatives = {}
        for label, index in (("ASIS_only", 0), ("PSIS_only", 1)):
            angles = [knee_flexion(markers, (side[index], side[index], *side[2:])) for side in SIDES]
            alternate = np.abs(angles[0] - angles[1])
            run = longest_interval(alternate >= rules.squat_symmetry_fail_min_deg)
            alternatives[label] = dict(max_difference_deg=round(float(np.nanmax(alternate)), 3),
                                       above_threshold_duration_ms=interval_ms(run))
        metrics["hip_marker_sensitivity"] = alternatives
    return metrics, np.column_stack((left, right, height))


def compare(retrieve, traces):
    rules = load_config(ROOT / "configs/experimental_shoulder_travel.json").rules
    archive = [json.loads(line) for line in QUERIES.read_text(encoding="utf8").splitlines()]
    queries = {(r["author_form"], r["person"], r["rep"]): r for r in archive if r["panel"] == "unseen_s05_s08"}
    locks = json.loads((EVIDENCE / "vicon_sources.json").read_text(encoding="utf8"))
    rows = []
    for form in ("correct", "incorrect"):
        incorrect = form == "incorrect"
        paths = [name.replace("/Kinect/", "/Vicon/") for name in members(incorrect, transfer=True)
                 if "/Positions/" in name]
        source = "vicon_transfer_" + form
        missing = [member for member in paths if not (CACHE / source / member).is_file()]
        if retrieve and missing:
            name = paths[0].split("/")[0] + ".zip"
            url = DATASET + quote(name) + "/content"
            try:
                fetch(source, url, locks["archives"][name], missing, 6_000_000)
            except OSError:
                # The file route serves the same versioned archive when the API range route times out.
                url = "https://zenodo.org/records/23104965/files/" + quote(name) + "?download=1"
                fetch(source, url, locks["archives"][name], missing, 6_000_000)
        for member in paths:
            path = CACHE / source / member
            expected = locks["positions"][member]
            if path.stat().st_size != expected["bytes"] or sha256(path) != expected["sha256"]:
                raise ValueError("Optical source changed: " + member)
            _, person, rep, *_ = path.stem.split("_")
            number = int(rep[1:])
            old = queries.pop((form, person, number))
            proxy = old["reference_3d"]
            optical, signals = marker_measurements(path, rules)
            if traces is not None:
                traces.append(((person, form, number), signals))
            rows.append(dict(person=person, rep=number, author_form=form, member=member,
                             kinect_proxy_peak_deg=round(proxy["max_bilateral_angle_difference_deg"], 3),
                             kinect_proxy_verdict=proxy["verdict"], kinect_frames=old["last"] - old["first"] + 1,
                             c_frontal=old["baseline"]["verdict"], c_frontal_reason=old["baseline"]["reason"],
                             raw_projected_angles=old["raw_projected_angles"]["verdict"],
                             research_hinge=old["hinge"]["verdict"], research_hinge_reason=old["hinge"]["reason"],
                             optical=optical))
    if queries or len(rows) != 24:
        raise ValueError("Optical members and frozen trial identities differ")
    return dict(vicon_hz=HZ, difference_threshold_deg=rules.squat_symmetry_fail_min_deg,
                stable_window_ms=rules.stable_window_ms, repetitions=rows)


def write_traces(path, traces):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as zipped:
        with io.TextIOWrapper(zipped, encoding="utf8", newline="") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(("person", "author_form", "rep", "vicon_frame", "relative_ms",
                             "left_flexion_deg", "right_flexion_deg", "pelvis_height_mm"))
            for trial, signals in traces:
                for frame, signal in enumerate(signals):
                    values = (f"{v:.4f}" if np.isfinite(v) else "" for v in signal)
                    writer.writerow((*trial, frame, frame * 1000 // HZ, *values))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true", help="Fetch only the 24 locked position tables")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--traces", type=Path, help="Also export per-frame optical measurements as CSV.GZ")
    args = parser.parse_args()
    if args.out.exists() or (args.traces and (args.traces.exists() or args.traces.resolve() == args.out.resolve())):
        parser.error("Choose separate new output files")
    traces = [] if args.traces else None
    results = compare(args.fetch, traces)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf8") as out:
        json.dump(results, out, indent=2, allow_nan=False)
        out.write("\n")
    if args.traces:
        write_traces(args.traces, traces)
