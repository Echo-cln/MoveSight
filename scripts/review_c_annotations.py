"""Freeze source-backed model visual annotations, then measure rule agreement.

This is a proxy-reference study, never an author/human ground-truth benchmark.
The freeze command must finish before the compare command can read predictions.
"""
import argparse
from collections import Counter
from dataclasses import asdict, replace
from datetime import datetime, timezone
import json
from pathlib import Path
from statistics import median
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from movesight.contracts.models import (Boundary, EventMeta, FrameMeta, Landmark,
    MotionFrame, MotionResult, PoseFrame, RepEvent)
from movesight.coaching.config import CoachingConfig
from movesight.coaching.engine import RuleBasedCoachingEngine
from movesight.coaching.geometry import landmark_angle_degrees
from movesight.coaching.io import write_json, write_jsonl
from movesight.coaching.projection_audit import assess_projection
from movesight.coaching.public_sample import (PreparedRep, closed_event, sha256,
    write_csv, COLUMNS)
from movesight.coaching.runtime import FakeClock, SequentialIds

PROTOCOL = 'model-visual-projection-v1'
RUBRIC = ROOT / 'docs/C/09_投影标注规范.md'
EXTRA_COLUMNS = ('annotation_origin', 'evaluation_type', 'clip_id', 'source_first_frame',
    'source_last_frame', 'pose_file', 'pose_sha256', 'confidence', 'evidence_frames',
    'rationale', 'uncertainty', 'reviewed_pages', 'protocol')


def validate_dimension_metadata(clip):
    if 'metadata_file' not in clip:
        return
    if 'metadata_sha256' not in clip or 'metadata_dimensions' not in clip:
        raise ValueError('Dimension metadata must be bound by the review manifest')
    path=ROOT/clip['metadata_file']
    if sha256(path)!=clip['metadata_sha256']:
        raise ValueError('Dimension metadata hash mismatch')
    data=json.loads(path.read_text(encoding='utf-8'))
    if {k:data[k] for k in ('width','height')}!=clip['metadata_dimensions']:
        raise ValueError('Frozen dimension values mismatch')


def validate_annotations(manifest, annotations, review_dir, *, verify_files=True):
    if manifest['protocol'] != PROTOCOL or annotations['protocol'] != PROTOCOL:
        raise ValueError('Annotation protocol mismatch')
    if annotations['origin'] != 'model_visual_annotation' or annotations['evaluation_type'] != 'synthetic_proxy':
        raise ValueError('Model annotations must remain explicitly proxy references')
    clips = {c['clip_id']: c for c in manifest['clips']}
    if len(clips) != len(manifest['clips']):
        raise ValueError('Duplicate clip identity')
    expected = {(c['clip_id'], check) for c in clips.values() for check in c['checks']}
    seen = set()
    for row in annotations['annotations']:
        key = (row['clip_id'], row['check_id'])
        if key in seen or key not in expected:
            raise ValueError('Duplicate or unexpected annotation slot')
        seen.add(key)
        clip = clips[key[0]]
        if row['verdict'] not in ('pass', 'fail', 'unknown') or row['confidence'] not in ('low', 'medium', 'high'):
            raise ValueError('Unsupported verdict/confidence')
        if not row['rationale'].strip() or not row['uncertainty'].strip():
            raise ValueError('Rationale and limitations are required')
        pages = clip['pages']
        if row['reviewed_pages'] != [p['path'] for p in pages]:
            raise ValueError('All source-frame pages must be reviewed in order')
        if not row['evidence_frames'] or any(type(f) is not int or not clip['first'] <= f <= clip['last'] for f in row['evidence_frames']):
            raise ValueError('Evidence frame outside source interval')
    if seen != expected:
        raise ValueError('Missing annotation slots; do not turn missing labels into unknown')
    hashed = set()
    for clip in clips.values():
        if verify_files:
            validate_dimension_metadata(clip)
        cursor = clip['first']
        for page in clip['pages']:
            if page['first_frame'] != cursor or page['last_frame'] < cursor:
                raise ValueError('Review pages have missing/overlapping frames')
            cursor = page['last_frame'] + 1
            if verify_files and sha256(review_dir / page['path']) != page['sha256']:
                raise ValueError('Review page hash mismatch')
        if cursor != clip['last'] + 1 or clip['frame_count'] != cursor - clip['first']:
            raise ValueError('Review does not cover the complete source interval')
        if verify_files and clip['pose_file'] not in hashed:
            if sha256(ROOT / clip['pose_file']) != clip['pose_sha256']:
                raise ValueError('Source pose hash mismatch')
            hashed.add(clip['pose_file'])
    return clips


def freeze(review_dir, annotation_path, out):
    manifest = json.loads((review_dir / 'review_manifest.json').read_text(encoding='utf-8'))
    annotations = json.loads(annotation_path.read_text(encoding='utf-8'))
    validate_annotations(manifest, annotations, review_dir)
    if sha256(RUBRIC) != manifest['rubric_sha256']:
        raise ValueError('Rubric changed after rendering')
    out.mkdir(parents=True, exist_ok=False)
    write_json(out / 'annotations.json', annotations)
    write_json(out / 'review_manifest.json', manifest)
    write_json(out / 'freeze.json', {
        'frozen_at_utc': datetime.now(timezone.utc).isoformat(),
        'annotation_sha256': sha256(out / 'annotations.json'),
        'manifest_sha256': sha256(out / 'review_manifest.json'),
        'rubric_sha256': sha256(RUBRIC), 'source_review_dir': str(review_dir.resolve()),
        'annotation_origin': annotations['origin'], 'evaluation_type': 'synthetic_proxy',
        'rows': len(annotations['annotations']),
        'verdict_counts': dict(Counter(r['verdict'] for r in annotations['annotations'])),
        'this_command_performs_prediction_comparison': False,
        'prior_prediction_exposure': 'Not inferred by this command; see annotation exposure and preceding freeze records'})


def prepare_squat(clip, check):
    """Use raw points/visibility and the existing label-blind phase convention."""
    import numpy as np
    array = np.load(ROOT / clip['pose_file'], allow_pickle=False, mmap_mode='r')
    meta = json.loads((ROOT / clip['metadata_file']).read_text(encoding='utf-8'))
    width, height = meta['width'], meta['height']
    first, last = clip['first'], clip['last']
    left = float(np.nanmedian(array[first:last+1, [23, 25, 27], 3]))
    right = float(np.nanmedian(array[first:last+1, [24, 26, 28], 3]))
    side = 'left_side' if left >= right else 'right_side'
    view = side if clip['view'] == 'side' else 'front'
    joints = (23, 25, 27) if side == 'left_side' else (24, 26, 28)
    points = []; angles = []
    for row in array[first:last+1]:
        pts = tuple(Landmark(float(x), float(y), float(z), float(v), None)
            if all(np.isfinite(a) for a in (x, y, z, v)) and 0 <= v <= 1 else None
            for x, y, z, v in row)
        points.append(pts)
        group = [pts[j] for j in joints]
        angles.append(landmark_angle_degrees(*group, width, height)
            if all(p is not None and p.visibility >= .6 for p in group) else None)
    smooth = [median(v for v in angles[max(0, i-3):i+4] if v is not None)
        if any(v is not None for v in angles[max(0, i-3):i+4]) else None for i in range(len(angles))]
    bottom = min((i for i, v in enumerate(smooth) if v is not None), key=lambda i:smooth[i], default=None)
    identity = clip['clip_id']; samples = []; previous = None; phase_start = None
    for i, pts in enumerate(points):
        frame = first+i; t = round(frame*1000/30)
        frame_meta = FrameMeta('2.0.0', identity, frame, t, width, height, 1_000_000_000+t*1_000_000)
        phase = 'unknown' if bottom is None else 'turning' if abs(i-bottom)<=3 else 'lowering' if i<bottom else 'rising'
        if phase != previous:
            phase_start = None if phase == 'unknown' else t; previous = phase
        pose = PoseFrame(frame_meta, pts, 'tracked' if any(p is not None for p in pts) else 'no_person', view, 'manual', None, ())
        motion = MotionFrame(frame_meta, 1, 'set-'+identity, 'squat', phase, phase_start, identity,
            0, pose.tracking_status != 'no_person', (), None, None)
        samples.append((pose, motion))
    profile = 'squat_side_v1' if clip['view'] == 'side' else 'squat_front_v1'
    return PreparedRep(identity, clip['person'], clip['video_id'], clip['camera'],
        'model_reference_development', check, 'unknown', profile, view, first, last, tuple(samples), bottom)


def assess_squat(rep, config):
    clock = FakeClock(); engine = RuleBasedCoachingEngine(config, clock, SequentialIds('model-review'))
    ctx = rep.context(config); engine.reset(ctx); origin = clock.now_ns()+1_000_000_000
    for i, (old_pose, old_motion) in enumerate(rep.samples):
        clock.set_ns(origin+(old_pose.meta.t_ms-rep.start_ms)*1_000_000)
        meta = replace(old_pose.meta, captured_mono_ns=clock.now_ns())
        pose = replace(old_pose, meta=meta); motion = replace(old_motion, meta=meta)
        start = RepEvent(EventMeta('2.0.0', rep.identity+'-start', ctx.session_id, ctx.set_id, 1,
            rep.start_ms, clock.now_ns(), 'motion'), 'rep.started', rep.identity, 'squat', 1,
            'started', rep.start_ms, None, rep.first, None, None, None)
        engine.process(pose, MotionResult(motion, (start,) if i == 0 else ()), ctx)
    clock.set_ns(origin+(rep.end_ms-rep.start_ms)*1_000_000)
    output = engine.flush((closed_event(rep, clock),), Boundary(1, ctx.set_id, rep.end_ms, rep.last, 'stop'), ctx)
    final = next(q for q in output.quality_events if q.stage == 'final')
    check = next(c for c in final.checks if c.check_id == rep.check)
    return check.verdict, {'path':'canonical_C', 'reason':check.reason_code, 'quality_event':asdict(final),
        'adapter_bottom_index':rep.bottom_index, 'view':rep.view, 'config_hash':config.digest()}


def agreement(rows):
    known = [r for r in rows if r['reference'] != 'unknown']
    errors = [r for r in known if r['reference'] == 'fail']
    decided = [r for r in known if r['prediction'] != 'unknown']
    matches = sum(r['reference'] == r['prediction'] for r in decided)
    return {'rows':len(rows), 'reference_counts':dict(Counter(r['reference'] for r in rows)),
        'prediction_counts':dict(Counter(r['prediction'] for r in rows)),
        'confusion':dict(Counter(r['reference']+'->'+r['prediction'] for r in rows)),
        'reference_decided_rows':len(known), 'prediction_decided_on_reference_decided':len(decided),
        'coverage_on_decided_reference':len(decided)/len(known) if known else None,
        'selective_agreement':matches/len(decided) if decided else None,
        'error_recall_vs_model_reference':sum(r['prediction']=='fail' for r in errors)/len(errors) if errors else None,
        'false_passes_vs_model_reference':sum(r['prediction']=='pass' for r in errors),
        'false_fails_vs_model_reference':sum(r['prediction']=='fail' and r['reference']=='pass' for r in known),
        'unknown_reference_rule_decisions':sum(r['reference']=='unknown' and r['prediction']!='unknown' for r in rows)}


def compare(frozen, out, review=None):
    import numpy as np
    lock = json.loads((frozen / 'freeze.json').read_text())
    for file, key in (('annotations.json','annotation_sha256'), ('review_manifest.json','manifest_sha256')):
        if sha256(frozen/file) != lock[key]:
            raise ValueError('Frozen annotation/manifest changed')
    if sha256(RUBRIC) != lock['rubric_sha256']:
        raise ValueError('Frozen rubric changed')
    annotations = json.loads((frozen/'annotations.json').read_text(encoding='utf-8'))
    manifest = json.loads((frozen/'review_manifest.json').read_text(encoding='utf-8'))
    clips = validate_annotations(manifest, annotations, review or Path(lock['source_review_dir']))
    out.mkdir(parents=True, exist_ok=False)
    base = CoachingConfig()
    cfg = replace(base, rules=replace(base.rules, experimental_rules_enabled=True),
        feedback=replace(base.feedback, voice_enabled=False))
    labels=[]; predictions=[]; diagnostics=[]; cache={}
    for row in annotations['annotations']:
        clip = clips[row['clip_id']]; check=row['check_id']
        if clip['dataset'] == 'REHAB26':
            verdict, detail = assess_squat(prepare_squat(clip, check), cfg)
        else:
            if clip['clip_id'] not in cache:
                data = np.load(ROOT/clip['pose_file'], allow_pickle=False, mmap_mode='r')
                cache[clip['clip_id']] = assess_projection(data[clip['first']:clip['last']+1], clip['first'], cfg.rules)
            result = cache[clip['clip_id']]; name='range' if check=='pushup_range' else 'trunk'
            sides = {side:r['checks'][name] for side,r in result['sides'].items()}
            verdicts = {r['verdict'] for r in sides.values()}
            verdict = next(iter(verdicts)) if len(verdicts)==1 else 'unknown'
            detail = {'path':'mocap_projection_only', 'reason':'SIDE_DISAGREEMENT' if len(verdicts)>1 else None, 'sides':sides}
        common = {'session_id':clip['clip_id'], 'set_id':'set-'+clip['clip_id'], 'rep_id':clip['clip_id'],
            'check_id':check, 'start_ms':round(clip['first']*1000/30), 'end_ms':round((clip['last']+1)*1000/30),
            'participant_id':clip['person'], 'split':'model_reference_development', 'exercise_id':clip['exercise_id'],
            'view':clip['view'], 'source_video_id':clip['video_id'], 'data_version':clip['dataset']+'-locked',
            'profile_id':('squat_side_v1' if clip['view']=='side' else 'squat_front_v1') if clip['dataset']=='REHAB26' else 'rehab24_per_check_projection_v1',
            'check_version':'1.1.0',
            'interval_kind':'rep_boundary', 'annotation_origin':'model_visual_annotation', 'evaluation_type':'synthetic_proxy',
            'clip_id':clip['clip_id'], 'source_first_frame':clip['first'], 'source_last_frame':clip['last'],
            'pose_file':clip['pose_file'], 'pose_sha256':clip['pose_sha256'], 'protocol':PROTOCOL}
        labels.append({**common, 'verdict':row['verdict'], 'annotator':annotations['annotator'],
            **{key:json.dumps(row[key], ensure_ascii=False) if isinstance(row[key], list) else row[key]
               for key in ('confidence','evidence_frames','rationale','uncertainty','reviewed_pages')}})
        predictions.append({**common, 'verdict':verdict})
        diagnostics.append({**common, 'reference':row['verdict'], 'prediction':verdict, **detail})
    write_csv(out/'labels.csv', labels, (*COLUMNS,*EXTRA_COLUMNS))
    write_csv(out/'predictions.csv', predictions, (*COLUMNS,*EXTRA_COLUMNS))
    write_jsonl(out/'diagnostics.jsonl', diagnostics)
    write_json(out/'config.json', cfg.to_dict())
    report = {'evaluation_type':'synthetic_proxy', 'freeze_sha256':sha256(frozen/'freeze.json'),
        'annotation_sha256':lock['annotation_sha256'], 'thresholds_tuned_to_model_labels':False,
        'by_check':{check:agreement([r for r in diagnostics if r['check_id']==check]) for check in sorted({r['check_id'] for r in diagnostics})},
        'limitations':['Agreement with model visual labels, not independent human/author accuracy',
            'Same source poses inform labels and rule features; executor previously saw project rules',
            'No negative examples for a check means its error recall is unmeasured, never 100%',
            'Incline push-ups use motion-capture projection only, without invented visibility',
            'Source repetition bounds and fixed geometry phases replace actual B input; D not tested']}
    write_json(out/'report.json', report)
    print(json.dumps(report, ensure_ascii=True))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest='command', required=True)
    p=sub.add_parser('freeze'); p.add_argument('--review', type=Path, required=True)
    p.add_argument('--annotations', type=Path, required=True); p.add_argument('--out', type=Path, required=True)
    p=sub.add_parser('compare'); p.add_argument('--frozen', type=Path, required=True); p.add_argument('--out', type=Path, required=True)
    p.add_argument('--review', type=Path, help='Location of the original hashed review pages on this machine')
    args=parser.parse_args()
    if args.command=='freeze': freeze(args.review, args.annotations, args.out)
    else: compare(args.frozen, args.out, args.review)


if __name__ == '__main__':
    main()
