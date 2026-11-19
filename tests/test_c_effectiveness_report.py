"""Regression checks for real-data denominators, blind review and phase exclusions."""

import csv
import hashlib
import io
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from report_c_effectiveness import build, pooled_floor, summarize
from score_c_floor_reader import (
    CLIPS,
    LABELS,
    REVIEW_FIELDS,
    agreement,
    compare,
    compare_readers,
)
from score_c_reread_predictions import evaluate


class EffectivenessReportTests(unittest.TestCase):
    def test_floor_pool_rejects_repeated_intervals_and_mismatched_people(self):
        identity = {"clip": "recording", "frames": [20, 50], "panel": "tail", "person": "one"}
        arm = {**identity, "truth": "pass", "prior": "pass"}
        trunk = {**identity, "label": "sag", "prior": "unknown", "duration_seconds": 1.0}
        with self.assertRaisesRegex(ValueError, "Repeated"):
            pooled_floor([arm, arm], [trunk])
        with self.assertRaisesRegex(ValueError, "Unpaired"):
            pooled_floor([arm], [{**trunk, "person": "two"}])
        with self.assertRaisesRegex(ValueError, "Missing"):
            pooled_floor([arm], [])

    def test_fms_confirmation_keeps_all_new_people_and_source_expert_categories(self):
        b = ROOT / "docs/C/evidence/effectiveness"

        def read(name):
            return json.loads((b / name).read_bytes())

        first = read("fms_expert_index.json")
        second = read("fms_confirmation_index.json")
        locked = read("fms_depth_band.json")
        result = read("fms_confirmed_depth.json")
        inventory = first["expert_inventory"]
        self.assertEqual(
            (len(inventory), len({r["person"] for r in inventory})), (135, 45)
        )
        intended = {
            r["person"]
            for r in first["first_episode_per_person"]
            if r["status"] == "study_byte_cap"
        }
        self.assertEqual({r["person"] for r in result["rows"]}, intended)
        self.assertFalse(set(locked["people"]) & intended)
        self.assertEqual(
            second["both_studies_distinct_bytes"],
            first["registered_net_bytes"] + second["net_new_bytes"],
        )
        self.assertEqual(second["net_new_bytes"], 2232346)
        self.assertEqual(
            result["fit_sha256"],
            hashlib.sha256((b / "fms_depth_band.json").read_bytes()).hexdigest(),
        )
        for r in result["rows"]:
            self.assertEqual(
                r["reference"],
                {"Higher": "fail", "Equal": "pass", "Lower": "pass"}[
                    r["expert_hip_height"]
                ],
            )
            val = r["primary_height"]
            params = locked["models"]["fitted_band"]
            verdict = (
                "unknown"
                if val is None
                else "pass"
                if val <= params["offset"]
                else "fail"
                if val > params["offset"] + params["width"]
                else "unknown"
            )
            self.assertEqual(verdict, r["fitted_band"])
        self.assertEqual(
            result["metrics"]["fitted_band"]["confusion"],
            {
                "fail": {"fail": 8, "pass": 1},
                "pass": {"pass": 8, "fail": 3},
                "unknown": {},
            },
        )

    def test_phone_depth_uses_external_fit_and_all_frozen_optical_intervals(self):
        b = ROOT / "docs/C/evidence/effectiveness"
        pub = json.loads((b / "expert_depth_public.json").read_bytes())
        full = json.loads((b / "fms_confirm_to_capital.json").read_bytes())
        frozen = json.loads((b / "thigh_transfer.json").read_bytes())["capital_phone"][
            "rows"
        ]
        truth = {(r["group"], *r["frames"]): r["truth"] for r in frozen}
        self.assertEqual(
            full["model_sha256"],
            hashlib.sha256((b / "fms_depth_band.json").read_bytes()).hexdigest(),
        )
        self.assertEqual(
            pub["reference_sha256"],
            hashlib.sha256(
                (b / "fms_confirm_to_capital.json").read_bytes()
            ).hexdigest(),
        )
        for r, p in zip(full["rows"], pub["rows"], strict=True):
            self.assertEqual(truth.pop((r["person"], *r["frames"])), r["truth"])
            for k in ("per_rep", "fixed_setup"):
                self.assertEqual(
                    p["measurements"][k]["decision"],
                    r["predictions"][k + "_fitted_band"],
                )
        self.assertFalse(truth)
        self.assertEqual(
            full["metrics"]["per_rep_fitted_band"]["confusion"]["unknown"],
            {"unknown": 3, "pass": 5, "fail": 5},
        )

    def test_timed_fms_selection_clocks_and_multisubject_depth(self):
        base = ROOT / "docs/C/evidence/effectiveness"

        def read_fms(name):
            return json.loads((base / (name + ".json")).read_bytes())

        timed = read_fms("fms_timed_depth")
        sources = read_fms("fms_timed_sources")
        inventory = read_fms("fms_motion_inventory")
        queries = {
            (r["person"], r["image"]): r
            for r in sources["rows"]
            if r["task"] == "squat_expert"
        }
        fit_people = set(read_fms("fms_depth_band")["people"])
        self.assertEqual(len(queries), 8)
        self.assertFalse(fit_people & {p for p, _ in queries})
        self.assertEqual(
            sum(r["member"]["bytes"] for r in sources["rows"]),
            sources["new_source_bytes"],
        )
        self.assertEqual(
            inventory["counts"]["m11_reference"], {"pass": 115, "fail": 22}
        )
        self.assertEqual(len(inventory["counts"]["m11_error_people"]), 11)
        for r in timed["rows"]:
            agreed = queries.pop((r["person"], r["image"]))
            self.assertEqual(agreed["reference"], r["reference"])
            self.assertEqual(
                r["ids"][r["episode_index_one_based"] - 1], r["take_frame"]
            )
            self.assertEqual(len(set(r["timestamp_usec"])), len(r["ids"]))
            self.assertEqual(r["timestamp_usec"], sorted(r["timestamp_usec"]))
            self.assertTrue(r["identity_constant"] and r["exact_native_keyframe_match"])
        self.assertFalse(queries)
        known = timed["metrics"]["cycle"]["primary"]
        self.assertEqual(
            (known["subjects"], known["false_positive"], known["rejected_known"]),
            (8, 0, 1),
        )
        self.assertEqual(known["confusion"]["fail"], {"fail": 4})
        screen = read_fms("fms_knee_screen")
        self.assertEqual(
            {r["person"] for r in screen["rows"]}, {r["person"] for r in timed["rows"]}
        )
        self.assertTrue(
            all(
                len(r["timestamp_usec"]) == len(r["signed_difference_deg"])
                for r in screen["rows"]
            )
        )

    def test_trunk_fms_pairs_the_original_camera_and_retains_abstentions(self):
        base = ROOT / "docs/C/evidence/effectiveness"
        frames = json.loads((base / "fms_trunk_frames.json").read_bytes())
        index = json.loads((base / "fms_trunk_frame_index.json").read_bytes())
        archived = {r["image"]: r for r in index["selected_keyframes"]}
        self.assertEqual(len({r["person"] for r in frames["rows"]}), 8)
        for r in frames["rows"]:
            expected = archived.pop(r["image"])
            self.assertEqual(
                (expected["source_view"], expected["image_sha256"]),
                ("front", r["visual"]["image_sha256"]),
            )
            self.assertEqual(r["reference"], expected["reference"])
        self.assertFalse(archived)
        self.assertEqual(
            frames["metrics"]["view_and_support"]["confusion"],
            {
                "fail": {"pass": 2, "unknown": 2},
                "pass": {"pass": 4},
                "unknown": {},
            },
        )

    def test_trunk_frame_candidate_separates_people_and_discloses_concentrated_gain(
        self,
    ):
        base = ROOT / "docs/C/evidence/effectiveness"
        nested = json.loads((base / "fms_trunk_nested.json").read_bytes())["methods"]
        for block in nested.values():
            self.assertEqual(len(block["floor"]["rows"]), 132)
            for person, fitted in block["floor"]["folds"].items():
                self.assertNotIn(person, fitted["trained_people"])
            self.assertEqual(len({r["person"] for r in block["fms"]["rows"]}), 8)
        original = nested["three_classes"]["floor"]
        gained = [
            r["person"]
            for r in original["rows"]
            if r["reference"] == r["supplement"] == "fail" and r["original"] != "fail"
        ]
        self.assertEqual(gained, ["mendeley/21"] * 4)
        self.assertLess(
            original["without_021"]["supplement"]["macro_f1"],
            original["without_021"]["original"]["macro_f1"],
        )
        self.assertEqual(
            nested["three_classes"]["fms"]["metrics"]["frame_model"]["confusion"][
                "pass"
            ],
            {"pass": 1, "fail": 3},
        )

    def test_continuous_calibration_excludes_the_person_and_retains_every_reference(
        self,
    ):
        base = ROOT / "docs/C/evidence/effectiveness"
        for task, panels, source in (
            (
                "symmetry",
                {
                    "rgb_to_rgb": 31,
                    "projected_to_rgb": 31,
                    "projected_to_projected": 98,
                },
                "fold_training_leg_observations",
            ),
            (
                "depth",
                {
                    "per_rep_identity": 32,
                    "fixed_setup_identity": 32,
                    "per_rep_ridge": 32,
                    "fixed_setup_ridge": 32,
                },
                "fold_training_frames",
            ),
        ):
            data = json.loads((base / f"continuous_{task}.json").read_bytes())
            self.assertEqual(
                data["plan_sha256"],
                hashlib.sha256(
                    (ROOT / "configs/c_continuous_leg_optics.json").read_bytes()
                ).hexdigest(),
            )
            for panel, n in panels.items():
                block = data["methods"][panel]
                self.assertEqual(len(block["rows"]), n)
                self.assertEqual(
                    len({(r["person"], *r["frames"]) for r in block["rows"]}), n
                )
                for person, training in block[source].items():
                    self.assertNotIn(person, training)
                    self.assertTrue(all(v > 0 for v in training.values()))
                recalculated = summarize(
                    [
                        (
                            r["truth"],
                            r["decision"],
                            (r["frames"][1] - r["frames"][0]) / 30,
                            r["person"],
                        )
                        for r in block["rows"]
                    ]
                )
                self.assertEqual(recalculated, block["metrics"])
        depth = json.loads((base / "continuous_depth.json").read_bytes())["methods"][
            "per_rep_ridge"
        ]
        self.assertEqual(
            {r["person"] for r in depth["rows"] if r["truth"] == "pass"}, {"02"}
        )
        self.assertEqual(depth["metrics"]["confusion"]["pass"], {"fail": 2})

    def test_retrospective_inversion_guard_keeps_all_expert_people_and_the_frozen_result(
        self,
    ):
        base = ROOT / "docs/C/evidence/effectiveness"
        archive = json.loads((base / "fms_posture_features.json").read_bytes())
        original = json.loads((base / "fms_confirmed_depth.json").read_bytes())
        confirmation = archive["blocks"]["first25_to_reviewed20"]
        all_people = archive["blocks"]["leave_person_out_45"]["rows"]
        self.assertEqual(
            confirmation["metrics"]["raw_geometry"], original["metrics"]["fitted_band"]
        )
        self.assertEqual(len({r["person"] for r in all_people}), 45)
        self.assertEqual(archive["frozen_band_sha256"], original["fit_sha256"])
        self.assertEqual(
            {r["person"] for r in all_people if r["inverted"]},
            {"s01", "s21", "s48", "s60"},
        )
        for r, prior in zip(confirmation["rows"], original["rows"], strict=True):
            self.assertEqual(
                (r["image"], r["reference"]), (prior["image"], prior["reference"])
            )
            self.assertEqual(
                r["geometry"], "unknown" if r["inverted"] else prior["fitted_band"]
            )
        self.assertEqual(
            confirmation["metrics"]["geometry"]["confusion"]["pass"]["unknown"], 2
        )

    def test_vicon_calibration_keeps_sources_disjoint_and_checks_evidence_timing(self):
        base = ROOT / "docs/C/evidence/effectiveness"
        study = json.loads((base / "vicon_angle_transfer.json").read_bytes())
        episodes = {
            (r["person"], r["form"], r["rep"]) for r in study["training_episodes"]
        }
        self.assertEqual((len(episodes), len({s for s, _, _ in episodes})), (76, 10))
        for block in study["methods"].values():
            self.assertEqual(len(block["rows"]), 31)
            for person, others in block["training_leg_observations"].items():
                self.assertNotIn("rgb/" + person, others)
            localized = sum(
                r["overlap_frames"] > 0
                for r in block["rows"]
                if r["decision"] == r["truth"] == "fail"
            )
            self.assertEqual(localized, block["localized_error_reps"])

    def test_camera_error_timing_requires_actual_optical_window_overlap(self):
        base = ROOT / "docs/C/evidence/effectiveness"
        bundle = json.loads((base / "signed_gap_timing.json").read_bytes())
        self.assertEqual(
            bundle["plan_sha256"],
            hashlib.sha256(
                (ROOT / "configs/c_signed_gap_localization.json").read_bytes()
            ).hexdigest(),
        )
        self.assertEqual(
            bundle["continuous_sha256"],
            hashlib.sha256(
                (base / "continuous_symmetry.json").read_bytes()
            ).hexdigest(),
        )
        native = bundle["methods"]["per_leg_rgb_to_rgb"]["panels"]["unaltered"]
        for method in bundle["methods"].values():
            for person, training in method["training_observations"].items():
                self.assertNotIn(person, training)
            for panel in method["panels"].values():
                counted = 0
                for r in panel["rows"]:
                    frames = [
                        round(i * 1000 / 30)
                        for i in range(r["frames"][0], r["frames"][1] + 1)
                    ]

                    def supported(intervals, frames):
                        timestamps = set()
                        for a, m, b in intervals:
                            self.assertGreaterEqual(m - a, 100)
                            self.assertLessEqual(m, b)
                            timestamps.update(t for t in frames if a <= t <= b)
                        return timestamps

                    both = supported(r["optical_runs_ms"], frames) & supported(
                        r["predicted_runs_ms"], frames
                    )
                    self.assertEqual(len(both), r["overlap_frames"])
                    counted += bool(both) and r["truth"] == r["decision"] == "fail"
                self.assertEqual(counted, panel["localized_error_reps"])
        self.assertEqual(
            (native["detected_reference_errors"], native["localized_error_reps"]),
            (7, 4),
        )
        self.assertEqual(
            (native["metrics"]["false_positive"], native["metrics"]["rejected_known"]),
            (2, 8),
        )

    def test_squat_screens_keep_the_same_cumulative_byte_budget_and_control_people(
        self,
    ):
        base = ROOT / "docs/C/evidence/effectiveness"
        early = json.loads((base / "cached_parallel_depth.json").read_bytes())
        with_control = [p["person"] for p in early["people"] if p["counts"].get("pass")]
        self.assertEqual(with_control, ["02"])
        first = json.loads((base / "capital_four.json").read_bytes())
        later = json.loads((base / "capital_remaining.json").read_bytes())
        self.assertEqual(
            first["selected"] + later["selected"], ["09", "10", "11", "12", "13", "14"]
        )
        for key, record in first["range_ledger"].items():
            self.assertEqual(later["range_ledger"][key], record)
        self.assertLessEqual(later["used_bytes"], 4 * 1024 * 1024)
        self.assertEqual(
            later["used_bytes"], sum(r["bytes"] for r in later["range_ledger"].values())
        )
        trials = [
            r
            for cohort in (first, later)
            for p in cohort["screening"].values()
            for r in p["rows"]
        ]
        self.assertEqual(len(trials), 27)
        self.assertTrue(all(r["depth"] == "fail" for r in trials))
        self.assertTrue(all(r["symmetry"] != "fail" for r in trials))

    def test_external_hip_supplement_preserves_frozen_queries_and_exposes_the_source_of_its_gain(
        self,
    ):
        base = ROOT / "docs/C/evidence/effectiveness"
        published = json.loads((base / "external_floor_hips.json").read_bytes())
        flat = json.loads((base / "external_floor_flat.json").read_bytes())
        grouped = json.loads((base / "floor_supplement.json").read_bytes())
        prior = {
            (r["clip"], r["first"], r["last"]): r
            for r in grouped["rows"]
            if r["cohort"] == "mendeley"
        }
        gained = []
        for r, z in zip(published["rows"], flat["rows"], strict=True):
            identity = (r["clip"], r["first"], r["last"])
            old = prior.pop(identity)
            self.assertEqual(
                (old["group"], old["trunk"], old["trunk_final"]),
                (r["group"], r["subtype"], r["original"]),
            )
            self.assertEqual(identity, (z["clip"], z["first"], z["last"]))
            self.assertEqual(
                (z["external"], z["p_error"]), (r["external"], r["p_error"])
            )
            expected = (
                r["external"]
                if r["guard_passed"] and r["original"] == "unknown"
                else r["original"]
            )
            self.assertEqual(r["supplement"], expected)
            if (
                r["reference"] == "fail"
                and r["supplement"] == "fail"
                and r["original"] != "fail"
            ):
                gained.append(r["group"])
        self.assertFalse(prior)
        self.assertEqual(gained, ["mendeley/21"] * 5)
        self.assertEqual(published["metrics"]["external"]["false_positive"], 29)
        self.assertEqual(published["metrics"]["supplement"]["rejected_known"], 2)

    def test_rereading_the_same_ten_intervals_never_adds_participants_or_moves_predictions(
        self,
    ):
        evidence = ROOT / "docs/C/evidence/effectiveness"
        result = evaluate(
            evidence / "floor_model_reread.csv", evidence / "floor_supplement.json"
        )
        expected = json.loads((evidence / "floor_reread_predictions.json").read_bytes())
        self.assertEqual(result, expected)
        self.assertEqual(len(result["rows"]), 10)
        for task in ("trunk", "range"):
            for stats in result["full_cohort_ten_reread_others_original"][
                task
            ].values():
                self.assertEqual(
                    (stats["all_repetitions"], stats["subjects"]), (132, 20)
                )

    def test_missing_source_rows_and_public_evidence_keep_the_registered_camera_clock(
        self,
    ):
        evidence = ROOT / "docs/C/evidence/effectiveness"
        bundle = json.loads((evidence / "move4d_side_confirmation.json").read_bytes())
        selected = json.loads((evidence / "move4d_second.json").read_bytes())
        enrolled = [
            (r["person"], r["first"], r["last"])
            for r in selected["rows"]
            if r["truth"]["torso"] != "unknown"
        ]
        self.assertEqual(
            enrolled, [(r["person"], r["first"], r["last"]) for r in bundle["rows"]]
        )
        observed = {r["person"]: r for r in bundle["rows"]}
        for subject, info in bundle["sources"].items():
            for frame, gaps in info.get("confirmed_missing_source_rows", {}).items():
                self.assertLessEqual(observed[subject]["first"], int(frame))
                self.assertLessEqual(int(frame), observed[subject]["last"])
                for gap in gaps:
                    self.assertLess(*gap["bracket_bytes"])
                    self.assertRegex(gap["bracket_sha256"], r"^[0-9a-f]{64}$")
        self.assertEqual(
            set(bundle["sources"]["012"]["confirmed_missing_source_rows"]),
            {"76", "77", "78", "79", "81"},
        )
        self.assertEqual(observed["012"]["virtual_camera"]["torso"], "unknown")
        self.assertEqual(observed["012"]["virtual_camera"]["depth"], "unknown")
        replay = json.loads((evidence / "move4d_public_torso.json").read_bytes())
        result = next(row for row in replay["rows"] if row["person"] == "012")
        missing = bundle["sources"]["012"]["confirmed_missing_source_rows"]
        self.assertEqual(result["no_pose_frames"], len(missing))
        self.assertEqual(result["prediction"], "fail")
        self.assertLessEqual(
            result["evidence_ms"][1], round(min(map(int, missing)) * 1000 / 30)
        )

    def test_committed_scoreboard_rebuilds_without_raw_data(self):
        expected = json.loads(
            (ROOT / "docs/C/evidence/effectiveness/scoreboard.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(build(), expected)
        s = summarize(
            [
                ("fail", "unknown", 1, "A"),
                ("pass", "fail", 2, "B"),
                ("unknown", "fail", 4, "A"),
            ]
        )
        self.assertEqual(s["false_positive"], 1)
        self.assertEqual(
            s["false_corrections_per_minute_of_rated_control_intervals"], 30
        )
        self.assertEqual(s["classes"]["fail"]["recall"], 0)
        self.assertEqual(s["unknown_reference"], 1)
        self.assertEqual(s["coverage"], 0.5)

    def test_blinded_packet_does_not_count_blanks_or_disputed_support(self):
        def sheet(first):
            stream = io.StringIO(newline="")
            w = csv.writer(stream)
            w.writerow(REVIEW_FIELDS)
            for i in range(1, len(CLIPS) + 1):
                w.writerow([f"R{i:02d}", *(first if i == 1 else [""] * 6)])
            return stream.getvalue()

        pending = compare(sheet([""] * 6))
        self.assertEqual(pending["returned"], 0)
        self.assertIsNone(
            pending["measures"]["trunk"]["mutually_decided"]["cohen_kappa"]
        )
        r = json.loads(LABELS.read_text(encoding="utf-8"))["clips"][CLIPS[0]]["reps"][0]
        values = [
            "其他",
            "足幅",
            "不清",
            "",
            f"{r['first']}-{r['last']}",
            "support unclear",
        ]
        result = compare(sheet(values))
        self.assertEqual(result["measures"]["support"]["mutually_decided"]["n"], 1)
        self.assertEqual(result["measures"]["range"]["mutually_decided"]["n"], 0)
        values[4] = str(r["last"] + 1)
        with self.assertRaises(ValueError):
            compare(sheet(values))
        values[4] = str(r["first"])
        values[0] = "掌趾"
        answer = compare(sheet(values))
        self.assertEqual(answer["measures"]["range"]["mutually_decided"]["n"], 1)
        self.assertEqual(answer["measures"]["trunk"]["mutually_decided"]["n"], 0)
        second = ["掌趾", "浅幅", "平直", "", values[4], "visible shoulder and ankle"]
        dual = compare_readers(sheet(values), sheet(second))
        self.assertEqual(dual["returned"], 1)
        self.assertEqual(dual["measures"]["range"]["mutually_decided"]["agreement"], 0)

    def test_agreement_accounts_for_chance_and_degenerate_margins(self):
        self.assertAlmostEqual(
            agreement([("a", "a"), ("a", "a"), ("a", "b"), ("b", "b")])[
                "mutually_decided"
            ]["cohen_kappa"],
            0.5,
        )
        self.assertIsNone(agreement([("a", "a")])["mutually_decided"]["cohen_kappa"])
        mixed = agreement([("a", "unknown"), ("a", "a")])
        self.assertEqual(mixed["including_unknown_category"]["agreement"], 0.5)
        self.assertEqual(mixed["mutually_decided_fraction"], 0.5)

    def test_cycles_require_observed_descent_and_rise_on_same_finite_clock(self):
        try:
            import numpy as np
            from study_c_move4d import cycles
        except ImportError as error:
            if error.name != "numpy":
                raise
            self.skipTest("NumPy is optional for analyzing source scans")
        shape = (50, 33, 3)
        kp = np.zeros(shape)
        kp[:, 23:25, 1] = np.r_[
            np.ones(10), np.linspace(1, 0.6, 15), np.linspace(0.6, 1, 15), np.ones(10)
        ][:, None]
        self.assertEqual(len(cycles(kp, 30)[0]), 1)
        self.assertEqual(cycles(kp[:25], 30)[0], [])
        kp[24, 23:25, 1] = np.nan
        self.assertEqual(cycles(kp, 30)[0], [])
