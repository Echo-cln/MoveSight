"""Regression: a frontal seated thigh can project collinearly with the pelvis.

Two unequal leg excursions can preserve total knee separation. Per-side
horizontal displacement must retain that difference when the old 2-D angles
remain 180 degrees. This proves a geometric property, not clinical accuracy.
"""
from copy import deepcopy
import unittest

from movesight.handoff.catalog import load_action
from movesight.handoff.features import metric_value
from movesight.handoff.scoring import membership_score


def frontal_frame():
    points = [None] * 33
    for index, xy in {
        11: (0.4, 0.25), 12: (0.6, 0.25),
        23: (0.4, 0.5), 24: (0.6, 0.5),
        25: (0.25, 0.5), 26: (0.75, 0.5),
    }.items():
        points[index] = {"x": xy[0], "y": xy[1], "visibility": 1.0}
    return {"frame_id": 0, "t_ms": 0, "landmarks": points}


class SeatedHipProjectionTests(unittest.TestCase):
    def test_equal_total_gap_does_not_hide_unequal_leg_excursions(self):
        reference = frontal_frame()
        user = deepcopy(reference)
        # Left knee opens further while right knee opens less. The gap is equal.
        user["landmarks"][25]["x"] -= 0.05
        user["landmarks"][26]["x"] -= 0.05
        for points in ([24, 23, 25], [23, 24, 26]):
            old_proxy = {"kind": "angle", "points": points}
            self.assertAlmostEqual(metric_value(old_proxy, user, 1000, 1000),
                                   metric_value(old_proxy, reference, 1000, 1000))
        for action_id, left_id, right_id, gap_id in (
            ("seated_hip_abduction", "left_open", "right_open", "knee_spread"),
            ("seated_hip_adduction", "left_adduction", "right_adduction", "knee_gap"),
        ):
            with self.subTest(action=action_id):
                config = load_action(action_id)
                metrics = {m["id"]: m for m in config["metrics"]}
                gap = metrics[gap_id]
                self.assertAlmostEqual(metric_value(gap, user, 1000, 1000),
                                       metric_value(gap, reference, 1000, 1000))
                for metric_id in (left_id, right_id):
                    metric = metrics[metric_id]
                    delta = (metric_value(metric, user, 1000, 1000)
                             - metric_value(metric, reference, 1000, 1000))
                    self.assertAlmostEqual(delta, -0.2)
                    self.assertLess(membership_score(delta, metric["tolerance"],
                                                     metric["bad_delta"]), 100)


if __name__ == "__main__":
    unittest.main()
