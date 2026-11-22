"""Keep native-frame pairing, causal histories and fit/test identities in the real-data studies."""

import hashlib
import json
import sys
import unittest
from importlib.util import find_spec
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
DATA = ROOT / "docs/C/evidence/effectiveness"


def read(name):
    return json.loads((DATA / name).read_text(encoding="utf8"))


class CameraReferenceTests(unittest.TestCase):
    def test_archived_fallbacks_cover_the_same_held_people_and_unknowns(self):
        old = read("floor_relative_depth_results.json")
        for fn, key in (
            ("floor_matched_depth.json", "dynamic"),
            ("penn_calibration_transfer.json", "added_to_single"),
        ):
            obj = read(fn)
            self.assertEqual(
                obj["prior_sha256"],
                hashlib.sha256(
                    (DATA / "floor_relative_depth_results.json").read_bytes()
                ).hexdigest(),
            )
            for panel, rows in obj["rows"].items():
                ref = {(r["clip"], *r["frames"]): r for r in old["rows"][panel]}
                for r in rows:
                    previous = ref.pop((r["clip"], *r["frames"]))
                    self.assertEqual(
                        (r["label"], r["person"]),
                        (previous["label"], previous["person"]),
                    )
                    self.assertEqual(
                        r["single"], previous["xyz"]["decisions"]["add/0.80"]
                    )
                    self.assertIn(r[key], (r["single"], "fail"))
                    if panel == "mendeley":
                        donors = obj["folds"][r["person"]]
                        members = (
                            set().union(*donors.values())
                            if isinstance(donors, dict)
                            else set(donors)
                        )
                        self.assertNotIn(r["person"], members)
                self.assertFalse(ref)

    def test_previous_squats_end_before_test_in_the_same_recording(self):
        d = read("knee_previous_repetitions.json")
        known = {(r["person"], r["recording_key"], *r["frames"]) for r in d["rows"]}
        for r in d["rows"]:
            before = r["frames"][0]
            for a, b in r["camera_history"]:
                self.assertIn((r["person"], r["recording_key"], a, b), known)
                self.assertLess(b, before)
                self.assertLessEqual(r["frames"][0] - b, 900)
                before = a
            if r["history_frames"] == 0:
                for classifier in ("linear", "fourier"):
                    self.assertEqual(
                        r["methods"]["baseline/" + classifier],
                        r["methods"]["history/" + classifier],
                    )
            for field in d["folds"][r["person"]].values():
                for g in field.values():
                    self.assertNotIn(r["person"], g["people"])

    def test_penn_sparse_sources_and_localization_are_disjoint_by_movie(self):
        roster = read("penn_roster.json")
        src = read("penn_calibration_sources.json")
        clips = src["members"]
        self.assertFalse(set(clips) & set(roster["selected"]))
        self.assertEqual(
            set(clips),
            {
                k
                for k, v in roster["index"].items()
                if k not in roster["selected"]
                and v["view"] in ("left", "right")
                and v["action"].lower().replace("_", "") in ("pushup", "pushups")
                and v["train"] == -1
            },
        )
        self.assertEqual(
            src["additional_unique_source_bytes"],
            sum(f["bytes"] for v in clips.values() for f in v["frames"]),
        )
        local = read("penn_calibration_transfer.json")["localization"]
        self.assertEqual(
            local["tables"]["all"]["paired_limb_frames"], len(local["rows"])
        )
        self.assertEqual(
            len({(r["clip"], r["frame"], r["side"]) for r in local["rows"]}),
            len(local["rows"]),
        )

    def test_dense_images_not_charged_twice_and_missing_fps_remains_explicit(self):
        sparse = read("penn_calibration_sources.json")["members"]
        dense = read("penn_episode_sources.json")
        count = 0
        for k, r in dense["members"].items():
            original = {f["frame"]: f["sha256"] for f in sparse[k]["frames"]}
            for f in r["frames"]:
                if f["frame"] in original:
                    self.assertEqual(original.pop(f["frame"]), f["sha256"])
                else:
                    count += f["bytes"]
            self.assertFalse(original)
        self.assertEqual(count, dense["additional_unique_source_bytes"])
        review = read("penn_episode_review.json")
        actual = read("penn_episode_results.json")
        self.assertIsNone(actual["native_rate"])
        self.assertEqual(
            {
                (k, r["first"], r["last"])
                for k, c in review["clips"].items()
                for r in c["reps"]
            },
            {(r["clip"], *r["frames"]) for r in actual["rows"]},
        )
        for r in actual["rows"]:
            self.assertEqual(set(r["assumed_rates"]), {"24", "25", "30"})
        public = read("scoreboard.json")["supplementary"]["additional_source_budget"]
        self.assertEqual(
            sum(public["breakdown"].values()), public["unique_source_bytes"]
        )
        self.assertEqual(
            public["limit_bytes"],
            public["unique_source_bytes"] + public["remaining_bytes"],
        )

    @unittest.skipUnless(find_spec("numpy"), "NumPy is required for pose geometry")
    def test_interpolation_keeps_phase_and_gap_and_motion_direction(self):
        import numpy as np
        from study_c_floor_matched_depth import support_coordinates
        from study_c_knee_previous_repetitions import at_phases, reflect_history

        base = np.tile(np.arange(5.0)[:, None], (1, 50))
        h = {
            "x": base,
            "phase": np.array([0, 0.8, 1.2, 1.5, 2.0]),
            "time": np.array([0, 60, 90, 210, 300]),
        }
        out = at_phases(h, np.array([0.4, 1.0, 1.4, 1.5, 2.1]))
        self.assertAlmostEqual(out[0, 0], 0.5)
        self.assertTrue(np.isnan(out[[1, 2, 4]]).all())
        self.assertEqual(out[3, 0], 3)
        x = np.arange(70.0)[None, :]
        np.testing.assert_equal(x, reflect_history(reflect_history(x)))
        body = np.array([[0, 120, 0], [0, 20, 0], [100, 47, 0], [200, 120, 0]], float)
        self.assertTrue(
            np.allclose(
                support_coordinates(body), support_coordinates(body * [-1, 1, -1])
            )
        )
