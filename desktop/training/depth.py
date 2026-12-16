"""Research classifier. Patient-disjoint, only predicting a shallow squat flag."""
from pathlib import Path
import csv,json,sys,subprocess
import numpy as np
root,out,dest=map(Path,sys.argv[1:4])
base=Path(__file__).resolve().parent
people=['Petra','Terka','Honza','Mima','Vasil']
segments=[r for r in csv.DictReader((root/'Segmentation.csv').open(encoding='utf-8-sig'),delimiter=';')if r['exercise_id']=='6']
file=out/'depth.jsonl'
with file.open('w',encoding='utf8') as handle:
 proc=subprocess.Popen(['node',str(base/'depth-input.mjs')],stdin=subprocess.PIPE,stdout=handle,text=True,encoding='utf8')
 for pid,person in enumerate(people):
  for cam in [1,3]:
   src=np.load(root/'rehab'/f'ex6_{person}_cam{cam}_2d.npy',allow_pickle=False)
   for i,r in enumerate(segments):
    if r['person']!=person:continue
    a,b=int(r['first_frame']),int(r['last_frame'])+1
    y=int('ERR_SHALLOW_SQUAT' in [r['error_description'],r['additional_errors']])
    frames=src[a:b:2,[11,12,23,24,25,26,27,28]]
    proc.stdin.write(json.dumps([pid,cam,i,y,np.nan_to_num(frames).tolist()])+'\n')
 proc.stdin.close()
 if proc.wait():raise RuntimeError('Feature generation failed')
rows=[json.loads(s) for s in file.read_text().splitlines()]
train=[r for r in rows if r[0]<2 and r[4]]
from depth_fit import fit,evaluate
trained=fit(train)
mean,scale,w,positive=trained
model=dict(id='depth-rehab26-016',mean=mean.tolist(),scale=scale.tolist(),coef=w[:-1].tolist(),bias=w[-1],threshold=.75)
(dest/'depth-weights.mjs').write_text('export default '+json.dumps(model)+';\n',encoding='utf8')
report=dict(trainViews=len(train),trainReps=len(set(r[2] for r in train)),trainPositiveViews=positive,threshold=model['threshold'])
for cam in [1,3]:
 candidates=[r for r in rows if r[0]>=2 and r[1]==cam]
 report['cam'+str(cam)]=evaluate(trained,candidates)
print(report)
(out/'depth-summary.json').write_text(json.dumps(report,indent=2),encoding='utf8')
