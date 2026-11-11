"""The evaluator must retain missing/unknown predictions instead of inflating metrics."""
import csv
import json
import tempfile
import unittest
from pathlib import Path

from movesight.coaching._core.evaluation import evaluate_csv


class EvaluationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.columns = ("session_id", "set_id", "rep_id", "check_id", "verdict")

    def write(self, name, rows, *, extras=()):
        path = self.root / name
        with path.open("w", encoding="utf-8-sig", newline="") as output:
            writer = csv.DictWriter(output, fieldnames=self.columns + tuple(extras))
            writer.writeheader()
            for index, row in enumerate(rows):
                writer.writerow(dict(session_id="session", set_id="set", rep_id=str(index),
                                     check_id="squat_depth", **row))
        return path

    def explicit(self, name, rows):
        path = self.root / name
        with path.open("w", encoding="utf-8-sig", newline="") as output:
            writer = csv.DictWriter(output, fieldnames=self.columns)
            writer.writeheader()
            writer.writerows(rows)
        return path

    def test_unknown_and_missing_are_not_true_negatives(self):
        labels = self.write("labels.csv", [{"verdict": v} for v in ("fail", "fail", "pass", "pass")])
        predictions = self.write("predictions.csv", [{"verdict": v} for v in ("fail", "unknown", "pass")])
        report = evaluate_csv(predictions, labels, self.root / "report")
        m = report["overall"]
        self.assertEqual((m["tp"], m["tn"], m["fp"], m["fn_on_decided"]), (1, 1, 0, 0))
        self.assertEqual((m["pred_unknown_count"], m["missing_prediction_count"]), (1, 1))
        self.assertEqual(m["coverage"], 0.5)
        self.assertEqual(m["decided_recall"], 1.0)
        self.assertEqual(m["operational_error_recall"], 0.5)
        self.assertEqual(m["all_errors_missed"], 1)
        with (self.root / "report/alignment.csv").open(encoding="utf-8-sig", newline="") as source:
            aligned = list(csv.DictReader(source))
        self.assertEqual([r["outcome"] for r in aligned], ["tp", "abstained", "tn", "missing"])
        self.assertEqual(aligned[-1]["missing_prediction"], "True")
        self.assertEqual(json.loads((self.root / "report/metrics.json").read_text()), report)

    def test_false_positive_and_false_negative(self):
        labels = self.write("labels.csv", [{"verdict": "fail"}, {"verdict": "pass"}])
        predictions = self.write("predictions.csv", [{"verdict": "pass"}, {"verdict": "fail"}])
        m = evaluate_csv(predictions, labels, self.root / "out")["overall"]
        self.assertEqual((m["fp"], m["fn_on_decided"]), (1, 1))
        self.assertEqual(m["decided_f1"], 0.0)
        self.assertEqual(m["decided_accuracy"], 0.0)
        self.assertEqual(m["operational_error_recall"], 0.0)

    def test_ground_truth_unknown_is_excluded_from_confusion(self):
        labels = self.write("labels.csv", [{"verdict": "unknown"}, {"verdict": "pass"}])
        predictions = self.write("predictions.csv", [{"verdict": "fail"}, {"verdict": "pass"}])
        m = evaluate_csv(predictions, labels, self.root / "out")["overall"]
        self.assertEqual((m["gt_unknown_count"], m["gt_decided_count"], m["pred_decided_count"]), (1, 1, 1))
        self.assertEqual((m["tp"], m["fp"], m["tn"]), (0, 0, 1))
        self.assertIsNone(m["operational_error_recall"])

    def test_abstained_predictions_have_no_decided_accuracy(self):
        labels = self.write("labels.csv", [{"verdict": "fail"}, {"verdict": "pass"}])
        predictions = self.write("predictions.csv", [{"verdict": "unknown"}, {"verdict": "unknown"}])
        m = evaluate_csv(predictions, labels, self.root / "out")["overall"]
        for key in ("decided_precision", "decided_recall", "decided_f1", "decided_accuracy"):
            self.assertIsNone(m[key])
        self.assertEqual((m["coverage"], m["operational_error_recall"], m["tn"]), (0.0, 0.0, 0))

    def test_empty_inputs_yield_null_rates(self):
        labels, predictions = self.write("labels.csv", []), self.write("predictions.csv", [])
        report = evaluate_csv(predictions, labels, self.root / "out")
        self.assertEqual(report["by_check"], {})
        for key in ("coverage", "decided_precision", "decided_recall", "decided_f1",
                    "decided_accuracy", "operational_error_recall"):
            self.assertIsNone(report["overall"][key])
        predictions.write_text("")
        labels.write_text("")
        self.assertEqual(evaluate_csv(predictions, labels, self.root / "empty")["overall"]["labeled_count"], 0)

    def test_duplicate_keys_in_either_input_are_rejected(self):
        row = dict(session_id="s", set_id="set", rep_id="1", check_id="depth", verdict="pass")
        for duplicate_predictions in (True, False):
            with self.subTest(predictions=duplicate_predictions):
                labels = self.explicit("labels.csv", [row] if duplicate_predictions else [row, row])
                predictions = self.explicit("predictions.csv", [row, row] if duplicate_predictions else [row])
                with self.assertRaisesRegex(ValueError, "duplicate key"):
                    evaluate_csv(predictions, labels, self.root / "bad")
        self.assertFalse((self.root / "bad").exists())

    def test_illegal_verdicts_are_rejected_in_either_input(self):
        for bad_in_labels in (True, False):
            labels = self.write("labels.csv", [{"verdict": "correct" if bad_in_labels else "pass"}])
            predictions = self.write("predictions.csv", [{"verdict": "pass" if bad_in_labels else "PASS"}])
            with self.assertRaisesRegex(ValueError, "invalid verdict"):
                evaluate_csv(predictions, labels, self.root / "bad")

    def test_extra_predictions_are_not_silently_dropped(self):
        labels = self.write("labels.csv", [{"verdict": "fail"}])
        predictions = self.write("predictions.csv", [{"verdict": "fail"}, {"verdict": "pass"}])
        with self.assertRaisesRegex(ValueError, "unlabeled"):
            evaluate_csv(predictions, labels, self.root / "bad")

    def test_bom_metadata_and_filename_do_not_determine_truth_provenance(self):
        labels = self.write("synthetic_labels.csv", [{"verdict": "pass", "participant_id": "参与者一",
                             "split": "test", "notes": "人工记录，不是程序推测"}],
                            extras=("participant_id", "split", "notes"))
        predictions = self.write("synthetic_predictions.csv", [{"verdict": "pass"}])
        report = evaluate_csv(predictions, labels, self.root / "out")
        self.assertIsNone(report["manifest"]["synthetic"])
        self.assertEqual(report["manifest"]["label_rows"], 1)
        self.assertIn("参与者一", (self.root / "out/alignment.csv").read_text(encoding="utf-8-sig"))

    def test_by_check_keeps_independent_denominators(self):
        base = dict(session_id="s", set_id="set", rep_id="1")
        labels = self.explicit("labels.csv", [dict(base, check_id="depth", verdict="fail"),
                                              dict(base, check_id="trunk", verdict="pass")])
        predictions = self.explicit("predictions.csv", [dict(base, check_id="depth", verdict="unknown"),
                                                        dict(base, check_id="trunk", verdict="pass")])
        report = evaluate_csv(predictions, labels, self.root / "out")
        self.assertEqual(report["by_check"]["depth"]["coverage"], 0.0)
        self.assertEqual(report["by_check"]["trunk"]["coverage"], 1.0)
        self.assertIsNone(report["by_check"]["depth"]["decided_accuracy"])

    def test_outputs_cannot_overwrite_input_csv(self):
        labels = self.write("labels.csv", [{"verdict": "pass"}])
        predictions = self.write("alignment.csv", [{"verdict": "pass"}])
        original = predictions.read_bytes()
        with self.assertRaisesRegex(ValueError, "overwrite"):
            evaluate_csv(predictions, labels, self.root)
        self.assertEqual(predictions.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
