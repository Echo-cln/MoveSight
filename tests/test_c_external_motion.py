"""Check bounded reads, native timing, and separation of held participants."""

import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from confirm_c_external_squat import select_people
from fetch_c_external_motion import CHUNK, CachedRanges, prefix
from fetch_c_penn_floor import side_tests
from fetch_c_qevd_windows import windows
from study_c_expanded_camera_knees import stance_relative, window_support
from study_c_expanded_knee_upper_body import contextual, reflect_extended
from study_c_floor_bilateral_depth import bilateral
from study_c_floor_causal_posture import continuity, corroborate
from study_c_floor_relative_depth import aggregate, geometry
from study_c_frontal_knee_alignment import RULES
from study_c_projected_knee_motion import at_camera_rate, project
from study_c_side_pushups import load_config, read
from study_c_signed_knee_state import reflect


class ExternalMotionTests(unittest.TestCase):
    def test_range_is_exact_replayable_and_limited_across_source_archives(self):
        class Response(io.BytesIO):
            status = 206
            headers = {"Content-Range": f"bytes 0-{CHUNK - 1}/{CHUNK + 4}"}

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "ranges"
            stream = CachedRanges(
                ["https://example.invalid/a"], CHUNK + 4, root / "a", CHUNK
            )
            with patch(
                "fetch_c_external_motion.urlopen", return_value=Response(b"a" * CHUNK)
            ) as fetch:
                stream.seek(CHUNK - 3)
                self.assertEqual(stream.read(3), b"aaa")
                stream.seek(10)
                self.assertEqual(stream.read(1), b"a")
                self.assertEqual(fetch.call_count, 1)
                stream.seek(CHUNK)
                with self.assertRaisesRegex(ValueError, "budget"):
                    stream.read(4)
            clone = CachedRanges([], CHUNK + 4, root / "a", CHUNK)
            self.assertEqual(clone.read(2), b"aa")
            self.assertEqual(clone.added, 0)
            sibling = CachedRanges([], CHUNK + 4, root / "b", CHUNK)
            with self.assertRaisesRegex(ValueError, "budget"):
                sibling.read(1)
            with self.assertRaises(ValueError):
                stream.seek(0, 99)

    def test_trc_metadata_and_zero_based_phone_have_distinct_prefixes(self):
        headers = [
            b"PathFileType",
            b"DataRate",
            b"120 120 14400 39 m",
            b"Frame# Time LASI",
            b"X1 Y1 Z1",
        ]
        optical = prefix(
            iter(headers + [f"{i}\t0.0\t0.2".encode() for i in range(1, 123)]), True, 1
        )
        self.assertEqual(optical.splitlines()[-1], b"120\t0.0\t0.2")
        camera = prefix(
            iter([b"frame,keypoint"] + [f"{i},0".encode() for i in range(35)]), False, 1
        )
        self.assertEqual(camera.splitlines()[-1], b"29,0")

    def test_relative_features_do_not_invent_anatomical_side_or_fill_missing_stance(
        self,
    ):
        x = np.random.default_rng(17).normal(size=(32, 50))
        rel = stance_relative(x)
        np.testing.assert_allclose(stance_relative(reflect(x)), reflect(rel))
        np.testing.assert_array_equal(rel[:, 20:], x[:, 20:])
        np.testing.assert_allclose(rel[:, 10:20], rel[:, :10] * rel[:, 40:])
        x[:4, :10] = np.nan
        self.assertTrue(np.isnan(stance_relative(x)).all())

    def test_reviewed_history_requires_same_observer_and_completed_nearby_frames(self):
        xy = np.array([[0.0, 0.0], [5.0, 0.0], [10.0, 0.0]])
        a = dict(
            clip="one",
            person="p",
            side=0,
            size=(20, 20),
            roi=(0, 0, 20, 20),
            frames=[0, 10],
            times=[0, 400],
            xy=[xy, xy],
        )
        b = {**a, "frames": [11, 22], "times": [490, 910]}
        self.assertEqual(continuity(a, b, 100), "linked")
        self.assertEqual(
            continuity(a, {**b, "person": "other"}, 100), "view_or_context"
        )
        self.assertEqual(continuity(a, {**b, "times": [501, 920]}, 100), "time_gap")
        self.assertEqual(continuity(a, {**b, "frames": [9, 22]}, 100), "overlap")
        self.assertEqual(continuity(a, {**b, "xy": [None, xy]}, 100), "tracking")
        self.assertEqual(
            corroborate(
                [{"m": {"sag": 0.9, "pike": None}}, {"m": {"sag": 0.6, "pike": 0.8}}],
                "m",
            ),
            {"sag": 0.6, "pike": None},
        )

    def test_projection_and_temporal_selection_preserve_y_axis_and_native_observation(
        self,
    ):
        xyz = np.zeros((1, 6, 3))
        xyz[0, 0] = [0.2, 1, 0]
        xyz[0, 1] = [-0.2, 1, 0]
        projected = project(xyz, 0)
        self.assertLess(projected[0, 0, 1], projected[0, 2, 1])
        self.assertGreater(projected[0, 0, 0], projected[0, 1, 0])
        t = np.arange(25) * 1000 / 120
        np.testing.assert_array_equal(at_camera_rate(t), np.arange(0, 25, 4))

    def test_movie_window_excludes_the_following_transition_frame(self):
        r = dict(
            video_id="clip",
            metadata=dict(frame_rate=30, total_frame_count=100),
            transitions={
                "detections": [
                    {"label": "next stretch", "support": [80, 90]},
                    {"label": "start pushups", "support": [21, 24]},
                ]
            },
        )
        self.assertEqual(windows([r])["clip"][:2], (20, 78))

    def test_optical_case_enrichment_keeps_controls_in_their_registered_order(self):
        people = ["3", "2", "1", "4", "5"]
        screens = {k: {"counts": {"pass": 2}} for k in people}
        screens["1"]["counts"]["fail"] = 1
        screens["5"]["counts"] = {"unknown": 3}
        self.assertEqual(select_people(people, screens), ["1", "3", "2"])

    def test_registered_camera_folds_and_external_false_alert_denominators(self):
        e = ROOT / "docs/C/evidence/effectiveness"
        all_rows = read(e / "expanded_camera_knees.json")
        for held, methods in all_rows["folds"].items():
            for states in methods.values():
                for group in states.values():
                    self.assertNotIn(held, group["people"])
        failures = positive_frames = controls = false_alerts = known = reject = 0
        for tag in ("new", "late", "additional"):
            measured = read(e / f"capital_{tag}_pairs.json")["tables"]["clean/0.60"]
            failures += measured["classes"]["fail"]["support"]
            positive_frames += measured["native_reference_active_camera_frames"]
            controls += measured["classes"]["pass"]["support"]
            false_alerts += measured["false_positive"]
            reject += measured["rejected_known"]
            known += measured["known_reference"]
        self.assertEqual(
            (failures, positive_frames, controls, false_alerts, reject, known),
            (16, 231, 51, 27, 16, 67),
        )

    def test_depth_geometry_is_invariant_to_crop_origin_and_horizontal_mirroring(self):
        coords = np.array(
            [[60.0, 25.0, -20.0], [100.0, 48.0, 18.0], [180.0, 62.0, 35.0]]
        )
        expected = geometry(coords)
        np.testing.assert_allclose(
            geometry((coords + [3, 7, 11]) * [-1, 1, -1]), expected
        )
        flat = coords.copy()
        flat[:, 2] = 10.0
        np.testing.assert_allclose(geometry(flat), geometry(flat[:, :2]))
        self.assertIsNone(geometry(coords * 0.01))
        times = np.arange(10) * 33
        self.assertIsNone(aggregate([None] * 3 + [expected] * 7, times))
        self.assertIsNotNone(aggregate([expected] * 10, times))

    def test_reference_duration_is_measured_after_native_camera_sampling(self):
        rules = load_config(RULES).rules
        row = dict(
            ref_mask=np.array([1, 1, 1, 1, 0]),
            time=np.array([0, 33, 67, 100, 133]),
            x=np.ones((5, 50)),
        )
        self.assertTrue(window_support(row, rules)["observed_sustained"])
        row["x"][1] = np.nan
        result = window_support(row, rules)
        self.assertEqual(result["observed_positive_frames"], 3)
        self.assertTrue(result["possible_sustained"])
        self.assertFalse(result["observed_sustained"])

    def test_floor_scene_exclusion_and_public_fallback_are_preserved(self):
        home = ROOT / "docs/C/evidence/effectiveness"
        floors = read(home / "floor_relative_depth_results.json")
        external = read(home / "hmdb_external_scores.json")
        self.assertEqual(
            floors["tables"]["hmdb"]["held_18"],
            external["scene_overlap"]["distinct_reviewed_scenes"]["trunk"],
        )
        for held, methods in floors["folds"].items():
            if held != "all_training_people":
                self.assertTrue(all(held not in people for people in methods.values()))
        original = floors["tables"]["mendeley"]["held_18"]
        depth = floors["tables"]["mendeley"]["xyz/add/0.80"]
        self.assertEqual(
            (original["confusion"]["fail"]["fail"], depth["confusion"]["fail"]["fail"]),
            (58, 63),
        )
        self.assertEqual((depth["false_positive"], depth["rejected_known"]), (5, 4))
        self.assertEqual(
            sum(r["previous_ucf_scene"] is not None for r in floors["rows"]["hmdb"]), 1
        )

    def test_penn_sampling_uses_negative_one_test_flag_and_keeps_off_axis_frames_out(
        self,
    ):
        index = {
            1: dict(train=1, action="pushup", view="left"),
            2: dict(train=-1, action="pushup", view="right"),
            3: dict(train=-1, action="pushup", view="front"),
            4: dict(train=-1, action="pullup", view="left"),
        }
        self.assertEqual(side_tests(index), [2])
        self.assertEqual(side_tests({3: index[3]}), [3])
        self.assertEqual(side_tests({4: index[4]}), [])
        with self.assertRaisesRegex(ValueError, "flag"):
            side_tests({1: {**index[1], "train": 0}})

    def test_extra_front_features_change_sign_with_anatomical_side_and_reject_missing_edges(
        self,
    ):
        g = np.random.default_rng(409)
        x = g.normal(size=(32, 50))
        pts = np.ones((32, 8, 3))
        pts[:, :, :2] = g.uniform(150, 500, size=(32, 8, 2))
        mirror = pts[:, [1, 0, 3, 2, 5, 4, 7, 6]].copy()
        mirror[:, :, 0] = 800 - mirror[:, :, 0]
        np.testing.assert_allclose(
            contextual(reflect(x), mirror),
            reflect_extended(contextual(x, pts)),
            atol=1e-10,
        )
        pts[:4, 0, 2] = 0
        self.assertTrue(np.isnan(contextual(x, pts)).all())

    def test_bilateral_midpoint_is_invariant_to_anatomical_side_and_preserves_missing_training_classes(
        self,
    ):
        left = np.array([[40.0, 25.0, 3.0], [110.0, 52.0, 45.0], [190.0, 58.0, 60.0]])
        right = left + [[6.0, 18.0, 20.0], [-4.0, -10.0, 5.0], [7.0, 9.0, -10.0]]
        np.testing.assert_allclose(bilateral(left, right), bilateral(right, left))
        data = read(
            ROOT / "docs/C/evidence/effectiveness/floor_bilateral_depth_results.json"
        )
        missing = [who for who, v in data["folds"].items() if not v["fitted"]]
        self.assertEqual(len(missing), 1)
        for r in data["rows"]["mendeley"]:
            if r["person"] in missing:
                self.assertEqual(r["both/0.80"], r["single"])
                self.assertIsNone(r["probabilities"]["pike"])
