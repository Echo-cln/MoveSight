"""Small two-head network. Activity ID and *weak* catalog membership, NOT EMG.
Runs offline on CPU with NumPy. Explicit split from MM-Fit, no window-level shuffle across sets.
"""
import os
for k in ['OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','OMP_NUM_THREADS']:os.environ[k]='1'
from pathlib import Path
import json,numpy as np,sys
out=Path(sys.argv[1])
dest=Path(sys.argv[2]);dest.mkdir(exist_ok=True,parents=True)
meta=json.loads((out/'labels.json').read_text(encoding='utf8'))
data=[json.loads(row)for row in (out/'vectors.jsonl').open(encoding='utf8')]
if (out/'transfer.jsonl').exists():
 data.extend(json.loads(row) for row in (out/'transfer.jsonl').open(encoding='utf8'))
work,y,group,x=map(np.asarray,zip(*data))
ids={'train':[1,2,3,4,6,7,8,16,17,18],'validation':[14,15,19],'seen':[9,10,11],'unseen':[0,5,12,13,20]}
if 21 in work:
 ids['train']+=[21,22,26]
 ids['squatTransfer']=[23,24,25]
sel={k:np.isin(work,v) for k,v in ids.items()}
assert np.all(sum(a*1 for a in sel.values())==1)
train=sel['train'];val=sel['validation']
regions=[k for k in meta['regions'] if any(k in v for v in meta['map'])]
weak=np.array([[int(k in tags) for k in regions] for tags in meta['map']],float)
truth=weak[y];cls=np.eye(len(weak))[y]
mean=x[train].mean(0);scale=x[train].std(0).clip(.025,None)
x=((x-mean)/scale).clip(-4,4)
rng=np.random.default_rng(1612)
N=x.shape[1];H=64;K=cls.shape[1]
def mat(m,n):return rng.normal(0,(2/(m+n))**.5,(m,n))
weights=[mat(N,H),np.zeros(H),mat(H,K),np.zeros(K),mat(H,len(regions)),np.zeros(len(regions))]
mom=[np.zeros_like(a)for a in weights];vel=[a.copy()for a in mom]
def predict(u,w):
 W,b,A,c,B,d=w;h=np.tanh(u@W+b)
 z=h@A+c;e=np.exp(z-z.max(1,keepdims=True));pr=e/e.sum(1,keepdims=True)
 tags=1/(1+np.exp(-(h@B+d)))
 return h,pr,tags
def score(z,y):
 p=z.argmax(1)
 confusion=np.zeros((10,10),int);np.add.at(confusion,(y,p),1)
 direct=2*np.diag(confusion)/np.maximum(1,confusion.sum(1)+confusion.sum(0))
 return dict(n=len(y),accuracy=float(np.mean(p==y)),macroF1=float(direct.mean()),perClassF1=direct.round(4).tolist(),confusion=confusion.tolist())
step=0;best=-1;selected=None;class_weights=train.sum()/10/np.bincount(y[train])
for epoch in range(70):
 ix=rng.permutation(np.nonzero(train)[0])
 for a in range(0,len(ix),96):
  r=ix[a:a+96];u=x[r];h,p,t=predict(u,weights)
  W,b,A,c,B,d=weights
  g=(p-cls[r])*class_weights[y[r],None]/len(r)
  q=1.2*(t-truth[r])/t.size
  f=(g@A.T+q@B.T)*(1-h*h)
  updates=[u.T@f+.00035*W,f.sum(0),h.T@g+.00035*A,g.sum(0),h.T@q+.00035*B,q.sum(0)]
  step+=1
  for j,g in enumerate(updates):
   mom[j]=.9*mom[j]+.1*g;vel[j]=.999*vel[j]+.001*g*g
   weights[j]-=.002*(mom[j]/(1-.9**step))/(np.sqrt(vel[j]/(1-.999**step))+1e-8)
 h,p,t=predict(x[val],weights)
 m=score(p,y[val])['macroF1']
 if m>best:best=m;selected=[w.copy()for w in weights];ep=epoch+1
pack=dict(id='mmfit-2s-016',names=meta['names'],regions=regions,mean=mean.round(7).tolist(),scale=scale.round(7).tolist(),weights=[w.round(7).tolist()for w in selected],classes='known_active_windows',regionLabels='catalog_weak_supervision')
(dest/'activity-weights.mjs').write_text('export default '+json.dumps(pack,ensure_ascii=False,separators=(',',':'))+';\n',encoding='utf8')
# Evaluate only the final serialized weights, including quantization.
h,probs,tags=predict(np.clip((np.asarray([r[3]for r in data])-pack['mean'])/pack['scale'],-4,4),[np.array(w)for w in pack['weights']])
report=dict(splits=ids,epoch=ep,weights=sum(w.size for w in weights),labels=meta['names'],regions=regions)
for name,mask in sel.items():
 r=score(probs[mask],y[mask]);r['sets']=len(set(zip(work[mask],group[mask])))
 if name=='squatTransfer':
  r=dict(n=r['n'],sets=r['sets'],squatRecall=r['accuracy'],predicted=r['confusion'][0])
 report[name]=r;print(name,r['n'],r['sets'],round(r.get('accuracy',r.get('squatRecall')),4))
(out/'activity-summary.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf8')
print('selected epoch',ep,'weights',report['weights'],'supported regions',len(regions))
