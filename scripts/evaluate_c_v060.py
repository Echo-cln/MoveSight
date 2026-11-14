"""Compare declared development candidates with immutable model references.

No thresholds are accepted as fitness standards. Old and newly enriched rows
are reported separately, including decisions against unknown references.
"""
import argparse
import csv
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from movesight.coaching.config import CoachingConfig
from movesight.coaching.io import write_json,write_jsonl
from movesight.coaching.projection_audit import assess_projection
from movesight.coaching.public_sample import sha256
from review_c_annotations import validate_annotations,prepare_squat,assess_squat,agreement


def evaluate_sets(sets,out):
    import numpy as np
    base=CoachingConfig();base=replace(base,rules=replace(base.rules,experimental_rules_enabled=True),
                                     feedback=replace(base.feedback,voice_enabled=False))
    variants={'legacy':base}
    plan=json.loads((ROOT/'configs/c_rule_research_v3_plan.json').read_text())
    for ratio in plan['projection_gate']['ratio_grid']:
        variants[f'observable_{ratio:g}']=replace(base,rules=replace(base.rules,projection_observability_enabled=True,min_angle_segment_ratio=ratio))
    # Explicit exploratory thresholds; these are not promoted automatically.
    for bound in (155,160):
        variants[f'trunk_fail_{bound}']=replace(base,rules=replace(base.rules,projection_observability_enabled=True,pushup_trunk_fail_max_deg=bound))
    for bound in (10,15,20):
        variants[f'torso_pass_{bound}']=replace(base,rules=replace(base.rules,squat_torso_pass_max_deg=bound))
    results={};all_rows=[];prepared={};arrays={}
    for group,(frozen,review) in sets.items():
        lock=json.loads((frozen/'freeze.json').read_text())
        for name,key in [('annotations.json','annotation_sha256'),('review_manifest.json','manifest_sha256')]:
            if sha256(frozen/name)!=lock[key]:raise ValueError('Frozen input changed: '+name)
        labels=json.loads((frozen/'annotations.json').read_text(encoding='utf-8'))
        manifest=json.loads((frozen/'review_manifest.json').read_text(encoding='utf-8'))
        if sha256(ROOT/'docs/C/09_投影标注规范.md')!=lock['rubric_sha256']:raise ValueError('Rubric changed')
        clips=validate_annotations(manifest,labels,review)
        results[group]={}
        for variant,config in variants.items():
            rows=[]
            for label in labels['annotations']:
                check=label['check_id'];clip=clips[label['clip_id']]
                if check=='squat_knee_alignment':continue # morphology notes do not replace author truth
                key=(group,clip['clip_id'],check)
                if clip['dataset']=='REHAB26':
                    if key not in prepared:prepared[key]=prepare_squat(clip,check)
                    verdict,detail=assess_squat(prepared[key],config)
                else:
                    if clip['pose_file'] not in arrays:arrays[clip['pose_file']]=np.load(ROOT/clip['pose_file'],allow_pickle=False,mmap_mode='r')
                    result=assess_projection(arrays[clip['pose_file']][clip['first']:clip['last']+1],clip['first'],config.rules)
                    name='range' if check=='pushup_range' else 'trunk'
                    sides={s:r['checks'][name] for s,r in result['sides'].items()};votes={r['verdict'] for r in sides.values()}
                    verdict=next(iter(votes)) if len(votes)==1 else 'unknown';detail={'path':'mocap_projection_only','sides':sides}
                rows.append({'group':group,'variant':variant,'clip_id':clip['clip_id'],'person':clip['person'],
                             'check_id':check,'reference':label['verdict'],'prediction':verdict,'detail':detail})
            results[group][variant]={check:agreement([r for r in rows if r['check_id']==check]) for check in sorted({r['check_id'] for r in rows})}
            all_rows+=rows
    out.mkdir(parents=True,exist_ok=False)
    old_path=ROOT/'docs/C/evidence/v050/model_agreement_verified/predictions.csv'
    with old_path.open(encoding='utf-8-sig',newline='') as source:
        old={(r['clip_id'],r['check_id']):r['verdict'] for r in csv.DictReader(source)}
    current={(r['clip_id'],r['check_id']):r['prediction'] for r in all_rows
             if r['group']=='original_56' and r['variant']=='legacy'}
    if current!=old:raise ValueError('Legacy model-reference verdicts changed')
    write_json(out/'report.json',{'status':'exposed model-reference development; not independent accuracy','results':results})
    write_jsonl(out/'predictions.jsonl',all_rows)
    write_json(out/'configs.json',{key:cfg.to_dict() for key,cfg in variants.items()})
    write_json(out/'sources.json',{name:{'frozen':str(path),'review':str(review),'freeze_sha256':sha256(path/'freeze.json')}
                                  for name,(path,review) in sets.items()})
    source_paths=list((ROOT/'src/movesight/coaching').rglob('*.py'))+list((ROOT/'src/movesight/contracts').rglob('*.py'))
    source_paths += [ROOT/'scripts'/name for name in ('evaluate_c_v060.py','continue_c_rule_study.py',
                     'review_c_annotations.py','prepare_c_pose_review.py','run_c_candidate_study.py')]
    source_paths += [ROOT/'configs/c_rule_research_v3_plan.json']
    write_json(out/'execution_sources.json',{'digest_format':'sha256 of UTF-8 text with LF line endings',
        'files':{p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_text(encoding='utf-8').encode('utf-8')).hexdigest()
                 for p in sorted(source_paths)}})
    write_json(out/'baseline_regression.json',{'verdict_rows':len(current),'all_match':True,
        'historical_predictions_sha256':sha256(old_path),'scope':'verdict identities only; not identical config hashes'})
    print(json.dumps({'groups':list(results),'variants':len(variants),'rows':len(all_rows)}))


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True)
    p.add_argument('--original-review',type=Path,default=ROOT/'outputs/c_pose_review_v1')
    p.add_argument('--supplemental-frozen',type=Path,default=ROOT/'docs/C/evidence/v060/supplemental_annotations')
    p.add_argument('--supplemental-review',type=Path,default=ROOT/'outputs/c_v060_review')
    a=p.parse_args();evaluate_sets({'original_56':(ROOT/'docs/C/evidence/v050/model_annotations_verified',a.original_review),
                                  'enriched_10':(a.supplemental_frozen,a.supplemental_review)},a.out)


if __name__=='__main__':main()
