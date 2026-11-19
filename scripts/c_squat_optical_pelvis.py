"""Compare two published hip-centre estimates on cached optical squat trajectories."""

from pathlib import Path

import numpy as np
from compare_c_optical_knees import SIDES
from fetch_c_dual_prefixes import CACHE
from study_c_dual_squat import optical_markers
from study_c_profile_knee_transfer import EVIDENCE, NATIVE
from study_c_rotation_order import band, knee_gap, sources
from study_c_side_pushups import read, sha256


def unit(vector):
    length = np.linalg.norm(vector, axis=1, keepdims=True)
    return np.divide(
        vector, length, out=np.full_like(vector, np.nan), where=length > 1e-8
    )


def pelvis_centres(pelvis, up):
    """Estimate hip positions in mm from LASI, RASI, LPSI, RPSI markers."""
    front, rear = np.split(pelvis, 2, axis=1)
    center = front.mean(axis=1)
    across = front[:, 0] - front[:, 1]
    facing = center - rear.mean(axis=1)
    width = float(np.nanmedian(np.linalg.norm(across, axis=1)))
    depth = float(np.nanmedian(np.linalg.norm(facing, axis=1)))
    if not (np.isfinite([width, depth]).all() and width > 0 and depth > 0):
        raise ValueError("Pelvis landmarks do not define fixed recording dimensions")
    lateral = unit(across)
    anterior = unit(facing - (facing * lateral).sum(axis=1, keepdims=True) * lateral)
    superior = np.cross(lateral, anterior)
    pole = superior[:, up : up + 1]
    superior = np.where(abs(pole) > 1e-8, superior * np.sign(pole), np.nan)
    definitions = {
        "bell": (0.36 * width, -0.19 * width, -0.30 * width),
        "harrington": (0.33 * width + 7.3, -0.24 * depth - 9.9, -0.30 * width - 10.9),
    }
    hips = {"midpoint": (front + rear) / 2, "anterior": front, "posterior": rear}
    for name, (ml, ap, si) in definitions.items():
        base = center + ap * anterior + si * superior
        hips[name] = np.stack((base + ml * lateral, base - ml * lateral), axis=1)
    return hips, {"width_mm": round(width, 2), "depth_mm": round(depth, 2)}


def pelvis_gaps(pelvis, knees, ankles, up):
    """Return internal left minus right from each optical hip definition."""
    hips, dimensions = pelvis_centres(pelvis, up)
    signals = {
        k: knee_gap(np.concatenate((h, knees, ankles), axis=1)) for k, h in hips.items()
    }
    return signals, dimensions


def signed_evidence(signal, first, hz, rules):
    """Count the native samples exactly, inclusive of the two interval endpoints."""
    values = np.atleast_2d(signal)
    needed = int(np.ceil(rules.stable_window_ms * hz / 1000))
    peak = np.max(abs(values)) if np.isfinite(values).all() else np.nan
    decision = "pass" if peak <= rules.squat_symmetry_pass_max_deg else "unknown"
    windows = []
    mask = np.zeros(values.shape[1], dtype=np.int8)
    for sign, side in ((1, "right"), (-1, "left")):
        active = np.flatnonzero(
            (sign * values >= rules.squat_symmetry_fail_min_deg).all(axis=0)
        )
        for block in np.split(active, np.flatnonzero(np.diff(active) != 1) + 1):
            if len(block) > needed:
                a, b = int(block[0]), int(block[-1])
                windows.append(
                    {"side": side, "frames": [first + a, first + a + needed, first + b]}
                )
                mask[a : b + 1] = sign
                decision = "fail"
    return {
        "verdict": decision,
        "frames_observed": int(np.isfinite(values).all(axis=0).sum()),
        "peak_abs_gap_deg": round(float(peak), 3) if np.isfinite(peak) else None,
        "windows": sorted(windows, key=lambda x: x["frames"][0]),
    }, mask


def capture_reference(signals, a, b, hz, rules):
    if a < 0 or b < a or any(b >= len(s) for s in signals.values()):
        raise ValueError("Optical window out of bounds")
    t = np.arange(a, b + 1) * (1000 / hz)
    part = {k: v[a : b + 1] for k, v in signals.items()}
    older = {
        k: band(part[k], t, rules)["verdict"]
        for k in ("midpoint", "anterior", "posterior")
    }
    votes = set(older.values())
    older["consensus"] = votes.pop() if len(votes) == 1 else "unknown"
    anatomical = {}
    for name in ("bell", "harrington"):
        anatomical[name], _ = signed_evidence(part[name], a, hz, rules)
    pair = np.stack([part["bell"], part["harrington"]])
    anatomical["agreement"], marked = signed_evidence(pair, a, hz, rules)
    return {"old": older, "anatomical": anatomical}, marked, pair.mean(axis=0)


def capital_recordings(extension):
    previous = read(EVIDENCE / "cached_parallel_depth.json")["people"]
    for rec in previous:
        person, seconds = rec["person"], rec["seconds"]
        root = CACHE if seconds == 30 else CACHE / f"first_{seconds}s"
        path = root / "02_markerbased_data" / person / "Squat.trc"
        windows = [(r["first"], r["last"]) for r in rec["repetitions"]]
        yield person, seconds, path, rec["sha256"], windows
    for study in ("capital_four", "capital_remaining"):
        for person, rec in read(EVIDENCE / f"{study}.json")["screening"].items():
            if rec["status"] != "complete":
                raise ValueError(f"Unverified optical prefix for {person}")
            path = Path(extension) / "02_markerbased_data" / person / "Squat.trc"
            windows = [
                (r["frames_120hz"][0], r["frames_120hz"][-1]) for r in rec["rows"]
            ]
            yield person, 12, path, rec["sha256"], windows


def optical_inventory(extension, rules):
    rows, capital = [], {}
    for person, seconds, path, digest, windows in capital_recordings(extension):
        if sha256(path) != digest or person in capital:
            raise ValueError(f"Changed or repeated Capital recording {person}")
        points = optical_markers(path, seconds)
        signals, size = pelvis_gaps(*(p * 1000 for p in points), up=1)
        capital[person] = signals
        for a, b in windows:
            ref, _, _ = capture_reference(signals, a, b, 120, rules)
            rows.append(
                {
                    "source": "Capital",
                    "person": person,
                    "frames": [a, b],
                    "hz": 120,
                    "sha256": digest,
                    "pelvis": size,
                    **ref,
                }
            )

    frozen = {(r["form"], r["person"], r["rep"]): r for r in read(NATIVE)["rows"]}
    for panel in ("reviewed", "confirmation"):
        for key, paths in sorted(sources(panel, False, False).items()):
            old = frozen.pop(key)
            path = paths[2]
            if old["panel"] != panel or sha256(path) != old["source_sha256"][2]:
                raise ValueError(f"Changed Vicon source {key}")
            points = np.loadtxt(path, delimiter=",").reshape(-1, 39, 3)
            points[(points == 0).all(axis=2)] = np.nan
            # Author table uses one-based marker IDs; left and right are anatomical.
            ids = np.asarray(SIDES).T - 1
            pelvis = points[:, ids[:2].ravel()]
            signals, size = pelvis_gaps(
                pelvis, points[:, ids[2]], points[:, ids[3]], up=2
            )
            ref, _, _ = capture_reference(signals, 0, len(points) - 1, 100, rules)
            if any(
                ref["old"][k] != old["reference"][k]
                for k in ("midpoint", "anterior", "posterior")
            ):
                raise ValueError(f"Vicon conventions changed for {key}")
            rows.append(
                {
                    "source": "UI-PRMD",
                    "person": key[1],
                    "trial": list(key),
                    "frames": [0, len(points) - 1],
                    "hz": 100,
                    "sha256": old["source_sha256"][2],
                    "pelvis": size,
                    **ref,
                }
            )
    if frozen:
        raise ValueError("Incomplete Vicon panel")
    return rows, capital
