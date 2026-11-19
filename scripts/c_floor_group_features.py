"""Extract camera-only, time-gated features from the frozen side-floor repetitions."""

from collections import defaultdict
from itertools import groupby, pairwise
from math import dist
from statistics import median

import numpy as np
from study_c_upper_arm import CONFIG, clips, floor, landmarks_valid

from movesight.coaching._core.geometry import pixel_point
from movesight.coaching._core.rules.side_view import FLOOR_EVIDENCE_GAP_MS, _observe

NAMES = {
    "arm": [
        "upper_arm_vertical_bottom",
        "upper_arm_vertical_p10",
        "descent_upper_arms",
        "ascent_upper_arms",
    ],
    "elbow": ["bottom_elbow_deg", "elbow_excursion_deg"],
    "trunk": [
        "drop_lowering",
        "drop_turning",
        "drop_rising",
        "drop_p10",
        "drop_p90",
        "hip_shoulder_rise_difference",
    ],
}


def supported(values, times, rules):
    good = [i for i, row in enumerate(values) if row is not None]
    if len(good) < rules.min_valid_samples or len(
        good
    ) < rules.min_valid_coverage * len(times):
        return None
    observed = [times[i] for i in good]
    if observed[-1] - observed[0] < rules.stable_window_ms:
        return None
    gaps = np.diff([times[0], *observed, times[-1]])
    if max(gaps) > min(FLOOR_EVIDENCE_GAP_MS, rules.max_gap_ms):
        return None
    return np.array([values[i] for i in good], dtype=float)


def per_frame(i, pose, motion, rules):
    side = floor.SIDES.index(pose.view)
    ids = [11 + side, 13 + side, 27 + side]
    limb = [pose.landmarks[j] for j in ids]
    w, h = pose.meta.width, pose.meta.height
    arm = None
    if pose.tracking_status == "tracked" and landmarks_valid(limb, rules):
        sh, el, an = [pixel_point(p, w, h) for p in limb]
        length = dist(sh, el)
        if length >= rules.min_reference_length_px and abs(sh[0] - an[0]) >= 2 * abs(
            sh[1] - an[1]
        ):
            arm = [(el[1] - sh[1]) / length, an[1] - sh[1], length]
    elbow = _observe(i, pose, motion, "pushup_range", rules)
    trunk = _observe(i, pose, motion, "pushup_trunk_control", rules)
    core = None
    if trunk.hip_drop is not None:
        sh, hip, an = [pixel_point(pose.landmarks[j], w, h) for j in trunk.joints]
        core = [trunk.hip_drop, (hip[1] - sh[1]) / dist(sh, an)]
    return arm, None if elbow.angle is None else [elbow.angle], core


def features(pairs, rules):
    result = dict.fromkeys(NAMES)
    if not pairs or len({(p.view, p.meta.width, p.meta.height) for p, _ in pairs}) != 1:
        return result
    if pairs[0][0].view not in floor.SIDES:
        return result
    phases = [
        (k, list(v))
        for k, v in groupby(range(len(pairs)), key=lambda i: pairs[i][1].phase)
    ]
    if [k for k, _ in phases] != ["lowering", "turning", "rising"]:
        return result
    times = [p.meta.t_ms for p, _ in pairs]
    if any(b <= a for a, b in pairwise(times)):
        return result
    rows = [per_frame(i, p, m, rules) for i, (p, m) in enumerate(pairs)]
    for column, name in enumerate(("arm", "elbow", "trunk")):
        phases_data = [
            supported([rows[i][column] for i in ids], [times[i] for i in ids], rules)
            for _, ids in phases
        ]
        if any(a is None for a in phases_data):
            continue
        down, turn, up = phases_data
        all_rows = np.concatenate(phases_data)
        # Retain the first half of descent and last half of ascent as endpoint observations.
        early = down[: (len(down) + 1) // 2]
        late = up[len(up) // 2 :]
        if name == "arm":
            scale = np.median(all_rows[:, 2])
            bottom = np.median(turn[:, 1])
            v = [
                np.median(turn[:, 0]),
                np.quantile(all_rows[:, 0], 0.1),
                (np.median(early[:, 1]) - bottom) / scale,
                (np.median(late[:, 1]) - bottom) / scale,
            ]
        elif name == "elbow":
            bottom = np.median(turn[:, 0])
            v = [bottom, np.quantile(all_rows[:, 0], 0.9) - bottom]
        else:
            v = [median(batch[:, 0]) for batch in phases_data] + [
                np.quantile(all_rows[:, 0], 0.1),
                np.quantile(all_rows[:, 0], 0.9),
                np.median(up[:, 1]) - np.median(early[:, 1]),
            ]
        result[name] = [round(float(x), 8) for x in v]
    return result


def examples():
    cfg = floor.load_config(CONFIG)
    records = []
    intervals = defaultdict(list)
    digest_groups = {}
    for panel, key, person, clip, frames, reps, offset in clips():
        cohort = "mmfit" if panel == "mmfit" else "mendeley"
        group = f"{cohort}/{person}"
        digest = clip.get("source_sha256") or f"{cohort}/{key}"
        if digest_groups.setdefault(digest, group) != group:
            raise ValueError("Media appears in two participant groups")
        context = floor.SetContext(
            key,
            "set",
            1,
            "pushup",
            "manual",
            "pushup_side_v1",
            floor.CHECKS,
            cfg.digest(),
            "offline",
        )
        for n, item in enumerate(reps, 1):
            first, last = item["first"], item["last"]
            if any(a <= last and first <= b for a, b in intervals[digest]):
                raise ValueError("Repeated or overlapping source interval")
            intervals[digest].append((first, last))
            detail, pairs, rep = floor.rep_inputs(
                frames, clip, first - offset, last - offset, context, cfg, n
            )
            arm, trunk = floor.evaluate_checks(pairs, rep, context, cfg.rules)
            records.append(
                {
                    "cohort": cohort,
                    "group": group,
                    "panel": panel,
                    "clip": key,
                    "first": first,
                    "last": last,
                    "source": digest,
                    "time_ms": detail["start_end_ms"],
                    "range": item["range"],
                    "trunk": item["trunk"],
                    "baseline_range": {
                        "pass": "pass",
                        "fail": "shallow",
                        "unknown": "unknown",
                    }[arm.verdict],
                    "baseline_trunk": trunk.verdict,
                    "baseline_trunk_reason": trunk.reason_code,
                    "features": features(pairs, cfg.rules),
                }
            )
    return records
