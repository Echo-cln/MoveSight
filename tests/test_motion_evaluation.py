import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from movesight.motion.evaluate import evaluate, match_cycles, read_events
from movesight.motion.replay import replay_rows
from movesight.motion.synthetic import demo_context, demo_poses


class EvaluationTests(unittest.TestCase):
    def labels(self, spans):
        return {'synthetic': True, 'sets': [{'session_id': 's', 'set_id': 'g',
            'exercise_id': 'squat', 'source': 'explicit synthetic test intervals', 'reps': spans}]}

    def test_count_and_boundary_units_are_separate(self):
        result = evaluate({('s','g','squat'): [(110, 410), (510, 810)]}, self.labels([[100,400]]))
        self.assertEqual(result['MAE_count'], 1)
        self.assertEqual(result['OBO'], 1)
        self.assertEqual(result['NMAE_nonzero_truth'], 1)
        self.assertEqual(result['start_boundary_MAE_ms'], 10)
        self.assertEqual(result['matched_cycles'], 1)
        self.assertEqual(result['groups'][0]['unmatched_predictions'], 1)

    def test_zero_truth_does_not_divide_or_invent_boundary_precision(self):
        result = evaluate({}, self.labels([]))
        self.assertEqual(result['MAE_count'], 0)
        self.assertIsNone(result['NMAE_nonzero_truth'])
        self.assertIsNone(result['end_boundary_MAE_ms'])

    def test_matching_is_one_to_one(self):
        pairs = match_cycles([(100,400), (100,400)], [[100,400]])
        self.assertEqual(len(pairs), 1)

    def test_missing_cycles_are_not_removed_from_denominator(self):
        result = evaluate({}, self.labels([[100,200], [300,400], [500,600]]))
        self.assertEqual(result['MAE_count'], 3)
        self.assertEqual(result['OBO'], 0)
        self.assertEqual(result['groups'][0]['unmatched_truth'], 3)

    def test_invalid_or_unannotated_groups_are_not_silently_dropped(self):
        for truth in ([[400,100]], [[100,400],[300,500]], [[1.5,3]]):
            with self.assertRaises(ValueError):
                evaluate({}, self.labels(truth))
        with self.assertRaises(ValueError):
            evaluate({('unlabeled','g','squat'): [(100,400)]}, self.labels([]))

    def test_reads_real_b_stream_and_deduplicates_identical_events(self):
        context = demo_context()
        rows = list(replay_rows(demo_poses(context), context, {}, synthetic=True))
        with TemporaryDirectory() as directory:
            path = Path(directory)/'predictions.jsonl'
            lines = [json.dumps(x) for x in rows]
            path.write_text('\n'.join(lines+lines), encoding='utf-8')
            result = read_events([path])
            self.assertEqual(sum(map(len, result.values())), 1)
            with self.assertRaisesRegex(ValueError, 'Synthetic predictions'):
                read_events([path], allow_synthetic=False)
            path.write_text('\n'.join(lines[:9]), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'open cycles'):
                read_events([path])


if __name__ == '__main__':
    unittest.main()
