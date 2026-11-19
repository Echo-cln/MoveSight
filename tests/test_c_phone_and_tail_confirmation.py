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
from prepare_c_remaining_floor import remaining
from study_c_capital_cross_ankle import project, triangulate
from study_c_floor_arm_reach import CONFIG, decision, fallback, height
from study_c_floor_cycle_direction import control_cutoff, cycle, proposal
from study_c_floor_evidence_frame_transfer import supported_cue
from study_c_floor_forearm_bound import segments, supplement, verdict
from study_c_floor_tail_confirmation import locked_panel
from study_c_paired_leg_training import paired
from study_c_remaining_floor import panel as remaining_panel
from study_c_two_positive_phone_transfer import fit_neighbors


class PhoneAndTailEvidence(unittest.TestCase):
    def test_cycle_extremes_require_contiguous_observations_and_both_edge_quartiles(
        self,
    ):
        times = np.arange(10) * 50
        centers = np.array([0, 1, 2, 4, 6, 7, 8, 9])
        values = np.zeros((len(centers), 7))
        values[:, 0] = [0.2, 0.2, 0.2, -1, 0, -0.3, -0.3, -0.3]
        result = cycle(times, (centers, values))
        self.assertEqual(result["extremes"]["sag"]["interval_ms"], [0, 100])
        self.assertEqual(result["extremes"]["pike"]["offset"], -0.3)
        self.assertEqual(result["extremes"]["pike"]["interval_ms"], [300, 400])
        self.assertIsNone(cycle(times, (centers[3:], values[3:])))

    def test_false_proposal_budget_counts_unobserved_controls_and_checks_sign(self):
        t = {"extremes": {"sag": {"offset": 0.02}, "pike": {"offset": 0.01}}}
        self.assertIsNone(proposal(("pike", 0.95), t, 0.5))
        pool = [(("sag", 0.94), t)] + [(None, None)] * 19
        self.assertEqual(control_cutoff(pool), (0.5, 1))
        self.assertEqual(control_cutoff(pool[:-1]), (None, 0))

    def test_training_leg_offsets_truncate_both_ends_and_preserve_missing_targets(self):
        legs = np.arange(14.0).reshape(7, 2, 1)
        angles = legs[:, :, 0].copy()
        angles[3, 1] = np.nan
        forward, targets = paired(legs, angles, 2)
        np.testing.assert_array_equal(forward[:, 0, :], legs[:-2, 0, :])
        np.testing.assert_array_equal(forward[:, 1, :], legs[2:, 1, :])
        np.testing.assert_equal(targets, angles[:-2, 0] - angles[2:, 1])
        backward, targets = paired(legs, angles, -2)
        np.testing.assert_array_equal(backward[:, 0, :], legs[2:, 0, :])
        np.testing.assert_array_equal(backward[:, 1, :], legs[:-2, 1, :])
        np.testing.assert_equal(targets, angles[2:, 0] - angles[:-2, 1])
        self.assertFalse(paired(legs, angles, 7)[1].size)

    def test_trunk_cue_needs_the_same_subtype_on_consecutive_native_frames(self):
        classes = ("pike", "sag", "straight")
        times = np.array([0, 50, 100, 150, 200, 250, 390])
        pike, sag = (0.8, 0.1, 0.1), (0.2, 0.7, 0.1)
        obs = np.array([pike, pike, pike, sag, sag, sag, sag])
        cue = supported_cue(np.arange(7), times, obs, classes)
        self.assertEqual(
            cue, {"type": "pike", "native_offset": [0, 2], "interval_ms": [0, 100]}
        )
        ids = np.array([0, 2, 3, 5, 6])
        self.assertIsNone(supported_cue(ids, times, obs[ids], classes))

    def test_cross_person_updates_exclude_each_test_person_and_keep_false_alarms(self):
        phones = floor.read(EVIDENCE / "capital_camera_donor_transfer.json")
        for key, donors in phones["folds_leg_observations"].items():
            person = key.rsplit("/", 1)[0]
            self.assertNotIn(person, donors)
            self.assertTrue(donors)
        combined = phones["tables"]["both"]
        self.assertEqual(
            (
                combined["false_positive"],
                combined["rejected_known"],
                combined["same_side_frames"],
            ),
            (1, 17, 0),
        )
        data = floor.read(EVIDENCE / "floor_evidence_frame_transfer.json")
        self.assertEqual(len({(r["clip"], *r["frames"]) for r in data["rows"]}), 260)
        for key, fold in data["folds"].items():
            self.assertNotIn(key.rsplit("/", 1)[0], fold["training_people"])
        self.assertEqual(
            data["tables"]["remaining"]["all/override"]["confusion"]["pass"],
            {"fail": 4, "pass": 14},
        )

    def test_forearm_geometry_uses_the_same_ground_normal_for_both_facings(self):
        rules = floor.load_config(CONFIG).rules
        for facing in (1, -1):
            points = [None] * 33
            for j, x, y in ((11, 40, 30), (13, 20, 55), (15, 20, 90), (27, 120, 90)):
                points[j] = SimpleNamespace(
                    x=(x if facing == 1 else 150 - x) / 150,
                    y=y / 100,
                    z=0,
                    visibility=1,
                    presence=1,
                )
            pose = SimpleNamespace(
                landmarks=points,
                tracking_status="tracked",
                meta=SimpleNamespace(width=150, height=100),
            )
            _, length, alignment = segments(pose, 0, rules)
            self.assertAlmostEqual(length, 35)
            self.assertAlmostEqual(alignment, 1)
        clear = {
            "observation": "observed",
            "excess": 0.3,
            "corroborated_shallow": True,
            "turn_forearm_support_alignment": 1.0,
            "turn_forearm_length_fraction": 0.9,
        }
        self.assertEqual(verdict(clear), "fail")
        self.assertEqual(verdict({**clear, "corroborated_shallow": False}), "unknown")
        self.assertEqual(verdict({**clear, "excess": -0.1}), "pass")
        self.assertEqual(verdict({**clear, "observation": "missing_phase"}), "unknown")
        self.assertEqual(supplement("pass", "pass", "fail"), "pass")
        self.assertEqual(supplement("unknown", "pass", "fail"), "fail")

    def test_stereo_requires_two_visible_nondegenerate_consistent_views(self):
        p = np.eye(3, 4)
        q = p.copy()
        q[0, 3] = -0.6
        xyz = np.array([[[0.5, 0.3, 2.0], [0.1, 0.2, 1.5]]])
        a, b = project(p, xyz), project(q, xyz)
        np.testing.assert_allclose(triangulate(p, q, a, b, 1, 1), xyz, atol=1e-10)
        self.assertTrue(np.isnan(triangulate(p, p, a, a, 1, 1)).all())
        b[0, 0] = np.nan
        b[0, 1, 1] += 1.0
        self.assertTrue(np.isnan(triangulate(p, q, a, b, 1, 1)).all())

    def test_missing_camera_evidence_stays_separate_from_projected_controls(self):
        cal = floor.read(EVIDENCE / "capital_cross_ankle_stereo.json")
        rows = [r for r in cal["rows"] if r["person"] == "10" and r["truth"] == "fail"]
        upper = floor.read(EVIDENCE / "capital10_upper_calibration.json")["views"][
            "front"
        ]["repetitions"]
        self.assertEqual(
            sum(
                r["available_camera_frames"] for r in upper if r["reference"] == "fail"
            ),
            0,
        )
        self.assertEqual(sum(r["qualified_front_active"] for r in rows), 33)
        self.assertEqual(sum(r["qualified_stereo_active"] for r in rows), 0)
        self.assertTrue(
            all(r["stereo"]["left/measured"]["decision"] == "unknown" for r in rows)
        )
        transfer = floor.read(EVIDENCE / "capital10_joint_errors.json")
        self.assertNotIn("Capital/10", transfer["training_leg_frames"])
        for r in (r for r in transfer["rows"] if r["truth"] == "fail"):
            m = r["camera_only"]["learned"]
            self.assertEqual((m["decision"], m["same_side_frames"]), ("unknown", 0))
            for dx in r["diagnostic"].values():
                for side in ("left", "right"):
                    obs = dx["with_optical_ankles_and_lengths"]
                    self.assertEqual(obs[side + "/raw"]["same_side_frames"], 0)
                    self.assertEqual(
                        obs[side + "/hips_and_knees"]["same_side_frames"],
                        m["native_reference_active_camera_frames"],
                    )

    def test_remaining_coverage_retains_unknowns_and_excludes_the_query_group(self):
        t = list(range(0, 9000, 50))
        windows = remaining(t, [(68, 100)])
        self.assertEqual(len(windows), 2)
        for w in windows:
            self.assertGreaterEqual(t[w[-1]] - t[w[0]], 2500)
            self.assertTrue(w[-1] < 68 or w[0] > 100)
        clips, people = remaining_panel()
        home = EVIDENCE / "floor_remaining"
        with_cases = {r["alias"] for c in clips.values() for r in c["reps"]}
        data = floor.read(home / "results.json")
        self.assertEqual(with_cases, {r["alias"] for r in data["rows"]})
        self.assertEqual(len(with_cases), 79)
        self.assertEqual(
            floor.sha256(home / "review.json"), data["hashes"]["review.json"]
        )
        for r in data["rows"]:
            person = people[r["clip"]]
            self.assertEqual(r["person"], person)
            self.assertNotIn(person, data["training"][person]["grouped_eligible_pool"])
            self.assertNotIn(person, data["training"][person]["midpoint"])
        self.assertEqual(sum(r["truth"] == "unknown" for r in data["rows"]), 16)
        self.assertEqual(
            sum(r["trunk"]["truth"] == "unknown" for r in data["rows"]), 24
        )

    def test_reading_frozen_evidence_needs_no_training_libraries(self):
        subprocess.run(
            [
                sys.executable,
                "-c",
                (
                    "import sys; sys.modules.update(sklearn=None, scipy=None); "
                    "sys.path.insert(0, 'scripts'); "
                    "from study_c_floor_arm_reach import height; "
                    "from study_c_capital_cross_ankle import calibrations; "
                    "from study_c_remaining_floor import panel; "
                    "from study_c_floor_tail_confirmation import locked_panel; "
                    "assert locked_panel()[0] and panel()[0]"
                ),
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
