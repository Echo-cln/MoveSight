"""Guard signed optical references, calibration chronology and the frozen camera scores."""

import hashlib
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from c_squat_optical_pelvis import pelvis_gaps, signed_evidence
from study_c_frontal_knee_alignment import RULES
from study_c_matched_reference_knees import motion_match, prepare
from study_c_profile_knee_transfer import profile_angles, screen
from study_c_side_pushups import load_config
from study_c_temporal_optical_knees import feature_sets

EVIDENCE = ROOT / "docs/C/evidence/effectiveness"


class ContralateralSquatEvidence(unittest.TestCase):
    def test_unpaired_phone_retains_every_optical_cycle(self):
        from confirm_c_capital10_phone_knees import evaluate_view

        with patch(
            "confirm_c_capital10_phone_knees.view_clock",
            return_value=({"accepted": False}, []),
        ):
            result = evaluate_view(
                "10", "side", None, {}, None, [{}] * 6, {}, load_config(RULES).rules
            )
        self.assertEqual(result["matched"], [])
        self.assertEqual(result["unmatched_frozen_optical_cycles"], list(range(6)))
        self.assertIsNone(result["tables"]["anatomical"]["all_legs"]["macro_f1"])

    def test_both_profile_legs_require_distinct_valid_segments(self):
        left = np.array([[10, 0], [10, 20], [30, 20]], float)
        right = left + [0.5, 0]
        xy = np.stack([left, right], axis=1).reshape(1, 6, 2)
        valid = np.ones((1, 6), bool)
        raw, distinct = profile_angles(xy, valid)
        np.testing.assert_allclose(raw, [[90, 90]])
        self.assertTrue(np.isnan(distinct).all())
        xy[:, 1::2, 0] += 4
        np.testing.assert_allclose(profile_angles(xy, valid)[1], raw)
        valid[0, 2] = False
        raw, distinct = profile_angles(xy, valid)
        self.assertTrue(np.isnan(raw[0, 0]))
        self.assertEqual(raw[0, 1], 90)
        self.assertTrue(np.isnan(distinct).all())

    def test_native_signed_duration_exact_boundary_and_disagreement(self):
        rules = load_config(RULES).rules
        signal = np.full((2, 13), -18.0)
        self.assertEqual(
            signed_evidence(signal[:, :-1], 300, 120, rules)[0]["verdict"], "unknown"
        )
        ref, mask = signed_evidence(signal, 300, 120, rules)
        self.assertEqual(ref["windows"], [{"side": "left", "frames": [300, 312, 312]}])
        self.assertTrue((mask == -1).all())
        signal[1] *= -1
        self.assertEqual(
            signed_evidence(signal, 300, 120, rules)[0]["verdict"], "unknown"
        )
        # A camera cannot issue a full-rep correction on a single visible fragment.
        short = np.r_[np.nan * np.ones(20), np.full(6, -18.0)]
        result = screen(short, np.rint(np.arange(26) * 1000 / 30), rules)
        self.assertTrue(result["windows_ms"])
        self.assertEqual(result["decision"], "unknown")

    def test_anatomical_sign_and_invariance_under_sensor_frame_change(self):
        pelvis = np.array(
            [[150.0, 0, 1000], [-150, 0, 1000], [140, -180, 1000], [-140, -180, 1000]]
        )[None]
        knees = np.array([[[120.0, 220, 500], [-120, 0, 500]]])
        ankles = np.array([[[120.0, 30, 80], [-120, 0, 80]]])
        curves, dims = pelvis_gaps(pelvis, knees, ankles, up=2)
        self.assertEqual(dims, {"width_mm": 300, "depth_mm": 180})
        rot = np.array([[0, 1, 0], [0, 0, 1], [1, 0, 0]])
        shifted = [p @ rot + [250, 50, -70] for p in (pelvis, knees, ankles)]
        rotated, _ = pelvis_gaps(*shifted, up=0)
        swapped, _ = pelvis_gaps(
            pelvis[:, [1, 0, 3, 2]], knees[:, ::-1], ankles[:, ::-1], up=2
        )
        for kind in ("bell", "harrington"):
            self.assertLess(curves[kind][0], -15)
            np.testing.assert_allclose(rotated[kind], curves[kind])
            np.testing.assert_allclose(swapped[kind], -curves[kind])

    def test_temporal_features_reverse_with_legs_and_preserve_missing_frames(self):
        x = np.arange(12 * 2 * 10, dtype=float).reshape(12, 2, 10)
        original = feature_sets(x)
        flipped = feature_sets(x[:, ::-1])
        for name in original:
            np.testing.assert_allclose(flipped[name], -original[name])
        x[6, 0] = np.nan
        missing = feature_sets(x)
        self.assertTrue(np.isnan(missing["temporal"][4, -20:]).all())
        self.assertTrue(np.isfinite(missing["static"][4]).all())

    def test_only_one_earlier_same_recording_support(self):
        motion = np.arange(18, dtype=float).reshape(6, 3)
        self.assertEqual(motion_match(motion, motion), [[i] for i in range(6)])

        def trial(recording, start, truth):
            return {
                "person": "p",
                "recording": recording,
                "frames": [start, start + 5],
                "truth": {"original": truth},
                "motion": motion,
                "features": {"static": np.ones((6, 2)) * start},
            }

        rows = [
            trial("a", 20, "fail"),
            trial("a", 10, "pass"),
            trial("a", 0, "unknown"),
            trial("b", 50, "fail"),
        ]
        queries, supports = prepare(rows)
        self.assertEqual([r["frames"] for r in supports], [[10, 15]])
        self.assertEqual([r["calibration"] for r in queries], [None, [10, 15], None])
        self.assertTrue(np.isnan(queries[0]["features"]["static"]).all())
        np.testing.assert_allclose(queries[1]["features"]["static"], 10)

    def test_optical_evidence_and_camera_denominators_rebuild(self):
        for tag, lock_keys in [
            ("profile_knee_transfer", {"repetitions.jsonl": "repetitions_sha256"}),
            ("matched_knee_transfer", {"repetitions.jsonl": "queries_sha256"}),
            ("pelvis_knee_transfer", {}),
        ]:
            folder = EVIDENCE / tag
            summary = json.loads((folder / "summary.json").read_bytes())
            locks = {f: summary[k] for f, k in lock_keys.items()} or summary[
                "file_sha256"
            ]
            for name, digest in locks.items():
                self.assertEqual(
                    hashlib.sha256((folder / name).read_bytes()).hexdigest(), digest
                )
        rows = [
            json.loads(line)
            for line in (EVIDENCE / "pelvis_knee_transfer/frontal.jsonl")
            .read_bytes()
            .splitlines()
        ]
        real = [r for r in rows if r["source"] == "REHAB24"]
        capital = [r for r in rows if r["source"] == "Capital"]
        self.assertEqual([len(real), len(capital)], [31, 32])
        positive = [r for r in capital if r["truth"]["anatomical"] == "fail"]
        self.assertEqual({r["person"] for r in positive}, {"Capital/08"})
        p = [r["methods"]["source_temporal"] for r in positive]
        self.assertEqual(
            [
                len(p),
                sum(v["same_side_frames"] for v in p),
                sum(v["native_reference_active_camera_frames"] for v in p),
            ],
            [2, 0, 42],
        )
