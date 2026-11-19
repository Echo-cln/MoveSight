"""Guard blinded sources, budget limits, signed evidence and camera-only measurements."""

import csv
import itertools
import subprocess
import sys
import unittest
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from confirm_c_capital10_phone_knees import PLAN as PHONE
from confirm_c_capital10_phone_knees import phone
from prepare_c_floor_tail_windows import EVIDENCE, INDEX, REVIEW, floor, windows
from study_c_floor_arm_reach import CONFIG, decision, fallback, height
from study_c_floor_tail_confirmation import locked_panel
from study_c_two_positive_phone_transfer import fit_neighbors


class PhoneAndTailEvidence(unittest.TestCase):
    def test_reading_frozen_evidence_needs_no_training_libraries(self):
        subprocess.run(
            [
                sys.executable,
                "-c",
                "import sys; sys.modules.update(sklearn=None, scipy=None); "
                "sys.path.insert(0, 'scripts'); "
                "from study_c_floor_arm_reach import height; "
                "from study_c_floor_tail_confirmation import locked_panel; "
                "assert locked_panel()[0]",
            ],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        )

    def test_tail_windows_reserve_source_time_and_close_on_native_successor(self):
        times = list(range(0, 20001, 50))
        self.assertEqual(windows(times, len(times) - 35), [])
        picks = windows(times, 15)
        self.assertEqual(len(picks), 2)
        self.assertLess(picks[0][-1], picks[1][0])
        for shown in picks:
            self.assertGreaterEqual(times[shown[0]] - times[16], 200)
            self.assertGreaterEqual(times[-1] - times[shown[-1]], 200)
            self.assertLess(shown[-1] + 1, len(times))
            self.assertTrue(all(b - a == 2 for a, b in itertools.pairwise(shown[:-1])))
            self.assertIn(shown[-1] - shown[-2], (1, 2))
        self.assertEqual(len(windows(times, 240)), 1)

    def test_locked_rgb_review_covers_exclusions_and_keeps_unknowns(self):
        clips, sources, groups = locked_panel()
        idx, review = floor.read(INDEX), floor.read(REVIEW)
        poses = floor.load_poses(EVIDENCE / "floor_tail_poses.jsonl.gz", clips, sources)
        results = floor.read(EVIDENCE / "floor_tail_confirmation.json")
        self.assertEqual(
            len(idx["inventory"]), len({r["sha256"] for r in idx["inventory"]})
        )
        included = {r["alias"] for r in review["rows"] if r["first"] is not None}
        self.assertEqual(included, {r["alias"] for r in results["rows"]})
        self.assertEqual(
            (len(review["rows"]), len(included), len(set(groups.values()))),
            (25, 21, 13),
        )
        self.assertEqual(sum(r["truth"] == "unknown" for r in results["rows"]), 3)
        for row in idx["rows"]:
            self.assertGreater(row["shown"][0], row["prior_last"])
            if row["alias"] in included:
                ref = next(r for r in review["rows"] if r["alias"] == row["alias"])
                track = poses[row["clip"]]
                for i, time in zip(row["shown"], row["shown_ms"], strict=True):
                    if ref["first"] <= i <= ref["last"]:
                        self.assertEqual(track[i][:2], (i, time))
                self.assertNotIn(
                    row["group"],
                    results["training"][row["group"]]["grouped_eligible_pool"],
                )

    def test_support_height_uses_pixels_independent_of_elbow_and_facing(self):
        cfg = floor.load_config(CONFIG)

        def pose(mirror):
            points = [None] * 33
            for joint, x, y in ((11, 30, 30), (15, 20, 90), (27, 120, 90)):
                points[joint] = SimpleNamespace(
                    x=(150 - x if mirror else x) / 150,
                    y=y / 100,
                    z=0,
                    visibility=1,
                    presence=1,
                )
            return SimpleNamespace(
                landmarks=points,
                meta=SimpleNamespace(width=150, height=100),
                tracking_status="tracked",
            )

        for p in (pose(False), pose(True)):
            self.assertAlmostEqual(height(p, 0, cfg.rules), 60)
            p.landmarks[27].z = float("nan")
            self.assertIsNone(height(p, 0, cfg.rules))
        row = {
            "bottom_over_top": 0.68,
            "base": "unknown",
            "corroborated_shallow": False,
        }
        self.assertEqual(decision(row, 0.5, 0.65), "fail")
        self.assertEqual(fallback(row, 0.5, 0.65, "pass", corroborate=True), "pass")
        self.assertEqual(
            fallback({**row, "base": "pass"}, 0.5, 0.65, "unknown"), "pass"
        )

    def test_prefix_spending_and_prospective_score_include_both_sides(self):
        plan = floor.read(PHONE)
        ledger = floor.read(EVIDENCE / "capital10_phone_sources.json")
        result = floor.read(EVIDENCE / "capital10_phone_confirmation.json")
        self.assertEqual(ledger["plan_sha256"], floor.sha256(PHONE))
        self.assertEqual(set(ledger["input_files"]), set(plan["source_members"]))
        self.assertEqual(result["input_files"], ledger["input_files"])
        ranges = sorted(
            (r["first"], r["last"], r["bytes"]) for r in ledger["range_ledger"].values()
        )
        self.assertTrue(
            all(b < c for (_, b, _), (c, _, _) in itertools.pairwise(ranges))
        )
        self.assertTrue(all(n == b - a + 1 for a, b, n in ranges))
        added = sum(n for _, _, n in ranges)
        self.assertLessEqual(added, plan["optional_phone_budget_bytes"])
        self.assertEqual(
            plan["existing_source_bytes"] + added, ledger["total_unique_source_bytes"]
        )
        self.assertLessEqual(
            ledger["total_unique_source_bytes"], plan["total_cap_bytes"]
        )
        front = result["views"]["front"]
        self.assertEqual(
            {r["frozen_cycle_index"] for r in front["matched"]}, set(range(6))
        )
        abnormal = [
            r
            for r in front["matched"]
            if r["reference"]["anatomical"]["agreement"]["verdict"] == "fail"
        ]
        static = [r["methods"]["REHAB24_only_static"] for r in abnormal]
        self.assertEqual(
            sum(v["native_reference_active_camera_frames"] for v in static), 33
        )
        self.assertTrue(
            all(
                v["decision"] == "fail"
                and v["same_side_frames"] == 0
                and v["opposite_side_frames"] > 0
                for v in static
            )
        )

    def test_unscored_joint_cannot_repeat_in_frozen_source(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "Squat.csv"
            with path.open("w", newline="", encoding="utf8") as s:
                w = csv.writer(s)
                w.writerow(
                    [
                        "person",
                        "keypoint",
                        "frame",
                        "subject_id",
                        "view_type",
                        "action_type",
                    ]
                )
                w.writerows([[0, 0, 0, 10, "f", "squat"]] * 2)
            with self.assertRaisesRegex(ValueError, "repeated"):
                phone(path, "10", "front", 1)

    @unittest.skipUnless(find_spec("scipy"), "Optional SciPy research dependency")
    def test_neighbor_reflection_changes_only_anatomical_side_and_preserves_missing(
        self,
    ):
        signed = np.arange(1.0, 10.0)
        x = np.column_stack([signed, np.ones((len(signed), 6))])
        estimate, donors = fit_neighbors(
            [{"person": "donor", "neighbors": x, "target": signed * 2}]
        )
        opposite = x.copy()
        opposite[:, 0] *= -1
        np.testing.assert_allclose(estimate(x), -estimate(opposite))
        self.assertEqual(donors, {"donor": 9})
        x[1, 1] = np.nan
        self.assertTrue(np.isnan(estimate(x)[1]))
