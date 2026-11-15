"""Run B-produced streams against an explicit, separately reviewed C checkout.

This never merges C, modifies its files, sends messages, or plays audio.
"""
import argparse
from dataclasses import asdict, replace
import json
from pathlib import Path
import sys

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO/'src'))
from movesight.motion.replay import replay_rows
from movesight.motion.synthetic import demo_context, demo_poses
from movesight.motion import BaselineMotionEngine
from movesight.contracts import Boundary
import movesight


def lifecycle_rows(config, switch=False):
    context = demo_context()
    header = next(replay_rows([], context, config.to_dict(), synthetic=True))
    rows = [header, {'kind': 'context', 'now_ns': 0, 'context': asdict(context)}]
    now = 0
    engine = BaselineMotionEngine(clock_ns=lambda: now)
    engine.reset(context)
    def feed(poses, offset, frame_offset):
        nonlocal now
        for pose in poses:
            now = 1_000_000_000 + (pose.meta.t_ms+offset)*1_000_000+1000
            pose = replace(pose, meta=replace(pose.meta, t_ms=pose.meta.t_ms+offset,
                    frame_id=pose.meta.frame_id+frame_offset, captured_mono_ns=now-1000))
            motion = engine.process(pose, context)
            rows.append({'kind': 'frame', 'now_ns': now+1000,
                         'pose': asdict(pose), 'motion': asdict(motion)})
    feed(demo_poses(context), 0, 0)
    feed(list(demo_poses(context))[:8], 2000, 20)
    boundary = Boundary(1, context.set_id, 2800, 28, 'switch_set' if switch else 'pause')
    now += 100_000_000
    closed = engine.flush(boundary, context)
    rows.append({'kind': 'boundary', 'now_ns': now+1000,
                 'boundary': asdict(boundary), 'rep_events': [asdict(x) for x in closed]})
    context = (replace(demo_context('pushup'), set_id='synthetic-set-2', context_rev=2)
               if switch else replace(context, context_rev=2))
    engine.reset(context)
    rows.append({'kind': 'context', 'now_ns': now+1001, 'context': asdict(context)})
    feed(demo_poses(context), 4000, 40)
    boundary = Boundary(2, context.set_id, 5300, 53, 'stop')
    now += 3000
    closed = engine.flush(boundary, context)
    rows.append({'kind': 'boundary', 'now_ns': now+1000,
                 'boundary': asdict(boundary), 'rep_events': [asdict(x) for x in closed]})
    return json.loads(json.dumps(rows))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--c-root', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    # Only add C's module directory. Public contracts and B stay from this repo.
    import movesight.coaching
    movesight.coaching.__path__.insert(0, str(args.c_root/'src/movesight/coaching'))
    from movesight.coaching.config import load_config
    from movesight.coaching.demo import execute_stream
    config = load_config(args.c_root/'configs/safe.json')
    args.out.mkdir(parents=True, exist_ok=True)
    reports = []
    for exercise in ('squat', 'pushup'):
        for scenario in ('complete', 'shallow', 'stop_midway'):
            context = demo_context(exercise)
            rows = json.loads(json.dumps(list(replay_rows(demo_poses(context, scenario), context,
                                    config.to_dict(), synthetic=True))))
            result = execute_stream(rows)
            closed = [r for r in result['reps'] if r.event_type == 'rep.closed']
            final = [q for q in result['qualities'] if q.stage == 'final']
            assert len(closed) == len(final) == 1, (exercise, scenario)
            expected = 'aborted' if scenario == 'stop_midway' else 'completed'
            assert closed[0].status == expected
            assert final[0].overall == ('not_scored' if expected == 'aborted' else 'unknown')
            stem = f'{exercise}-{scenario}'
            with (args.out/(stem+'.jsonl')).open('w', encoding='utf-8') as out:
                for row in rows:
                    out.write(json.dumps(row, ensure_ascii=False)+'\n')
            reports.append({'exercise': exercise, 'scenario': scenario,
                            'status': closed[0].status, 'quality': asdict(final[0]),
                            'actual_audio_played': False, 'synthetic': True})
    for switch in (False, True):
        scenario = 'switch_set' if switch else 'pause_resume'
        rows = lifecycle_rows(config, switch)
        result = execute_stream(rows)
        closed = [r for r in result['reps'] if r.event_type == 'rep.closed']
        final = [q for q in result['qualities'] if q.stage == 'final']
        assert [r.status for r in closed] == ['completed', 'aborted', 'completed']
        assert len(final) == 3
        assert [r.completed_index for r in closed if r.status=='completed'] == ([1,1] if switch else [1,2])
        with (args.out/(scenario+'.jsonl')).open('w', encoding='utf-8') as out:
            for row in rows:
                out.write(json.dumps(row, ensure_ascii=False)+'\n')
        reports.append({'scenario':scenario, 'closed_statuses':[r.status for r in closed],
                        'final_count':len(final), 'synthetic':True, 'actual_audio_played':False})
    (args.out/'report.json').write_text(json.dumps(reports, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'cases': len(reports), 'all_passed': True}))


if __name__ == '__main__':
    main()
