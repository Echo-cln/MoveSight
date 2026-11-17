"""Paired B before/after replay on identical A observations and visual labels.

No footage/landmarks are uploaded. References must declare their rater; this
tool never relabels an assistant review as independent human ground truth.
"""
import argparse
from collections import Counter
from dataclasses import asdict,replace
import importlib
from hashlib import sha256
import json
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from movesight.contracts import PoseFrame,Boundary,AnalysisContext
from movesight.contracts.validation import validate_pair,EventLedger
from movesight.coaching.io import decode
from movesight.motion import BaselineMotionEngine
from movesight.motion.geometry import select_signal
from movesight.motion.synthetic import demo_context
from movesight.coaching import RuleBasedCoachingEngine
from movesight.coaching.config import CoachingConfig
from movesight.coaching.runtime import FakeClock
from movesight.motion.evaluate import match_cycles


def replay(engine_type,poses,exercise, *, stride=1,coaching=False,config=None):
    poses=poses[::stride]
    ctx=replace(demo_context(exercise),session_id=poses[0].meta.session_id,set_id='real-evaluation',config_hash='paired-replay')
    clock=FakeClock()
    engine=engine_type(config=config,clock_ns=clock.now_ns)
    engine.reset(ctx)
    c=RuleBasedCoachingEngine(CoachingConfig(),clock=clock) if coaching else None
    if c:c.reset(ctx)
    reasons,phases,candidates=Counter(),Counter(),Counter()
    events,qualities,trace=[],[],[]
    ledger=EventLedger()
    for original in poses:
        # Only a process-local clock mapping. Source id, frame id, PTS, view,
        # tracking status, landmarks and A reason codes remain unchanged.
        now=1_000_000_000+original.meta.t_ms*1_000_000
        pose=replace(original,meta=replace(original.meta,captured_mono_ns=now))
        clock.set_ns(now+1000)
        result=engine.process(pose,ctx)
        validate_pair(pose,result,AnalysisContext(ctx.context_rev,ctx))
        if c:qualities.extend(c.process(pose,result,ctx).quality_events)
        for event in result.rep_events:
            assert ledger.accept(event)
        events.extend(result.rep_events)
        reasons.update(result.state.reason_codes)
        phases[result.state.phase]+=1
        candidates[result.state.candidate_exercise_id or 'none']+=1
        signal=select_signal(pose,exercise,.5,.5)
        row=dict(frame_id=pose.meta.frame_id,t_ms=pose.meta.t_ms,angle_deg=signal[1] if signal else None,
                 tracking_status=pose.tracking_status,A_reason_codes=list(pose.reason_codes),
                 phase=result.state.phase,completed=result.state.completed_reps,can_count=result.state.can_count,
                 reason_codes=list(result.state.reason_codes),candidate=result.state.candidate_exercise_id)
        if hasattr(engine,'diagnostics'):row['B_diagnostics']=engine.diagnostics()
        trace.append(row)
    last=poses[-1].meta
    boundary=Boundary(ctx.context_rev,ctx.set_id,last.t_ms,last.frame_id,'stop')
    clock.set_ns(1_000_000_000+last.t_ms*1_000_000+10000)
    tail=engine.flush(boundary,ctx)
    for event in tail:assert ledger.accept(event)
    events.extend(tail)
    if c:qualities.extend(c.flush(tail,boundary,ctx).quality_events)
    closed=[e for e in events if e.event_type=='rep.closed']
    completed=[e for e in closed if e.status=='completed']
    return dict(completed=len(completed),attempts=engine.attempt_count,reason_frames=dict(reasons),phase_frames=dict(phases),
                candidate_frames=dict(candidates),first_candidate_ms=next((r['t_ms'] for r in trace if r['candidate']),None),
                closures=[asdict(e) for e in closed],motion_config=asdict(engine.config),
                quality_final=dict(Counter(q.overall for q in qualities if q.stage=='final'))),trace


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest',required=True,type=Path)
    parser.add_argument('--baseline-ref',default='295bfaefbdc1d79abb6c80a0a912dc893c425984')
    parser.add_argument('--out',required=True,type=Path)
    args=parser.parse_args()
    if args.out.exists():parser.error('Output must be a new directory')
    manifest=json.loads(args.manifest.read_text(encoding='utf-8-sig'))
    if manifest.get('synthetic') is not False or not manifest.get('label_type') or type(manifest.get('human_verified')) is not bool:
        parser.error('Declare source/rater, synthetic=false and human_verified explicitly')
    args.out.mkdir(parents=True)
    reports=[]
    with tempfile.TemporaryDirectory(prefix='movesight-b-before-') as directory:
        package=Path(directory)/'before_motion'
        package.mkdir()
        (package/'__init__.py').write_text('',encoding='utf-8')
        for name in ('engine.py','geometry.py','candidate.py'):
            source=subprocess.check_output(['git','show',args.baseline_ref+':src/movesight/motion/'+name],cwd=ROOT)
            (package/name).write_bytes(source)
        sys.path.insert(0,directory)
        Before=importlib.import_module('before_motion.engine').BaselineMotionEngine
        try:
            for case in manifest['clips']:
                pose_file=(args.manifest.parent/case['poses']).resolve()
                digest=sha256(pose_file.read_bytes()).hexdigest()
                if digest!=case['poses_sha256']:raise ValueError('Pose file hash mismatch: '+case['id'])
                poses=[decode(PoseFrame,json.loads(line)) for line in pose_file.read_text(encoding='utf-8').splitlines() if line.strip()]
                if not poses or any(p.view!=case['view'] for p in poses):raise ValueError('Confirm actual selected view: '+case['id'])
                before,btrace=replay(Before,poses,case['exercise'])
                OldConfig=importlib.import_module('before_motion.engine').MotionConfig
                enabled,_=replay(Before,poses,case['exercise'],config=OldConfig(suggest_actions=True))
                after,atrace=replay(BaselineMotionEngine,poses,case['exercise'],coaching=True)
                for name,rows in [('before',btrace),('after',atrace)]:
                    (args.out/(case['id']+'-'+name+'.jsonl')).write_text(''.join(json.dumps(r,allow_nan=False)+'\n' for r in rows),encoding='utf-8')
                truth=case['reps']
                report=dict(case=case,frames=len(poses),A_status=dict(Counter(p.tracking_status for p in poses)),
                    A_reasons=dict(Counter(code for p in poses for code in p.reason_codes)),before=before,after=after,
                    before_candidate_explicitly_enabled=dict(candidate_frames=enabled['candidate_frames'],first_candidate_ms=enabled['first_candidate_ms']))
                for name,value in [('before',before),('after',after)]:
                    predicted=[(e['start_ms'],e['end_ms']) for e in value['closures'] if e['status']=='completed']
                    pairs=match_cycles(predicted,truth)
                    value.update(reference_count=len(truth),absolute_count_error=abs(len(predicted)-len(truth)),
                        matched_cycles=len(pairs),unmatched_predictions=len(predicted)-len(pairs),missed_reference_cycles=len(truth)-len(pairs),
                        mean_start_error_ms=statistics.mean(abs(predicted[i][0]-truth[j][0]) for i,j in pairs) if pairs else None,
                        mean_end_error_ms=statistics.mean(abs(predicted[i][1]-truth[j][1]) for i,j in pairs) if pairs else None)
                # Temporal sampling perturbations are derivative stress checks,
                # not additional independent real videos or new truth labels.
                report['sampling_stress']={}
                for stride in (2,3,5,10):
                    result,_=replay(BaselineMotionEngine,poses,case['exercise'],stride=stride)
                    report['sampling_stress'][str(stride)]=dict(count=result['completed'],reason_frames=result['reason_frames'])
                reports.append(report)
        finally:
            sys.path.remove(directory)
    report=dict(baseline_ref=args.baseline_ref,current_ref=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
                label_type=manifest['label_type'],human_verified=manifest['human_verified'],synthetic=False,
                clock_policy='explicit_offline_rebased_clock_not_live_latency',clips=reports)
    (args.out/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')
    print(json.dumps([dict(id=r['case']['id'],reference=len(r['case']['reps']),before=r['before']['completed'],after=r['after']['completed']) for r in reports]))


if __name__=='__main__':
    main()
