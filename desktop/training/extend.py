"""Add pre-segmented multi-angle squat windows, keeping the earlier subject lock."""
import csv,json,numpy as np,sys,subprocess
from pathlib import Path
base=Path(__file__).resolve().parent
root=Path(sys.argv[1]);out=Path(sys.argv[2])
joints=[11,12,13,14,15,16,23,24,25,26,27,28]
people=['Petra','Terka','Honza','Mima','Vasil']
labels=[r for r in csv.DictReader((root/'Segmentation.csv').open(encoding='utf8'),delimiter=';')if r['exercise_id']=='6']
def send(person,idx,xy):
 if len(xy)<8:return
 raw=xy[np.rint(np.linspace(0,len(xy)-1,20)).astype(int)].reshape(20,-1)
 proc.stdin.write(json.dumps([person,0,idx,np.nan_to_num(raw.astype(float)).round(4).tolist()])+'\n')
with (out/'transfer.jsonl').open('w',encoding='utf8') as file:
 proc=subprocess.Popen(['node',str(base/'windows.mjs'),str(out/'labels.json')],stdin=subprocess.PIPE,stdout=file,text=True,encoding='utf8')
 for pid,person in enumerate(people):
  for cam in [1,3]:
   points=np.load(root/'rehab'/f'ex6_{person}_cam{cam}_2d.npy',allow_pickle=False)
   for idx,r in enumerate(labels):
    if r['person']!=person:continue
    a,b=int(r['first_frame']),int(r['last_frame'])+1
    x=points[a:b,joints,:2]*[1080.,1920.]
    if len(x)<30:continue
    send(21+pid,idx,x)
    if pid<2:send(21+pid,idx,x[-60:])
 if (root/'events.csv').exists():
  for ix,row in enumerate(csv.DictReader((root/'events.csv').open(encoding='utf-8-sig'))):
   if row['label']!='cycle' or row['clip'] not in ['A','B']:continue
   clip=root/(row['clip']+'.ndjson')
   if not clip.exists():continue
   poses=[json.loads(s)for s in clip.read_text().splitlines()]
   a,b=int(row['start_ms'])-200,int(row['end_ms'])+100
   points=[]
   for p in poses:
    if not a<=p['at']<=b or not p['points']:continue
    points.append([(p['points'][j]['x']*p['aspect'],p['points'][j]['y'])for j in joints])
   # Small time shifts simulate missing the first part of a rep during occlusion.
   for left,right in [(0,0),(.12,0),(.24,0),(0,.15),(.10,.10)]:
    send(26,ix,np.asarray(points)[round(len(points)*left):round(len(points)*(1-right))])
 proc.stdin.close()
 if proc.wait():raise RuntimeError()
