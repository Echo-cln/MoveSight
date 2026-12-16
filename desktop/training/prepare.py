"""Process only annotated MM-Fit active sets. No raw joint sequences in the model."""
from pathlib import Path
import numpy as np
import subprocess,sys,json,csv,os
base=Path(__file__).resolve().parent
data=Path(sys.argv[1]);out=Path(sys.argv[2]);out.mkdir(exist_ok=True,parents=True)
order=np.array([5,2,6,3,7,4,11,8,12,9,13,10])+1
labels=['squats','pushups','dumbbell_shoulder_press','lunges','dumbbell_rows','situps','tricep_extensions','bicep_curls','lateral_shoulder_raises','jumping_jacks']
with (out/'vectors.jsonl').open('w',encoding='utf8') as file:
 proc=subprocess.Popen(['node',str(base/'windows.mjs'),str(out/'labels.json')],stdin=subprocess.PIPE,stdout=file,text=True,encoding='utf8')
 for number in range(21):
  pref='w%02d'%number
  pose=np.load(data/(pref+'_pose_2d.npy'),mmap_mode='r',allow_pickle=False)
  assert pose.shape[0]==2 and pose.shape[2]==19
  ts=pose[0,:,0]
  for i,r in enumerate(csv.reader((data/(pref+'_labels.csv')).read_text().splitlines())):
   if not r:continue
   start,end=map(int,r[:2])
   f=pose[:,(ts>=start)&(ts<=end),:][:,::3,:][:,:,order].transpose(1,2,0).reshape(-1,24)
   line=json.dumps([number,labels.index(r[3].strip()),i,np.nan_to_num(f).round(3).tolist()])
   proc.stdin.write(line+'\n')
 proc.stdin.close()
 if proc.wait():raise RuntimeError('JS feature computation failed')
print('Training inputs ready')
