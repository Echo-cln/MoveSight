import csv
import tempfile
import unittest
from pathlib import Path
from movesight.coaching._core.evaluation import evaluate_csv


class EvaluationExtensionTests(unittest.TestCase):
    def run_files(self,labels,predictions):
        temp=tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup); root=Path(temp.name)
        for name,rows in (("labels",labels),("predictions",predictions)):
            columns=sorted({k for r in rows for k in r})
            with (root/(name+".csv")).open("w",newline="",encoding="utf-8") as stream:
                writer=csv.DictWriter(stream,fieldnames=columns); writer.writeheader(); writer.writerows(rows)
        return evaluate_csv(root/"predictions.csv",root/"labels.csv",root/"out")

    def row(self,**kwargs):
        return {"session_id":"s","set_id":"g","rep_id":"r","check_id":"squat_depth","verdict":"fail",
                "participant_id":"p1","split":"test","start_ms":"100","end_ms":"300",**kwargs}

    def test_person_overlap_between_calibration_and_test_is_rejected(self):
        labels=[self.row(split="calibration"),self.row(rep_id="r2",split="test")]
        with self.assertRaisesRegex(ValueError,"participant_id"):
            self.run_files(labels,labels)

    def test_rep_boundaries_do_not_become_error_localization_truth(self):
        labels=[self.row(interval_kind="rep_boundary")]
        result=self.run_files(labels,labels)
        self.assertEqual(result["error_localization"]["matched_true_positive_count"],0)
        self.assertIsNone(result["error_localization"]["iou"])

    def test_explicit_error_intervals_have_correct_iou(self):
        labels=[self.row(interval_kind="error_evidence")]
        predictions=[self.row(start_ms="200",end_ms="400")]
        result=self.run_files(labels,predictions)
        self.assertAlmostEqual(result["error_localization"]["iou"],1/3)
        self.assertEqual(result["error_localization"]["start_abs_error_ms"],100)
        self.assertEqual(result["participant_macro"]["defined_f1_count"],1)
