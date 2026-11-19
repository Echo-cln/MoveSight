"""Regression checks for real-data denominators, blind review and phase exclusions."""

import csv
import io
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from report_c_effectiveness import build, summarize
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
