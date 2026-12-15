"""Analytic projected poses test the new measurements, not exercise accuracy."""
from copy import deepcopy
from importlib import import_module
from math import cos, sin
import json
import unittest

from movesight.handoff.catalog import list_actions, load_action
from movesight.handoff.demo import make_trace
from movesight.handoff.pipeline import compare
from movesight.handoff.special import Check, evaluate


def _find(report, key):
    return next(r for r in report["extension_findings"] if r["check_id"] == key)


def _probe(action):
    """One smooth non-collinear signal per point. No biomechanics assumed."""
    frames, phases = [], []
    for stage in action["phases"]:
        start = len(frames) * 2
        for i in range(12):
            landmarks = []
            for j in range(33):
                phase = 0.7 * j + i * 0.03 * ((j % 7) - 3)
                landmarks.append(dict(x=0.5 + 0.3 * cos(phase), y=0.5 + 0.3 * sin(phase),
                                      visibility=1.0))
            frames.append(dict(frame_id=len(frames) * 2, t_ms=40 * len(frames),
                               landmarks=landmarks))
        phases.append(dict(id=stage["id"], start_frame=start, end_frame=frames[-1]["frame_id"]))
    return dict(width=960, height=540, frames=frames, phases=phases)


class SpecialChecks(unittest.TestCase):
    def test_all_actions_compare_observed_signals_and_withhold_missing_evidence(self):
        for action in list_actions():
            with self.subTest(action=action["action_id"]):
                module = import_module("movesight.handoff.actions." + action["action_id"])
                trace = _probe(action)
                rows = module.additional_checks(trace, trace, {"action": action})
                json.dumps(rows, allow_nan=False)
                self.assertEqual(len({x["check_id"] for x in rows}), len(rows))
                self.assertTrue(all(x["score_weight"] == 0 for x in rows))
                observed = [r for r in rows if r["status"] == "observed"]
                self.assertTrue(observed)
                for row in observed:
                    self.assertEqual(row["signed_delta"], 0)
                    self.assertEqual(row["user_t_ms"], 20 * row["user_frame_id"])
                    self.assertEqual(row["reference_frame_id"], row["user_frame_id"])
                missing = deepcopy(trace)
                for frame in missing["frames"]:
                    frame["landmarks"] = [None] * 33
                for row in module.additional_checks(missing, trace, {"action": action}):
                    self.assertEqual(row["status"], "unknown")
                    self.assertIsNone(row["signed_delta"])
                    self.assertIsNone(row["user_value"])
                    self.assertTrue(row["reason"] and row["suggestion"])

    def test_lateral_raise_endpoint_and_unwarped_speed(self):
        action = load_action("dumbbell_lateral_raise")
        clean = make_trace(action["action_id"])
        changed = make_trace(action["action_id"], deviation=True)
        report = compare(action, changed, clean)
        gap = _find(report, "left_arm_elevation_right_arm_elevation_gap_top")
        self.assertAlmostEqual(gap["signed_delta"], 31.5)
        self.assertEqual(gap["side"], "both")
        self.assertEqual(gap["user_frame_id"], 24)
        speed = _find(report, "right_arm_elevation_speed_lower")
        self.assertAlmostEqual(speed["user_value"], 58.5 / 0.6)
        self.assertAlmostEqual(speed["reference_value"], 90 / 0.6)
        self.assertEqual(_find(report, "shrug")["status"], "unknown")

    def test_sag_sign_survives_horizontal_reflection(self):
        key = "standard_push_up"
        action = load_action(key)
        ref = make_trace(key)
        user = make_trace(key, deviation=True)
        for sign in (1, -1):
            row = _find(compare(action, user, ref), "hip_sag_peak_bottom")
            self.assertGreater(row["signed_delta"], 0.2)
            for trace in (user, ref):
                for frame in trace["frames"]:
                    for point in frame["landmarks"]:
                        point["x"] = 1 - point["x"]
            self.assertEqual(row["score_weight"], 0)

    def test_right_side_metric_uses_right_landmarks_only(self):
        action = load_action("bodyweight_squat")
        for m in action["metrics"]:
            m["points"] = [p + 1 for p in m["points"]]
            m["region"] = m["region"].replace("left_", "right_")
        ref = make_trace(action["action_id"])
        user = make_trace(action["action_id"], deviation=True)
        for frame in user["frames"]:
            frame["landmarks"][25] = None
        row = evaluate([Check("change", "knee", "bottom", "测试", "测试", baseline="stand")],
                       user, ref, action)[0]
        self.assertEqual(row["points"], [24, 26, 28])
        self.assertEqual(row["side"], "right")
        self.assertAlmostEqual(row["signed_delta"], 50.92947, places=4)

    def test_event_lag_uses_timestamps_and_rejects_gaps_and_flat_signals(self):
        action = load_action("dumbbell_shoulder_press")
        spec = Check("lag25", "left_wrist_y", "press", "测试", "测试", pair="right_wrist_y")
        trace = _probe(action)
        ref = deepcopy(trace)
        for stream in (trace, ref):
            for i, frame in enumerate(stream["frames"][12:24]):
                frame["t_ms"] = 480 + i * i * 3
                frame["landmarks"][15]["y"] = 0.3 if i >= 3 else 0.7
                event = 3 if stream is ref else 5
                frame["landmarks"][16]["y"] = 0.3 if i >= event else 0.7
        row = evaluate([spec], trace, ref, action)[0]
        self.assertEqual(row["signed_delta"], (3**2 - 5**2) * 3)
        self.assertEqual(row["user_frame_id"], 30)
        for frame in trace["frames"][17:]:
            frame["t_ms"] += 500
        self.assertEqual(evaluate([spec], trace, ref, action)[0]["reason"], "TIMELINE_GAP")
        for f in ref["frames"]:
            f["landmarks"][16]["y"] = 0.3
        self.assertEqual(evaluate([spec], ref, ref, action)[0]["reason"], "NO_STABLE_CROSSING")

    def test_return_travel_distinguishes_direction_reversal(self):
        action = load_action("seated_calf_raise")
        check = Check("turnback", "heel_lift", "return", "测试", "测试")
        ref = _probe(action)
        for f in ref["frames"]:
            for i, x, y in [(11, .4, .2), (12, .6, .2), (23, .4, .7), (24, .6, .7),
                            (29, .3, .7), (31, .4, .8)]:
                f["landmarks"][i].update(x=x, y=y)
        user = deepcopy(ref)
        user["frames"][42]["landmarks"][29]["y"] = .75
        self.assertAlmostEqual(evaluate([check], user, ref, action)[0]["signed_delta"], .1)
