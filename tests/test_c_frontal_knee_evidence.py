"""Verify signed timing, source budgets and frame matching without retrieving any media."""

import hashlib
import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from fetch_c_fms_four_frontal import COLOR, PEOPLE, PLAN, Ranges
from fetch_c_fms_keyframes import net_bytes
from study_c_frontal_knee_alignment import RULES, signed_runs
from study_c_frontal_stance_geometry import stance_inputs
from study_c_side_pushups import load_config

EVIDENCE = ROOT / "docs/C/evidence/effectiveness"


def read(name):
    return json.loads((EVIDENCE / (name + ".json")).read_bytes())


class FrontalKneeEvidence(unittest.TestCase):
    def test_direction_changes_and_missing_frames_end_support(self):
        rules = load_config(RULES).rules
        t = np.rint(np.arange(8) * 1000 / 30).astype(int)
        self.assertFalse(signed_runs(np.array([16, -16] * 4), t, rules))
        d = np.full(8, 16.0)
        d[3] = np.nan
        self.assertEqual(
            signed_runs(d, t, rules), [{"ms": [133, 233, 233], "more_flexed": "right"}]
        )
        self.assertEqual(signed_runs(-d, t, rules)[0]["more_flexed"], "left")

    def test_signed_stance_inputs_ignore_translation_and_reverse_with_anatomical_swap(
        self,
    ):
        # Nondegenerate frontal pose in pixels with a mildly rolled camera.
        xy = np.repeat(
            np.array(
                [
                    [
                        [160, 70],
                        [110, 75],
                        [167, 114],
                        [102, 128],
                        [170, 171],
                        [100, 175],
                    ]
                ],
                float,
            ),
            12,
            axis=0,
        )
        valid = np.ones((12, 6), bool)
        f = stance_inputs(xy, valid)
        self.assertTrue(np.isfinite(f).all())
        np.testing.assert_allclose(
            stance_inputs(2 * xy + [30, 20], valid), f, atol=1e-12
        )
        np.testing.assert_allclose(
            stance_inputs(xy[:, [1, 0, 3, 2, 5, 4]], valid), -f, atol=1e-12
        )

    def test_clock_budget_excludes_overlaps_and_rejects_unauthorized_growth(self):
        with TemporaryDirectory() as temp:
            cache = Path(temp)
            r = Ranges(cache)
            i = COLOR["s37"]
            with patch("fetch_c_fms_four_frontal.obtain") as fetch:

                def acquire(path, file_id, size, coords):
                    a, b = coords
                    payload = bytes(range(a, b + 1))
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(payload)
                    return payload

                fetch.side_effect = acquire
                r.cap = 8
                self.assertEqual(r.take(i, 1, 5), bytes(range(1, 6)))
                self.assertEqual(r.take(i, 3, 8), bytes(range(3, 9)))
                self.assertEqual(r.increment(), 8)
                self.assertRaises(ValueError, r.take, i, 1, 9)
                self.assertEqual(fetch.call_count, 2)

    def test_four_person_ledger_matches_actual_inclusive_source_intervals(self):
        budget = json.loads(PLAN.read_bytes())
        image = read("fms_four_images")
        native = read("fms_four_native")
        capture = read("fms_four_poses")
        ledger = image["range_ledger"]
        amount = sum(net_bytes(r["range"] for r in group) for group in ledger.values())
        self.assertEqual(amount, image["new_source_bytes"])
        self.assertEqual(
            amount + budget["prior_distinct_bytes"], image["all_studies_bytes"]
        )
        self.assertLessEqual(
            image["all_studies_bytes"], budget["total_source_byte_limit"]
        )
        self.assertEqual(
            image["plan_sha256"], hashlib.sha256(PLAN.read_bytes()).hexdigest()
        )
        ids = {r["person"]: r["front_ids"] for r in native["people"]}
        self.assertEqual(set(ids), set(PEOPLE))
        rgb = {(r["person"], r["ordinal"]): r for r in image["selected"]}
        detections = {(r["person"], r["ordinal"]): r for r in capture["rows"]}
        self.assertEqual(len(rgb), len(image["selected"]))
        self.assertEqual(set(rgb), set(detections))
        self.assertEqual(len(rgb), 249)
        for (p, j), r in rgb.items():
            self.assertEqual(COLOR[p], r["archive"])
            self.assertEqual(ids[p][j - 1], r["original_frame"])
            self.assertEqual(detections[p, j]["front_frame"], r["original_frame"])
        self.assertEqual(sum(r["matched_frames"] for r in native["people"]), 268)
        for r in native["people"]:
            observed = {v["front_id"] for v in r["rows"] if v["front_id"] is not None}
            self.assertEqual(len(observed), r["matched_frames"])
            for w in r["tested_side_windows"]:
                self.assertTrue(
                    all((r["person"], j) in rgb for j in w["front_ordinals"])
                )

    def test_disputed_cases_cannot_create_a_measured_positive_or_negative(self):
        panel = read("fms_four_rgb")
        self.assertTrue(all(r["side_band"] != r["front_band"] for r in panel["rows"]))
        for m in panel["metrics"]["both_device_known"].values():
            self.assertEqual((m["known_reference"], m["unknown_reference"]), (0, 4))
            self.assertIsNone(m["macro_f1"])
        old = read("frontal_knee_alignment")["rgb"]["methods"]["image_legs"]
        self.assertEqual(
            (
                old["localized_error_reps"],
                old["same_side_overlap_reps"],
                old["sustained_same_side_reps"],
            ),
            (4, 0, 0),
        )
        self.assertEqual(
            (
                old["total_active_optical_frames_on_reference_errors"],
                old["opposite_side_frames_on_detected_errors"],
            ),
            (80, 30),
        )
        joined = read("frontal_stance_geometry")["joined_optical_windows"]
        self.assertEqual(sum(len(r["repetitions"]) for r in joined), 8)
        self.assertEqual(len(joined), 6)


if __name__ == "__main__":
    unittest.main()
