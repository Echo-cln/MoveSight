"""Regression checks for silhouette coordinates, temporal support, and side-specific validation."""

import subprocess
import sys
import unittest
from itertools import product
from pathlib import Path
from types import SimpleNamespace

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from capture_c_floor_contours import (
    OFFSETS,
    TRACKS,
    profile,
    read_contours,
    visible_edges,
)
from diagnose_c_held_cues import (
    FLOOR_RESULTS,
    KNEE_RESULTS,
    cutoff_ceiling,
    optical_support,
    run_scores,
)
from report_c_effectiveness import summarize
from study_c_external_floor_panels import EVIDENCE, LABEL, floor
from study_c_floor_contour_transfer import classify
from study_c_signed_knee_state import RULES, decide, probabilities, reflect


class ContoursAndKnees(unittest.TestCase):
    def test_reading_contours_and_scoring_cues_works_with_base_dependencies(self):
        # A fresh interpreter catches eager imports even on a full research machine.
        code = """
import sys
from importlib.abc import MetaPathFinder

class BaseEnvironment(MetaPathFinder):
    def find_spec(self, name, path, target=None):
        if name.split('.')[0] in {'scipy', 'sklearn', 'mediapipe', 'cv2'}:
            raise ModuleNotFoundError(name)

sys.meta_path.insert(0, BaseEnvironment())
from diagnose_c_held_cues import TRACKS, run_scores
from capture_c_floor_contours import read_contours

assert len(read_contours(TRACKS)[0]['movies']) == 41
"""
        subprocess.run([sys.executable, "-c", code], cwd=ROOT / "scripts", check=True)

    def test_crop_scaling_and_head_orientation_preserve_vertical_edge_sign(self):
        mask = np.zeros((140, 220))
        mask[50:69, :] = 1
        points = np.array([[40, 60], [92, 60], [160, 60]])
        full = profile(mask, (0, 0, 220, 140), points)
        crop = mask[10:120, 20:200].repeat(2, axis=0).repeat(2, axis=1)
        self.assertIsInstance(full, list)
        self.assertEqual(len(full), 12)
        self.assertTrue(
            all(lo < 0 < hi for lo, hi in zip(full[::2], full[1::2], strict=True))
        )
        self.assertEqual(profile(crop, (20, 10, 200, 120), points), full)
        self.assertEqual(profile(mask, (0, 0, 220, 140), points[::-1]), full)
        self.assertEqual(
            profile(mask, (0, 0, 220, 140), [[50, 10], [50, 60], [50, 110]]),
            "axis_geometry",
        )

    def test_edges_only_use_a_nearby_foreground_with_visible_background(self):
        seen = np.ones(len(OFFSETS), bool)
        mask = abs(OFFSETS) <= 0.05
        self.assertEqual(visible_edges(mask, seen, 0), ([-10, 10], None))
        self.assertEqual(visible_edges(mask, seen, 0.20)[1], "separate_component")
        seen[np.flatnonzero(mask)[-1] + 1] = False
        self.assertEqual(visible_edges(mask, seen, 0)[1], "unobserved_edge")
        self.assertEqual(visible_edges(seen & False, seen, 0)[1], "missing_body")
        self.assertEqual(visible_edges(OFFSETS == 0, seen, 0)[1], "implausible_width")

    def test_sustained_confidence_is_the_weakest_frame_in_the_best_complete_window(
        self,
    ):
        t = np.array([0, 40, 100, 140, 180, 220, 260, 300, 340])
        classes = ["pike", "sag", "straight"]
        probs = np.array(
            [
                [p, 0.01, 0.99 - p]
                for p in (0.75, 0.66, 0.71, 0.52, 0.35, 0.75, 0.87, 0.84, 0.85)
            ]
        )
        top = run_scores(probs, classes, t)
        self.assertEqual(top, {"sag": None, "pike": 0.75})
        for cutoff in (0.6, 0.75, 0.80):
            verdict, win, _ = classify(probs, classes, t, 185, cutoff)
            self.assertEqual(verdict == "pike", cutoff <= top["pike"])
            if win:
                self.assertGreaterEqual(win["ms"][1] - win["ms"][0], 100)
                self.assertGreaterEqual(win["source_frames"][0], 185)
        probs[[1, 2, 6]] = np.nan
        self.assertEqual(run_scores(probs, classes, t), dict.fromkeys(("pike", "sag")))
        self.assertEqual(
            classify(probs, classes, t, 185, 0.6), ("unknown", None, "temporal_support")
        )

    def test_two_threshold_ceiling_matches_exhaustive_direct_scoring(self):
        labels = ["straight", "sag", "sag", "straight", "pike", "pike", "unknown"]
        base = ["unknown", "pass", "unknown", "pass", "fail", "pass", "pass"]
        values = [
            [0.75, None],
            [0.7, None],
            [0.6, 0.65],
            [0.8, 0.5],
            [None, None],
            [None, 0.8],
            [0.6, 0.9],
        ]
        rows = [
            {
                "label": l,
                "held_18": b,
                "student": dict(zip(("sag", "pike"), vs, strict=True)),
                "duration_seconds": 1,
                "person": str(i // 2),
            }
            for i, (l, b, vs) in enumerate(zip(labels, base, values, strict=True))
        ]
        direct = []
        for sag, pike in product(
            [0.5, 0.55, 0.6, 0.65, 0.7, 0.75, 0.8, 0.9, 1.01], repeat=2
        ):
            series = []
            for r in rows:
                cue = any(
                    r["student"][k] is not None and r["student"][k] >= c
                    for k, c in (("sag", sag), ("pike", pike))
                )
                series.append(
                    (LABEL[r["label"]], "fail" if cue else r["held_18"], 1, r["person"])
                )
            direct.append(summarize(series)["macro_f1"])
        actual = cutoff_ceiling(rows, "student")["reference_selected"]
        self.assertAlmostEqual(actual["macro_f1"], max(direct))
        self.assertEqual(actual["unknown_reference"], 1)

    def test_reflected_observations_swap_probabilities_and_survive_a_missing_frame(
        self,
    ):
        def predict(z):
            scores = np.exp(
                np.column_stack((0.6 * z[:, 0], 0.8 * z[:, 40], -0.2 * z[:, 1]))
            )
            return scores / scores.sum(axis=1, keepdims=True)

        rng = np.random.default_rng(48)
        x = rng.normal(size=(12, 50))
        x[5, 0] = np.nan
        model = (
            SimpleNamespace(transform=lambda v: v),
            None,
            SimpleNamespace(predict_proba=predict),
        )
        a = probabilities(model, x)
        b = probabilities(model, reflect(x))
        np.testing.assert_allclose(a, b[:, ::-1], atol=1e-12)
        self.assertTrue(np.isnan(a[5]).all())
        self.assertTrue(np.isfinite(a[[4, 6]]).all())
        np.testing.assert_allclose(reflect(reflect(x)), x)

    def test_signed_windows_and_observation_diagnostic_use_native_time_and_anatomical_side(
        self,
    ):
        rules = floor.load_config(RULES).rules
        t = np.arange(12) * 40
        probs = np.tile([0.1, 0.8, 0.1], (len(t), 1))
        probs[2:7] = [0.01, 0.04, 0.95]
        probs[7:10] = [0.45, 0.10, 0.45]
        marked = np.zeros(len(t), int)
        marked[2:7] = 1
        marked[7:11] = -1
        probs[10] = np.nan
        cues = decide(probs, t, 0.6, rules)
        self.assertEqual(cues["decision"], "fail")
        self.assertEqual(
            cues["windows_ms"][0], {"ms": [80, 200, 240], "more_flexed": "right"}
        )
        diag = optical_support(probs, t, marked, rules)
        self.assertEqual(
            [
                diag[k]
                for k in ("marked", "observable", "same_wins", "tied", "opposite_wins")
            ],
            [9, 8, 5, 3, 0],
        )
        self.assertTrue(diag["correct_top_for_100ms"])
        tie = np.tile([0.49, 0.02, 0.49], (len(t), 1))
        self.assertEqual(decide(tie, t, 0.4, rules)["decision"], "unknown")

    def test_all_published_subjects_scores_and_supports_reconcile(self):
        header, tracks = read_contours(TRACKS)
        a, b = floor.read(FLOOR_RESULTS), floor.read(KNEE_RESULTS)
        d = floor.read(EVIDENCE / "held_cue_limits.json")
        self.assertEqual(a["contours_sha256"], floor.sha256(TRACKS))
        self.assertEqual(d["trunk_results_sha256"], floor.sha256(FLOOR_RESULTS))
        self.assertEqual(d["knee_results_sha256"], floor.sha256(KNEE_RESULTS))
        self.assertEqual(len(tracks), a["capture"]["unique_frames"])
        self.assertEqual(len(header["movies"]), 41)
        self.assertEqual(len(a["rows"]), 276)
        self.assertEqual(len(b["rows"]), 69)
        for who, fold in a["training"].items():
            self.assertTrue(all(who not in v["people"] for v in fold.values()))
        for name, fold in b["training"].items():
            level, held = name.split("/", 1)
            donors = fold["eligible_donors"]
            self.assertTrue(
                all(
                    p != held if level == "person" else p.split("/", 1)[0] != held
                    for p in donors
                )
            )
            self.assertTrue(
                all(
                    set(v["people"]) <= set(donors)
                    for v in fold["training_frames_by_state"].values()
                )
            )
        for m, v in d["floor"]["ceilings"].items():
            self.assertEqual(cutoff_ceiling(d["floor"]["rows"], m), v)
            self.assertGreaterEqual(
                v["reference_selected"]["macro_f1"],
                a["panels"]["all"][m + "/0.80"]["supplement"]["macro_f1"],
            )
        for src, v in d["knees"]["source_reference_errors"].items():
            tab = b["tables"]["source"][src]["person/fourier/0.60"]
            self.assertEqual(v["marked"], tab["native_reference_active_camera_frames"])
            self.assertEqual(
                v["observable"],
                sum(
                    v[k] for k in ("normal_wins", "same_wins", "opposite_wins", "tied")
                ),
            )
