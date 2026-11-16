"""Replay interoperability and transactional failure tests."""
from dataclasses import asdict
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from contextlib import redirect_stderr

from movesight.motion.__main__ import main
from movesight.motion.io import atomic_output, loads
from movesight.motion.replay import replay_rows
from movesight.motion.synthetic import demo_context, demo_poses
from movesight.motion.geometry import select_signal
from dataclasses import replace
from movesight.motion import BaselineMotionEngine


class ReplayTests(unittest.TestCase):
    def test_confirmed_view_cannot_change_mid_set_or_across_pause(self):
        ctx = demo_context()
        engine = BaselineMotionEngine()
        engine.reset(ctx)
        pose = next(iter(demo_poses(ctx)))
        engine.process(pose, ctx)
        new = replace(pose, meta=replace(pose.meta, t_ms=100, frame_id=1), view='right_side')
        with self.assertRaises(ValueError):
            engine.process(new, ctx)
        engine.process(replace(new, view='left_side'), ctx)
    def test_manual_view_side_is_not_overridden_by_opposite_visibility(self):
        pose = next(iter(demo_poses(demo_context())))
        points = tuple(None if p is None else replace(p, visibility=.7 if i % 2 else .99)
                       for i, p in enumerate(pose.landmarks))
        pose = replace(pose, landmarks=points)
        self.assertEqual(select_signal(pose, 'squat', .5, .5)[0], 'left')

    def test_short_projected_segments_are_not_treated_as_good_angles(self):
        pose = next(iter(demo_poses(demo_context())))
        center = pose.landmarks[25]
        points = list(pose.landmarks)
        points[23] = replace(center, y=center.y-.0001)
        pose = replace(pose, landmarks=tuple(points))
        self.assertIsNone(select_signal(pose, 'squat', .5, .5))

    def test_replay_is_deterministic_and_clocks_never_come_from_other_process(self):
        context = demo_context()
        rows = list(replay_rows(demo_poses(context), context, {}, synthetic=True))
        self.assertEqual(rows, list(replay_rows(demo_poses(context), context, {}, synthetic=True)))
        self.assertEqual(rows[0]['schema_version'], '2.0.0')
        self.assertTrue(rows[0]['synthetic'])
        self.assertIn('not_latency', rows[0]['clock_policy'])
        self.assertEqual(rows[-1]['kind'], 'boundary')
        for row in rows[2:-1]:
            self.assertEqual(row['pose']['meta'], row['motion']['state']['meta'])
            self.assertLessEqual(row['pose']['meta']['captured_mono_ns'], row['now_ns'])
            for event in row['motion']['rep_events']:
                self.assertLessEqual(event['meta']['emitted_mono_ns'], row['now_ns'])

    def test_midway_replay_closes_for_c(self):
        ctx = demo_context('pushup')
        rows = list(replay_rows(demo_poses(ctx, 'stop_midway'), ctx, {}, synthetic=True))
        self.assertEqual(rows[-1]['rep_events'][0]['status'], 'aborted')

    def test_empty_replay_is_rejected(self):
        with self.assertRaisesRegex(ValueError, 'SOURCE_EMPTY'):
            list(replay_rows([], demo_context(), {}, synthetic=False))

    def test_clock_rebasing_does_not_hide_invalid_source_or_live_mode(self):
        ctx = demo_context()
        pose = next(iter(demo_poses(ctx)))
        with self.assertRaises(ValueError):
            list(replay_rows([pose], replace(ctx, mode='live'), {}, synthetic=False))
        with self.assertRaises(ValueError):
            list(replay_rows([replace(pose, meta=replace(pose.meta, captured_mono_ns=-1))],
                             ctx, {}, synthetic=False))

    def test_json_duplicate_and_nonfinite_are_rejected(self):
        for text in ('{"x":1,"x":2}', '{"x":NaN}', '{"x":Infinity}'):
            with self.assertRaises(ValueError):
                loads(text)

    def test_atomic_failure_never_publishes_partial_analysis(self):
        with TemporaryDirectory() as directory:
            out = Path(directory)/'result.jsonl'
            with self.assertRaises(ValueError):
                with atomic_output(out) as stream:
                    stream.write('partial')
                    raise ValueError('injected source failure')
            self.assertFalse(out.exists())
            self.assertEqual(list(Path(directory).iterdir()), [])

    def test_competing_output_writer_is_preserved(self):
        with TemporaryDirectory() as directory:
            out = Path(directory)/'result.jsonl'
            with self.assertRaises(FileExistsError):
                with atomic_output(out) as stream:
                    stream.write('my result')
                    out.write_text('other writer')
            self.assertEqual(out.read_text(), 'other writer')

    def test_bad_second_pose_line_leaves_no_output(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            ctx = demo_context()
            (root/'context.json').write_text(json.dumps(asdict(ctx)))
            pose = next(iter(demo_poses(ctx)))
            (root/'poses.jsonl').write_text(json.dumps(asdict(pose))+'\n{"broken":true}\n')
            with redirect_stderr(StringIO()):
                result = main(['--poses', str(root/'poses.jsonl'), '--context',
                               str(root/'context.json'), '--output', str(root/'result.jsonl')])
            self.assertEqual(result, 1)
            self.assertFalse((root/'result.jsonl').exists())


if __name__ == '__main__':
    unittest.main()
