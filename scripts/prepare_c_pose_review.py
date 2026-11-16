"""Create full-frame, prediction-free review pages from existing real poses."""
import argparse
import csv
import json
import math
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from movesight.coaching.io import write_json
from movesight.coaching.public_sample import sha256


def raw_rows(path):
    with path.open(encoding='utf-8-sig',newline='') as handle:
        return list(csv.DictReader(handle,delimiter=';'))


def choose(rows):
    ordered=sorted(rows,key=lambda r:(r['first'],r['camera']))
    return [ordered[i] for i in sorted({len(ordered)//3,2*len(ordered)//3})]


def collect():
    groups={};candidates=[]
    root=ROOT/'data/public/rehab26'
    for r in raw_rows(root/'Segmentation.csv'):
        if r['exercise_id']!='6' or float(r['person_orientation']) not in (0,90):
            continue
        for camera in (1,3):
            view='front' if abs((0 if camera==1 else 90)-float(r['person_orientation']))==0 else 'side'
            record={'dataset':'REHAB26','person':r['person'],'camera':camera,'view':view,
                'video_id':r['video_id'],'first':int(r['first_frame']),'last':int(r['last_frame']),
                'pose_file':f'data/public/rehab26/poses/mediapipe/ex6/{r["video_id"]}_cam{camera}_2d.npy',
                'metadata_file':f'data/public/rehab26/metadata/{r["video_id"]}_cam{camera}.json',
                'exercise_id':'squat','checks':['squat_symmetry' if view=='front' else 'squat_torso_control']}
            candidates.append(record);groups.setdefault((r['person'],view),[]).append(record)
    selected=[r for key in sorted(groups) for r in choose(groups[key])]
    plan=json.loads((ROOT/'configs/c_rehab24_audit_plan.json').read_text())
    groups={}
    for r in raw_rows(ROOT/'data/public/rehab24/Segmentation.csv'):
        if r['video_id'] not in plan['recordings']:
            continue
        if r['mocap_erroneous']!='0' or r['cam17_orientation']!='profile':
            raise ValueError('Author recording quality differs from locked plan')
        record={'dataset':'REHAB24','person':r['person_id'],'camera':17,'view':'side',
            'video_id':r['video_id'],'first':int(r['first_frame']),'last':int(r['last_frame']),
            'pose_file':f'data/public/rehab24/poses/Ex3/{r["video_id"]}-c17-30fps.npy',
            'exercise_id':'incline_pushup','checks':['pushup_range','pushup_trunk_control']}
        candidates.append(record);groups.setdefault(r['video_id'],[]).append(record)
    selected += [r for key in sorted(groups) for r in choose(groups[key])]
    return candidates,selected


def render(record,out,index):
    import numpy as np
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    path=ROOT/record['pose_file']
    array=np.load(path,allow_pickle=False,mmap_mode='r')
    first,last=record['first'],record['last']
    if not 0<=first<=last<len(array):
        raise ValueError('Annotation outside pose recording')
    clip=np.array(array[first:last+1])
    if record['dataset']=='REHAB26':
        meta=json.loads((ROOT/record['metadata_file']).read_text())
        xy=clip[:,:,:2]*[meta['width'],meta['height']]
        visibility=clip[:,:,3]
        chains=[((11,13,15),'#126bc5'),((12,14,16),'#dd6d16'),
                ((11,23,25,27,31),'#126bc5'),((12,24,26,28,32),'#dd6d16'),
                ((11,12),'#555555'),((23,24),'#555555')]
    else:
        xy=clip[:,:,:2];visibility=None
        chains=[((7,8,9),'#126bc5'),((12,13,14),'#dd6d16'),
                ((7,16,17,18,19),'#126bc5'),((12,21,22,23,24),'#dd6d16'),
                ((7,12),'#555555'),((16,21),'#555555')]
    joints=sorted({j for chain,_ in chains for j in chain})
    low=np.nanmin(xy[:,joints],axis=(0,1));high=np.nanmax(xy[:,joints],axis=(0,1))
    margin=max(high-low)*.08
    clip_id=f'pose-{index:03d}'
    pages=[]
    for offset in range(0,len(clip),48):
        indices=list(range(offset,min(offset+48,len(clip))))
        columns=8;num_rows=math.ceil(len(indices)/columns)
        fig,axes=plt.subplots(num_rows,columns,figsize=(13.6,num_rows*1.85),squeeze=False)
        for ax in axes.flat:
            ax.axis('off')
        for ax,i in zip(axes.flat,indices):
            for chain,color in chains:
                for left,right in zip(chain,chain[1:]):
                    pos=xy[i,[left,right]]
                    reliable=visibility is None or min(visibility[i,[left,right]])>=.6
                    ax.plot(pos[:,0],pos[:,1],marker='o',color=color if reliable else '#c7c7c7',
                            linestyle='-' if reliable else '--',ms=1.6,lw=1)
            ax.set_xlim(low[0]-margin,high[0]+margin)
            ax.set_ylim(high[1]+margin,low[1]-margin)
            ax.set_aspect('equal');ax.set_title(str(first+i),fontsize=7)
        source_note='original visibility' if visibility is not None else 'mocap projection, no visibility'
        fig.suptitle(f'{clip_id} | {record["exercise_id"]} {record["view"]} | 30 FPS | {source_note}\nblue=left, orange=right; source frame numbers',fontsize=11)
        fig.tight_layout(rect=(0,0,1,.95))
        name=f'{clip_id}_{offset//48+1:02d}.png'
        fig.savefig(out/name,dpi=120);plt.close(fig)
        pages.append({'path':name,'sha256':sha256(out/name),'first_frame':first+indices[0],
                      'last_frame':first+indices[-1]})
    metadata={}
    if record['dataset']=='REHAB26':
        metadata={'metadata_sha256':sha256(ROOT/record['metadata_file']),
                  'metadata_dimensions':{'width':meta['width'],'height':meta['height']}}
    return {**record,**metadata,'clip_id':clip_id,'pose_sha256':sha256(path),'frame_count':len(clip),'pages':pages}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out',required=True,type=Path)
    args=parser.parse_args();args.out.mkdir(parents=True,exist_ok=False)
    candidates,selected=collect()
    records=[]
    for i,record in enumerate(selected,1):
        records.append(render(record,args.out,i))
        print('Rendered '+records[-1]['clip_id'],flush=True)
    write_json(args.out/'review_manifest.json',{
        'protocol':'model-visual-projection-v1','rubric_sha256':sha256(ROOT/'docs/C/09_投影标注规范.md'),
        'selection':'Time-ordered 1/3 and 2/3 positions per person/view or incline recording; no correctness fields read for selection',
        'candidate_count':len(candidates),'selected_count':len(records),'selected_check_slots':sum(len(r['checks']) for r in records),
        'no_predictions_or_numeric_rule_features_in_images':True,'all_source_frames_rendered':True,
        'candidates':candidates,'clips':records})
    print(json.dumps({'clips':len(records),'check_slots':sum(len(r['checks']) for r in records),
                      'pages':sum(len(r['pages']) for r in records)}))


if __name__=='__main__':
    main()
