"""Fixed-parameter new-record squat probe on motion-capture projections only."""
import argparse
import csv
from dataclasses import asdict, replace
from datetime import datetime, timezone
import json
from math import hypot
from pathlib import Path
from statistics import median
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from movesight.coaching.config import RuleSettings
from movesight.coaching.geometry import angle_degrees
from movesight.coaching.io import write_json
from movesight.coaching.public_sample import sha256
from movesight.coaching._core.rules.side_view import _Observation, _stable, _sustained_extreme
from prepare_c_pose_review import render
from review_c_annotations import validate_annotations, agreement
from c_research_integrity import verify_pre_download_lock, verify_execution_lock

PLAN=ROOT/'configs/c_rehab24_frozen_transfer_plan.json'
POSE=ROOT/'data/public/rehab24_transfer/poses/Ex6/PM_126-c18-30fps.npy'


def source_rows():
    with (ROOT/'data/public/rehab24/Segmentation.csv').open(encoding='utf-8-sig',newline='') as handle:
        return [r for r in csv.DictReader(handle,delimiter=';') if r['video_id']=='PM_126']


def prepare(out):
    out.mkdir(parents=True,exist_ok=False);clips=[]
    for row in source_rows():
        if row['cam17_orientation']!='front': continue
        number=int(row['repetition_number'])
        record={'dataset':'REHAB24','person':'7','camera':18,'view':'side','video_id':'PM_126',
            'first':int(row['first_frame']),'last':int(row['last_frame']),
            'pose_file':str(POSE.relative_to(ROOT)).replace('\\','/'),'exercise_id':'squat',
            'checks':['squat_depth'],'role':'support' if number<=2 else 'query'}
        clips.append(render(record,out,100+number));print(clips[-1]['clip_id'],flush=True)
    write_json(out/'review_manifest.json',{'protocol':'model-visual-projection-v1',
        'rubric_source':str(PLAN.relative_to(ROOT)).replace('\\','/'),'rubric_sha256':sha256(PLAN),
        'clips':clips,'selected_count':len(clips),'selected_check_slots':len(clips),
        'all_source_frames_rendered':True,'unsupported_half_profile_reps':10,
        'exposure':'Overall author correctness was read before visual inspection; not blinded'})


def freeze(review,annotations,out):
    manifest=json.loads((review/'review_manifest.json').read_text(encoding='utf-8'))
    labels=json.loads(annotations.read_text(encoding='utf-8'))
    validate_annotations(manifest,labels,review)
    if manifest['rubric_sha256']!=sha256(PLAN): raise ValueError('Transfer rubric changed')
    out.mkdir(parents=True,exist_ok=False)
    write_json(out/'annotations.json',labels);write_json(out/'review_manifest.json',manifest)
    write_json(out/'freeze.json',{'frozen_at_utc':datetime.now(timezone.utc).isoformat(),
        'annotation_sha256':sha256(out/'annotations.json'),'manifest_sha256':sha256(out/'review_manifest.json'),
        'plan_sha256':sha256(PLAN),'source_review_dir':str(review.resolve()),'evaluation_type':'synthetic_proxy',
        'segmentation_sha256':sha256(ROOT/'data/public/rehab24/Segmentation.csv'),
        'this_command_performs_prediction_comparison':False,
        'prior_prediction_exposure':'Not inferred by this command; consult annotation and original freeze records'})


def geometry(frames,first,joints,settings):
    angles=[angle_degrees(*(tuple(frame[j]) for j in joints)) for frame in frames]
    smooth=[median(v for v in angles[max(0,i-3):i+4] if v is not None)
        if any(v is not None for v in angles[max(0,i-3):i+4]) else None for i in range(len(angles))]
    bottom=min((i for i,v in enumerate(smooth) if v is not None),key=lambda i:smooth[i],default=None)
    rows=[];spans=[]
    for i,(frame,value) in enumerate(zip(frames,angles)):
        phase='unknown' if bottom is None else 'turning' if abs(i-bottom)<=3 else 'lowering' if i<bottom else 'rising'
        row=_Observation(i,round((first+i)*1000/30),phase,value,None,tuple(joints),None)
        rows.append(row)
        hip,_,ankle=(frame[j] for j in joints)
        span=hypot(*(hip-ankle)) if value is not None else None
        spans.append(replace(row,angle=span))
    edge=max(settings.min_valid_samples+1,int(len(spans)*.2))
    edges=[replace(r,angle=None) if r.phase in ('turning','unknown') else r for r in spans]
    values=[_sustained_extreme(edges[:edge],settings,mode='max'),_sustained_extreme(edges[-edge:],settings,mode='max')]
    extension=max((v for v in values if v is not None),default=None)
    minimum=_sustained_extreme([r for r in spans if r.phase=='turning'],settings,mode='min')
    excursion=max(0,1-minimum/extension) if extension is not None and extension>=5 and minimum is not None else None
    return rows,spans,extension,excursion,bottom


def decide(rows,low,high,settings):
    turning=[r for r in rows if r.phase=='turning']
    valid=[r for r in turning if r.angle is not None]
    if not turning or len(valid)<settings.min_valid_samples or len(valid)/len(turning)<settings.min_valid_coverage:
        return 'unknown'
    if _stable(turning,lambda v:v<=low,settings): return 'pass'
    boundaries=[turning[0].t_ms,*[r.t_ms for r in valid],turning[-1].t_ms+33]
    if max(b-a for a,b in zip(boundaries,boundaries[1:]))>settings.stable_window_ms: return 'unknown'
    if _stable(turning,lambda v:v>=high,settings) and sum(r.angle>=high for r in valid)/len(valid)>=settings.min_valid_coverage:
        return 'fail'
    return 'unknown'


def compare(frozen,out,review=None):
    import numpy as np
    evidence=ROOT/'docs/C/evidence/v050'
    settings=RuleSettings(experimental_rules_enabled=True)
    historical_count=verify_pre_download_lock(evidence/'transfer_pre_download_lock.json')
    executable_count=verify_execution_lock(evidence/'transfer_execution_lock.json',asdict(settings))
    plan=json.loads(PLAN.read_text());lock=json.loads((frozen/'freeze.json').read_text())
    for file,key in [('annotations.json','annotation_sha256'),('review_manifest.json','manifest_sha256')]:
        if sha256(frozen/file)!=lock[key]: raise ValueError('Frozen labels changed')
    if sha256(PLAN)!=lock['plan_sha256']: raise ValueError('Frozen transfer plan changed')
    if sha256(ROOT/'data/public/rehab24/Segmentation.csv')!=lock['segmentation_sha256']:
        raise ValueError('Source segmentation changed')
    manifest=json.loads((frozen/'review_manifest.json').read_text())
    labels=json.loads((frozen/'annotations.json').read_text())
    clips=validate_annotations(manifest,labels,review or Path(lock['source_review_dir']))
    truths={r['clip_id']:r['verdict'] for r in labels['annotations']}
    out.mkdir(parents=True,exist_ok=False)
    array=np.load(POSE,allow_pickle=False)
    if array.ndim!=3 or array.shape[1:]!=(26,2): raise ValueError('Expected projected 26-joint pixel poses')
    all_rows=source_rows();prepared={};refs={};support=[]
    for r in all_rows:
        if r['mocap_erroneous']!='0': raise ValueError('Unexpected mocap error')
        if r['cam17_orientation']!='front': continue
        number=int(r['repetition_number']);first,last=int(r['first_frame']),int(r['last_frame'])
        if not 0<=first<=last<len(array): raise ValueError('Source bounds outside recording')
        for side,joints in plan['joints'].items():
            prepared[(number,side)]=geometry(array[first:last+1],first,joints,settings)
        if number<=2:
            if r['correctness']!='1': raise ValueError('Support must be author-confirmed correct')
            support.append(number)
    for side in plan['joints']:
        values=[prepared[(n,side)][3] for n in support]
        refs[side]=sum(values)/len(values) if len(values)==2 and all(v is not None and v>.03 for v in values) else None
    details=[];bounds=plan['thresholds']
    for source in all_rows:
        number=int(source['repetition_number']);clip_id=f'pose-{100+number:03d}'
        if number in support: continue
        common={'clip_id':clip_id,'participant_id':'7','first':int(source['first_frame']),
            'last':int(source['last_frame']),'author_overall':'pass' if source['correctness']=='1' else 'fail',
            'reference':truths.get(clip_id,'unknown'),'reference_origin':'model_visual_annotation' if clip_id in truths else 'not_annotated_unsupported_view'}
        if source['cam17_orientation']!='front':
            details.append({**common,'baseline':'unknown','prediction':'unknown','reason':'UNSUPPORTED_HALF_PROFILE'});continue
        sides={}
        for side in plan['joints']:
            rows,spans,extension,excursion,bottom=prepared[(number,side)]
            base=decide(rows,bounds['knee_pass_max_deg'],bounds['knee_fail_min_deg'],settings)
            ref=refs[side]
            if ref is None or extension is None or extension<5:
                pred='unknown'
            else:
                deficits=[replace(r,angle=1-max(0,1-r.angle/extension)/ref) if r.angle is not None else r for r in spans]
                pred=decide(deficits,bounds['personal_deficit_pass_max'],bounds['personal_deficit_fail_min'],settings)
            sides[side]={'baseline':base,'prediction':pred,'reference_excursion':ref,
                'observed_excursion':excursion,'extension_px':extension,'bottom_source_frame':common['first']+bottom if bottom is not None else None}
        merged={}
        for field in ('baseline','prediction'):
            values={r[field] for r in sides.values()};merged[field]=next(iter(values)) if len(values)==1 else 'unknown'
        details.append({**common,**merged,'sides':sides})
    profile=[r for r in details if 'sides' in r]
    author_association={}
    for variant in ('baseline','prediction'):
        values=agreement([{**r,'reference':r['author_overall'],'prediction':r[variant]} for r in profile])
        author_association[variant]={k.replace('model_reference','author_overall'):v for k,v in values.items()}
    report={'scope':'New recording, unseen REHAB24 participant ID; cross-dataset identity disjointness unverified',
        'pre_download_lock_entries_verified':historical_count,
        'execution_lock_files_verified':executable_count,
        'execution_lock_sha256':sha256(evidence/'transfer_execution_lock.json'),
        'execution_lock_scope':'Post-audit reproducibility guard, not retroactive pre-inspection code freezing',
        'evaluation_types':{'model_reference_agreement':'synthetic_proxy','author_overall_association_not_depth_accuracy':'real_gt_overall_association'},
        'canonical_C_evaluated':False,'visibility_invented':False,'thresholds_retuned':False,
        'plan_sha256':sha256(PLAN),'pose_sha256':sha256(POSE),'annotation_sha256':lock['annotation_sha256'],
        'support_reps':support,'support_in_query_metrics':False,'references':refs,'profile_queries':len(profile),
        'unsupported_half_profile_queries':len(details)-len(profile),
        'model_reference_agreement':{variant:agreement([{**r,'prediction':r[variant]} for r in profile]) for variant in ('baseline','prediction')},
        'author_overall_association_not_depth_accuracy':author_association,
        'details':details,
        'limitations':['No per-check author error truth; AI labels are non-blind synthetic_proxy references',
            'Mocap geometry only; no MediaPipe visibility, actual B segmentation, or D execution',
            'Single new record/participant ID does not establish population generalization']}
    write_json(out/'report.json',report);print(json.dumps({k:v for k,v in report.items() if k!='details'}))


def main():
    parser=argparse.ArgumentParser(description=__doc__);sub=parser.add_subparsers(dest='command',required=True)
    p=sub.add_parser('prepare');p.add_argument('--out',type=Path,required=True)
    p=sub.add_parser('freeze');p.add_argument('--review',type=Path,required=True);p.add_argument('--annotations',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    p=sub.add_parser('compare');p.add_argument('--frozen',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    p.add_argument('--review',type=Path,help='Location of the original hashed review pages on this machine')
    args=parser.parse_args()
    if args.command=='prepare': prepare(args.out)
    elif args.command=='freeze': freeze(args.review,args.annotations,args.out)
    else: compare(args.frozen,args.out,args.review)


if __name__=='__main__': main()
