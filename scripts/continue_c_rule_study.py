"""Existing-data development: scale candidates and explicit hard-case review.

The selected clips and reused-person results are development evidence, never an
unseen-person benchmark. No original label or V0.5 artifact is changed.
"""
import argparse
from collections import defaultdict
from dataclasses import replace
import itertools
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from movesight.coaching.config import load_config
from movesight.coaching.io import write_json
from movesight.coaching.public_sample import sha256
from movesight.coaching.research import _prepare, _cached
from movesight.coaching._core.rules import evaluate_checks
from run_c_candidate_study import sustained, metrics, PEOPLE, CALIBRATION
from prepare_c_pose_review import collect, render


def scale_features(rep):
    import numpy as np
    points=np.array([[(p.x*pose.meta.width,p.y*pose.meta.height,p.visibility)
                     if p else (np.nan,np.nan,0) for p in pose.landmarks] for pose,_ in rep.samples])
    xy=points[:,:,:2];vis=points[:,:,2]
    dist=lambda a,b:np.linalg.norm(xy[:,a]-xy[:,b],axis=1)
    ankles=abs(xy[:,28,0]-xy[:,27,0]);times=[p.meta.t_ms for p,_ in rep.samples]
    scales={'shoulder':(abs(xy[:,12,0]-xy[:,11,0]),(11,12)),
            'forearm':((dist(13,15)+dist(14,16))/2,(13,14,15,16)),
            'shin':((dist(25,27)+dist(26,28))/2,(25,26,27,28)),
            'foot':((dist(29,31)+dist(30,32))/2,(29,30,31,32)),
            'torso':((dist(11,23)+dist(12,24))/2,(11,12,23,24))}
    result={}
    for name,(scale,joints) in scales.items():
        valid=np.all(vis[:,list(set(joints+(27,28)))]>=.6,axis=1)&(scale>=5)&(ankles>=5)
        initial=list(range(min(5,len(xy))))
        if len(initial)<4 or not np.all(valid[initial]):result[name]=None;continue
        ratio=ankles/np.maximum(scale,1e-12);reference=float(np.median(ratio[initial]))
        values=1-ratio/reference;values[~valid]=np.nan
        result[name]=sustained(list(values),times,'max') if np.mean(valid)>=.75 else None
    return result


def knee_study(out):
    config=load_config(ROOT/'docs/C/evidence/research/selected_config.json')
    config=replace(config,rules=replace(config.rules,squat_knee_conservative_pass=True))
    reps,sources=_prepare(ROOT/'data/public/rehab26',list(PEOPLE),'reused_development_v060')
    rows=[]
    for rep,samples,close,ctx in _cached([r for r in reps if r.check=='squat_knee_alignment'],config):
        check=evaluate_checks(samples,close,ctx,config.rules)[0]
        rows.append({'rep_id':rep.identity,'person':rep.person,'camera':rep.camera,
                     'first':rep.first,'last':rep.last,'truth':rep.truth,'baseline':check.verdict,
                     'reason':check.reason_code,'features':scale_features(rep)})
    def judge(row,name,lo,hi):
        if row['baseline']=='fail':return 'fail'
        if row['reason'] not in (None,'UNRESOLVED_ALIGNMENT_DEVIATION','BORDERLINE_OR_UNSTABLE_EVIDENCE'):return 'unknown'
        value=row['features'][name]
        if value is None:return 'unknown'
        return 'fail' if value>=hi else row['baseline'] if value<=lo else 'unknown'
    grid=json.loads((ROOT/'configs/c_rule_research_v3_plan.json').read_text())['knee_candidates']['grid']
    def choose(data,name):
        trials=[{'lo':lo,'hi':hi,**metrics(data,[judge(r,name,lo,hi) for r in data])}
                for lo,hi in itertools.combinations(grid,2)]
        return max(trials,key=lambda r:(-r['fp'],r['tp'],-r['fn_pass'],r['coverage'],r['hi']-r['lo'])),trials
    report={};predictions=[]
    for name in rows[0]['features']:
        train=[r for r in rows if r['person'] in CALIBRATION];test=[r for r in rows if r['person'] not in CALIBRATION]
        winner,trials=choose(train,name);pred=[judge(r,name,winner['lo'],winner['hi']) for r in test]
        oof=[];folds=[]
        for person in PEOPLE:
            fit=[r for r in rows if r['person']!=person];query=[r for r in rows if r['person']==person]
            selected,_=choose(fit,name);values=[judge(r,name,selected['lo'],selected['hi']) for r in query]
            folds.append({'person':person,'lo':selected['lo'],'hi':selected['hi'],**metrics(query,values)})
            oof.extend((r,p) for r,p in zip(query,values))
        report[name]={'selected':winner,'trials':trials,'reused_test':metrics(test,pred),
                      'baseline':metrics(test,[r['baseline'] for r in test]),'lopo':metrics([r for r,p in oof],[p for r,p in oof]),'folds':folds}
        predictions.extend({'family':name,**{k:r[k] for k in ('rep_id','person','truth','baseline')},'prediction':p}
                           for r,p in zip(test,pred))
    out.mkdir(parents=True,exist_ok=False)
    for name,obj in [('features',rows),('report',report),('sources',sources),('predictions',predictions)]:write_json(out/(name+'.json'),obj)
    print(json.dumps({k:{f:v[f] for f in ('selected','reused_test','lopo')} for k,v in report.items()}))


def review_candidates(out):
    import numpy as np
    from movesight.coaching.geometry import angle_degrees
    old=json.loads((ROOT/'docs/C/evidence/v050/model_annotations_verified/review_manifest.json').read_text())
    identity=lambda r:(r['pose_file'],r['first'],r['last'])
    used={identity(r) for r in old['clips']}
    candidates,_=collect();groups=defaultdict(list);ranking=[]
    for r in candidates:
        if r['dataset']!='REHAB26' or identity(r) in used:continue
        array=np.load(ROOT/r['pose_file'],allow_pickle=False,mmap_mode='r')[r['first']:r['last']+1]
        meta=json.loads((ROOT/r['metadata_file']).read_text());xy=array[:,:,:2]*[meta['width'],meta['height']]
        if r['view']=='front':
            js=(23,24,25,26,27,28);valid=np.all(array[:,js,3]>=.6,axis=1)
            values=[]
            for f,ok in zip(xy,valid):
                a,b=angle_degrees(f[23],f[25],f[27]),angle_degrees(f[24],f[26],f[28])
                values.append(abs(a-b) if ok and a is not None and b is not None else float('nan'))
        else:
            left=float(np.median(array[:,[11,23],3]));right=float(np.median(array[:,[12,24],3]));js=(11,23) if left>=right else (12,24)
            valid=np.all(array[:,js,3]>=.6,axis=1);v=xy[:,js[0]]-xy[:,js[1]]
            angles=np.degrees(np.arctan2(v[:,0],-v[:,1]));initial=angles[:5]
            if len(initial)<4 or not np.all(valid[:5]):continue
            values=np.abs((angles-float(np.median(initial))+180)%360-180);values[~valid]=np.nan
        if np.mean(valid)<.75:continue
        score=sustained(values,[round((r['first']+i)*1000/30) for i in range(len(array))],'max')
        if score is None:continue
        item={**r,'selection_feature':float(score)};groups[(r['person'],r['view'])].append(item);ranking.append(item)
    selected=[max(items,key=lambda r:(r['selection_feature'],-r['first'])) for key,items in sorted(groups.items())]
    # Original-author knee failures not detected by V0.5; these are reviewed for
    # error morphology only, not relabeled to change the author benchmark.
    for miss in json.loads((ROOT/'docs/C/evidence/v050/miss_review.json').read_text()):
        if miss['check_id']!='squat_knee_alignment' or miss['candidate']=='fail':continue
        candidate=next(r for r in candidates if r['person']==miss['person'] and r['camera']==miss['camera'] and r['first']==miss['first'])
        selected.append({**candidate,'checks':['squat_knee_alignment'],'selection':'known V0.5 missed author failure'})
    out.mkdir(parents=True,exist_ok=False);records=[]
    for index,record in enumerate(selected,201):
        records.append(render(record,out,index));print('Rendered '+records[-1]['clip_id'],flush=True)
    write_json(out/'review_manifest.json',{'protocol':'model-visual-projection-v1','rubric_sha256':old['rubric_sha256'],
        'selection':'Highest sustained projected feature per person/check among unannotated squat clips, plus five known knee misses; exposed targeted development review',
        'selected_count':len(records),'all_source_frames_rendered':True,'candidates':ranking,'clips':records})
    print(json.dumps({'clips':len(records),'pages':sum(len(r['pages']) for r in records)}))


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('command',choices=('knee','review'));p.add_argument('--out',required=True,type=Path)
    a=p.parse_args();(knee_study if a.command=='knee' else review_candidates)(a.out)


if __name__=='__main__':main()
