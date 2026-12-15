"""Temporal acceptance: phase labels are withheld before every detection."""
from copy import deepcopy
import unittest

from movesight.handoff.catalog import list_actions, load_action
from movesight.handoff.fixtures42 import make_trace, occlude_target
from movesight.handoff.stages import detect_stages
from movesight.handoff.trace import validate_trace


def detect(trace):
    return detect_stages(load_action(trace["action_id"]), dict(trace, phases=[]))


def concatenate(trace, *clips):
    frames = []
    for clip in clips:
        for frame in clip:
            i = len(frames)
            frames.append(dict(frame, frame_id=3 * i + 7, t_ms=40 * i + 17))
    return dict(trace, phases=[], frames=frames)


class StageTests(unittest.TestCase):
    def test_independent_geometry_has_one_round_trip_and_disjoint_repeats(self):
        for action in list_actions():
            aid = action["action_id"]
            with self.subTest(action=aid):
                trace = make_trace(aid)
                expected = trace["phases"]
                raw = dict(trace, phases=[])
                result = detect_stages(action, raw)
                self.assertEqual(len(result["cycles"]), 1, result)
                phases = result["cycles"][0]["phases"]
                self.assertEqual([p["id"] for p in phases], [p["id"] for p in expected])
                for phase, label in zip(phases, expected):
                    for key in ("start_frame", "end_frame"):
                        self.assertLessEqual(abs(phase[key] - label[key]), 6)
                self.assertEqual(raw["phases"], [])
                frames = trace["frames"]
                repeated = concatenate(trace, frames, frames)
                repeated_result = detect_stages(action, repeated)
                self.assertEqual(len(repeated_result["cycles"]), 2, repeated_result)
                first, second = repeated_result["cycles"]
                self.assertLess(first["end_frame"], second["start_frame"])
                for cycle in (first, second):
                    validate_trace(dict(repeated, phases=cycle["phases"]))
                    for phase in cycle["phases"]:
                        index = (phase["start_frame"] - 7) // 3
                        self.assertEqual(phase["start_t_ms"], 40 * index + 17)

    def test_half_reps_missing_landmarks_and_static_clips_do_not_count(self):
        for action in list_actions():
            aid = action["action_id"]
            with self.subTest(action=aid):
                trace = make_trace(aid)
                frames = trace["frames"]
                self.assertFalse(detect(concatenate(trace, frames[:len(frames) // 2]))["cycles"])
                self.assertFalse(detect(concatenate(trace, [frames[0]] * 50))["cycles"])
                missing = detect(occlude_target(action, trace))
                self.assertFalse(missing["cycles"])
                self.assertIn("MISSING_MOTION_EVIDENCE", missing["reason_codes"])

    def test_dropped_frames_split_events_and_later_complete_cycle_survives(self):
        trace = make_trace("standard_push_up")
        frames = trace["frames"]
        trace = concatenate(trace, frames, frames)
        for frame in trace["frames"][27:]:
            frame["t_ms"] += 1200
        result = detect(trace)
        self.assertIn("TIMESTAMP_GAP", result["reason_codes"])
        self.assertEqual(len(result["cycles"]), 1)
        self.assertGreater(result["cycles"][0]["start_frame"], trace["frames"][27]["frame_id"])

    def test_cannot_convert_a_double_left_into_a_left_right_group(self):
        for aid in ("dead_bug", "reverse_lunge", "mountain_climber"):
            with self.subTest(action=aid):
                trace = make_trace(aid)
                half = trace["frames"][:trace["phases"][4]["start_frame"]]
                result = detect(concatenate(trace, half, half))
                self.assertFalse(result["cycles"])
                self.assertIn("REPEATED_SAME_SIDE", result["reason_codes"])

    def test_side_and_variant_are_not_inferred_from_facing(self):
        t = make_trace("bodyweight_squat")
        for key, value, reason in [
            ("variant_id", "different_target", "VARIANT_MISMATCH"),
            ("view", "front", "VIEW_NOT_SUPPORTED"),
            ("visible_side", "right", "VISIBLE_SIDE_NOT_SUPPORTED")
        ]:
            with self.subTest(field=key):
                result = detect(dict(t, **{key:value}))
                self.assertIn(reason, result["reason_codes"])
                self.assertFalse(result["cycles"])

    def test_plank_requires_transitions_and_measures_only_the_hold(self):
        trace = make_trace("forearm_plank")
        cycle = detect(trace)["cycles"][0]
        hold = cycle["phases"][1]
        self.assertEqual(cycle["evidence"]["hold_ms"], hold["end_t_ms"] - hold["start_t_ms"])
        self.assertLess(cycle["evidence"]["hold_ms"], cycle["end_t_ms"] - cycle["start_t_ms"])
        self.assertFalse(detect(concatenate(trace, trace["frames"][21:63]))["cycles"])
        fast = deepcopy(trace)
        for f in fast["frames"]:
            f["t_ms"] *= .28
        self.assertIn("HOLD_TOO_SHORT", detect(fast)["reason_codes"])

    def test_arm_only_jump_and_unilateral_raise_are_rejected(self):
        trace = make_trace("jumping_jack")
        for frame in trace["frames"]:
            for idx in (27, 28):
                frame["landmarks"][idx] = trace["frames"][0]["landmarks"][idx]
        result = detect(trace)
        self.assertFalse(result["cycles"])
        self.assertIn("ARMS_OR_FEET_INCOMPLETE", result["reason_codes"])
        trace = make_trace("dumbbell_lateral_raise")
        for frame in trace["frames"]:
            frame["landmarks"][14] = trace["frames"][0]["landmarks"][14]
        self.assertIn("BILATERAL_MOTION_INCOMPLETE", detect(trace)["reason_codes"])


if __name__ == "__main__":
    unittest.main()
