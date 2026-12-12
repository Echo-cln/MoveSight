"""Analytic motion fixtures for testing geometry, sequence and failure handling.

Points are drawn in an isotropic 1000-unit square, then put in a 1280 × 1000
frame. These are projected landmark trajectories, never teacher references.
The construction does not use the detector, its thresholds or its output.
"""
from __future__ import annotations

from copy import deepcopy
import math

from .catalog import load_action
from .demo import _arm, _base, _set, _side_other

WIDTH, HEIGHT = 1280, 1000
ALTERNATING = {"reverse_lunge", "dead_bug", "mountain_climber"}
SQUATS = {"bodyweight_squat", "goblet_squat", "barbell_back_squat"}
CALF_RAISES = {"standing_calf_raise", "single_leg_calf_raise", "seated_calf_raise"}


def _progress(action_id):
    """One known motion cycle per recording. Boundaries are defined by construction."""
    start = [0.0] * 10
    rise = [i / 16 for i in range(1, 17)]
    plateau = [1.0] * 8
    fall = [1.0 - value for value in rise]
    if action_id in ALTERNATING:
        return [start, rise, plateau, fall + start[:5], rise, plateau, fall + start]
    if action_id == "forearm_plank":
        return [start[:5] + rise, [1.0] * 42, fall + start[:5]]
    if action_id == "jumping_jack":
        return [start, rise + plateau[:3], fall, start]
    return [start, rise, plateau, fall, start]


def _hands(points):
    for side in (0, 1):
        wrist = points[15 + side]
        for digit in (17, 19, 21):
            _set(points, digit + side, wrist["x"] + (digit - 19) * .003, wrist["y"] + .02)


def _sit(points):
    _set(points, 11, .63, .31)
    _set(points, 23, .63, .58)
    _set(points, 25, .44, .58)
    _set(points, 27, .44, .80)
    _set(points, 29, .47, .83)
    _set(points, 31, .37, .83)


def _draw_press(points, action_id, q):
    """Two projected arm segments move in opposite directions about the elbow."""
    bench = action_id == "flat_dumbbell_bench_press"
    if action_id == "machine_chest_press":
        for side in (0, 1):
            sign = 2 * side - 1
            x, y = points[11 + side]["x"], points[11 + side]["y"]
            _set(points, 13 + side, x + sign * .13, y + .14 * (1 - q))
            _set(points, 15 + side, x + sign * (.09 + .17 * q), y - .02)
        return
    if bench:
        for side in (0, 1):
            sign = 2 * side - 1
            _set(points, 11 + side, .5 + sign * .08, .48)
            _set(points, 23 + side, .55 + sign * .05, .69)
        q = 1 - q
    for side in (0, 1):
        sign = 2 * side - 1
        x, y = points[11 + side]["x"], points[11 + side]["y"]
        _set(points, 13 + side, x + sign * (.14 - .11 * q), y + .05 - .18 * q)
        _set(points, 15 + side, x + sign * (.12 - .07 * q), y - .09 - .18 * q)


def _draw_arms(points, action_id, q):
    if action_id in {"dumbbell_shoulder_press", "machine_shoulder_press",
                     "flat_dumbbell_bench_press", "machine_chest_press"}:
        _draw_press(points, action_id, q)
    elif action_id in {"low_cable_curl", "dumbbell_curl", "dumbbell_hammer_curl",
                       "cable_triceps_pushdown"}:
        rotation = 125 * q
        if action_id == "cable_triceps_pushdown":
            rotation = 105 * (1 - q)
        for side in (0, 1):
            x = points[11 + side]["x"]
            _set(points, 13 + side, x, .49)
            _set(points, 15 + side, x + (2 * side - 1) * .14 * math.sin(math.radians(rotation)),
                 .49 + .14 * math.cos(math.radians(rotation)))
    elif action_id in {"dumbbell_wrist_curl", "dumbbell_wrist_extension"}:
        _set(points, 13, .40, .49)
        _set(points, 15, .25, .49)
        # Both variants lower the index projection. Pose33 cannot infer palm orientation.
        theta = math.radians(52 * q)
        _set(points, 19, .25 - .055 * math.cos(theta), .49 + .055 * math.sin(theta))
    elif action_id == "dumbbell_overhead_triceps_extension":
        _set(points, 13, .40, .21)
        _set(points, 15, .51 - .10 * q, .29 - .22 * q)
    elif action_id == "single_arm_dumbbell_row":
        _set(points, 11, .36, .38)
        _set(points, 23, .62, .45)
        _set(points, 25, .64, .67)
        _set(points, 13, .36 + .15 * q, .53 - .16 * q)
        _set(points, 15, .36 + .13 * q, .68 - .16 * q)
    elif action_id == "seated_cable_row":
        _sit(points)
        _set(points, 13, .48 + .20 * q, .34 + .10 * q)
        _set(points, 15, .33 + .20 * q, .38 + .08 * q)
    elif action_id == "machine_chest_fly":
        for side in (0, 1):
            sign = 2 * side - 1
            _set(points, 13 + side, .5 + sign * (.23 - .15 * q), .37)
            _set(points, 15 + side, .5 + sign * (.36 - .33 * q), .35)
    elif action_id == "cable_face_pull":
        for side in (0, 1):
            sign = 2 * side - 1
            _set(points, 13 + side, .5 + sign * .23, .34)
            _set(points, 15 + side, .5 + sign * (.36 - .29 * q), .33 - .12 * q)
    elif action_id in {"lat_pulldown", "assisted_pull_up"}:
        pull_up = action_id == "assisted_pull_up"
        for side in (0, 1):
            sign = 2 * side - 1
            if pull_up:
                for idx in (11, 23, 25, 27, 29, 31):
                    points[idx + side]["y"] -= .16 * q
                for idx in range(11):
                    points[idx]["y"] -= .08 * q
            _set(points, 13 + side, .5 + sign * (.14 + .10 * q), .22 + (.07 if pull_up else .21) * q)
            _set(points, 15 + side, .5 + sign * .18, .09 if pull_up else .09 + .23 * q)
    else:
        raise ValueError(f"No analytic motion defined for {action_id}")


def _draw_legs(points, action_id, q):
    if action_id in SQUATS:
        _set(points, 27, .45, .88)
        _set(points, 25, .45 - .10 * q, .65 + .05 * q)
        _set(points, 23, .45 + .13 * q, .43 + .26 * q)
        _set(points, 11, .45 + .07 * q, .20 + .27 * q)
        _set(points, 13, .36 + .07 * q, .38 + .18 * q)
        _set(points, 15, .28 + .07 * q, .48 + .10 * q)
        if action_id != "bodyweight_squat":
            shoulder = points[11]
            grip_height = .07 if action_id == "goblet_squat" else -.015
            _set(points, 15, shoulder["x"] - .04, shoulder["y"] + grip_height)
        _set(points, 29, .49, .89)
        _set(points, 31, .37, .89)
    elif action_id in {"barbell_deadlift", "dumbbell_romanian_deadlift"}:
        floor_start = action_id == "barbell_deadlift"
        hinge = 1 - q if floor_start else q
        _set(points, 11, .5 - .11 * hinge, .24 + (.32 if floor_start else .20) * hinge)
        _set(points, 23, .5 + .13 * hinge, .48 + (.16 if floor_start else .035) * hinge)
        _set(points, 25, .5 - (.08 if floor_start else .025) * hinge, .68)
        _set(points, 27, .5, .88)
        shoulder = points[11]
        _set(points, 13, shoulder["x"], shoulder["y"] + .14)
        _set(points, 15, shoulder["x"], shoulder["y"] + .28)
    elif action_id == "glute_bridge":
        _set(points, 11, .24, .74)
        _set(points, 23, .48, .74 - .14 * q)
        _set(points, 25, .67, .49)
        _set(points, 27, .74, .74)
    elif action_id in CALF_RAISES:
        if action_id == "seated_calf_raise":
            _sit(points)
            points[25]["y"] -= .03 * q
        else:
            for i in (11, 13, 15, 23, 25):
                points[i]["y"] -= .075 * q
        ankle = points[27]
        heel_y = ankle["y"] + .025
        _set(points, 31, ankle["x"] - .09, heel_y)
        _set(points, 29, ankle["x"] + .02, heel_y - .085 * q)
        ankle["y"] -= .065 * q
    elif action_id in {"seated_leg_curl", "seated_leg_extension", "seated_leg_press"}:
        _sit(points)
        extension = q if action_id == "seated_leg_extension" else 1 - q
        tilt = math.radians(47 * q if action_id == "seated_leg_press" else 0)
        kx, ky = .63 - .19 * math.cos(tilt), .58 - .19 * math.sin(tilt)
        _set(points, 25, kx, ky)
        theta = tilt + math.radians(5 + 86 * extension)
        _set(points, 27, kx - .20 * math.sin(theta), ky + .20 * math.cos(theta))
        _set(points, 31, points[27]["x"] - .07, points[27]["y"] - .04)
    else:
        spread = q if action_id == "seated_hip_abduction" else 1 - q
        for side in (0, 1):
            x = .5 + (2 * side - 1) * (.06 + .17 * spread)
            _set(points, 25 + side, x, .66)
            _set(points, 27 + side, x, .86)


def _draw_core(points, action_id, q):
    if action_id == "machine_crunch":
        _sit(points)
        _set(points, 11, .63 - .16 * q, .31 + .15 * q)
        _set(points, 13, .49 - .08 * q, .39 + .13 * q)
        _set(points, 15, .57 - .14 * q, .29 + .15 * q)
    elif action_id == "reverse_crunch":
        _set(points, 11, .23, .68)
        _set(points, 23, .5 - .045 * q, .68 - .105 * q)
        _set(points, 25, .50 - .15 * q, .48 - .08 * q)
        _set(points, 27, .70 - .18 * q, .48 - .18 * q)
    elif action_id == "supine_crunch":
        _set(points, 11, .23 + .06 * q, .70 - .15 * q)
        _set(points, 23, .50, .70)
        _set(points, 25, .65, .51)
        _set(points, 27, .79, .71)
    elif action_id == "forearm_plank":
        _set(points, 11, .25, .46)
        _set(points, 13, .25, .62)
        _set(points, 15, .13, .62)
        _set(points, 23, .54, .5035 + .116 * (1 - q))
        _set(points, 25, .71, .53 + .09 * (1 - q))
        _set(points, 27, .85, .55)
    else:
        incline = action_id == "incline_push_up"
        shift = .15 if incline else 0
        y = .45 + .18 * q - shift
        _set(points, 11, .28, y)
        _set(points, 13, .265 + .12 * q, .595 + .05 * q - shift)
        _set(points, 15, .25, .74 - shift)
        foot_y = .73 if incline else .55
        _set(points, 23, .565, (y + foot_y) / 2)
        _set(points, 25, .72, .25 * y + .75 * foot_y)
        _set(points, 27, .85, foot_y)


def _draw_alternating(points, action_id, side, q):
    for i in (0, 1):
        active = q if side == i else 0.0
        offset = i * .06
        if action_id == "reverse_lunge":
            # Both knees flex but only the stepping foot travels back.
            x = .38 + offset
            _set(points, 11 + i, x, .22 + .15 * q)
            _set(points, 23 + i, x, .47 + .15 * q)
            _set(points, 25 + i, x - .12 * q + .23 * active, .67 + .12 * active)
            _set(points, 27 + i, x + .30 * active, .88)
        elif action_id == "mountain_climber":
            _set(points, 11 + i, .23 + offset, .39)
            _set(points, 13 + i, .23 + offset, .53)
            _set(points, 15 + i, .23 + offset, .69)
            _set(points, 23 + i, .51 + offset, .48)
            _set(points, 25 + i, .68 + offset - .32 * active, .54 + .10 * active)
            _set(points, 27 + i, .84 + offset - .28 * active, .59 + .09 * active)
        else:
            # Left arm + right leg, then right arm + left leg.
            opposite = q if side != i else 0.0
            _set(points, 11 + i, .30 + offset, .66)
            _set(points, 23 + i, .55 + offset, .66)
            theta = math.radians(80 * active)
            for idx, length in ((13, .13), (15, .26)):
                _set(points, idx + i, .30 + offset - length * math.sin(theta), .66 - length * math.cos(theta))
            _set(points, 25 + i, .55 + offset + .17 * opposite, .48 + .115 * opposite)
            _set(points, 27 + i, .74 + offset + .14 * opposite, .48 + .105 * opposite)


def _draw(action_id, phase_index, progress, deviation):
    p = _base()
    q = progress * (.55 if deviation else 1.0)
    if action_id in ALTERNATING:
        _draw_alternating(p, action_id, int(phase_index >= 4), q)
    elif action_id in {"jumping_jack", "dumbbell_lateral_raise"}:
        max_rotation = math.pi * (.92 if action_id == "jumping_jack" else .5)
        _arm(p, True, max_rotation * progress)
        _arm(p, False, max_rotation * q)
        if action_id == "jumping_jack":
            for i in (0, 1):
                p[27 + i]["x"] += (2 * i - 1) * .17 * progress
                p[25 + i]["x"] += (2 * i - 1) * .08 * progress
    elif action_id in SQUATS | CALF_RAISES | {
        "barbell_deadlift", "dumbbell_romanian_deadlift", "glute_bridge", "seated_leg_press",
        "seated_leg_extension", "seated_leg_curl", "seated_hip_abduction", "seated_hip_adduction",
    }:
        _draw_legs(p, action_id, q)
    elif action_id in {"standard_push_up", "incline_push_up", "forearm_plank",
                       "supine_crunch", "reverse_crunch", "machine_crunch"}:
        _draw_core(p, action_id, q)
    else:
        _draw_arms(p, action_id, q)
    return p


def make_trace(action_id, *, deviation=False):
    """A labelled cycle with a deliberately reduced target excursion when requested."""
    action = load_action(action_id)
    view = action["camera"]["primary"]
    trace = {
        "schema_version": "1.0", "action_id": action_id, "variant_id": action["variant_id"],
        "view": view, "visible_side": action["camera"].get("required_visible_side", "both"),
        "facing": {"side": "left", "rear_oblique": "rear"}.get(view, "front"),
        "width": WIDTH, "height": HEIGHT,
        "source": {"kind": "synthetic", "generator": "movesight.handoff.fixtures42.make_trace",
                   "deviation": deviation, "description": "Analytic test poses only, no human performance labels."},
        "reference_approval": "synthetic_test_only_not_teacher_approved", "frames": [], "phases": [],
    }
    progressions = _progress(action_id)
    for phase_idx, (phase, values) in enumerate(zip(action["phases"], progressions, strict=True)):
        start = len(trace["frames"])
        for q in values:
            points = _draw(action_id, phase_idx, q, deviation)
            index_tip = points[19].copy()
            if view == "side":
                _side_other(points)
                if action_id == "single_leg_calf_raise":
                    for i in (28, 30, 32):
                        points[i]["y"] -= .12
            else:
                _hands(points)
            if action_id in {"dumbbell_wrist_curl", "dumbbell_wrist_extension"}:
                points[19] = index_tip
            for point in points:
                point["x"] = .5 + (point["x"] - .5) * HEIGHT / WIDTH
            frame_id = len(trace["frames"])
            trace["frames"].append({"frame_id": frame_id, "t_ms": frame_id * 40, "landmarks": points})
        trace["phases"].append({"id": phase["id"], "start_frame": start, "end_frame": len(trace["frames"]) - 1})
    return trace


def occlude_target(action, trace):
    """Remove one necessary landmark from an interior frame of the working phase."""
    result = deepcopy(trace)
    target = 1 if action["action_id"] in {"forearm_plank", "jumping_jack"} else 2
    phase = result["phases"][target]
    metric = next(m for m in action["metrics"] if "*" in m["phases"] or phase["id"] in m["phases"])
    frames = [f for f in result["frames"] if phase["start_frame"] <= f["frame_id"] <= phase["end_frame"]]
    frame = frames[len(frames) // 2]
    index = metric["points"][-1]
    frame["landmarks"][index] = None
    result["source"].update(occluded_point=index, occluded_frame=frame["frame_id"])
    return result
