import numpy as np

def fit(train):
 x=np.asarray([r[4] for r in train]);y=np.asarray([r[3] for r in train])
 mean=x.mean(0);scale=x.std(0).clip(.02,None)
 def features(x):
  return np.column_stack((np.clip((x-mean)/scale,-4,4),np.ones(len(x))))
 def sigmoid(z):return 1/(1+np.exp(-np.clip(z,-40,40)))
 X=features(x);w=np.zeros(X.shape[1])
 reg=np.diag([1.]*4+[0])
 weight=len(y)/2/np.bincount(y)[y]
 for iteration in range(32):
  p=sigmoid(X@w)
  grad=X.T@(weight*(p-y))+reg@w
  hess=(X.T*(weight*p*(1-p)))@X+reg
  step=np.linalg.solve(hess,grad);w-=step
  if np.max(np.abs(step))<1e-8:break
 return mean,scale,w,int(y.sum())

def evaluate(model,candidates):
 mean,scale,w,_=model
 def features(x):return np.column_stack((np.clip((x-mean)/scale,-4,4),np.ones(len(x))))
 def sigmoid(z):return 1/(1+np.exp(-np.clip(z,-40,40)))
 test=[r for r in candidates if r[4]]
 pred=sigmoid(features(np.asarray([r[4]for r in test]))@w)>=.75
 truth=np.asarray([bool(r[3])for r in test])
 tp,fp,fn,tn=[int(m.sum())for m in (pred&truth,pred&~truth,~pred&truth,~pred&~truth)]
 return dict(total=len(candidates),scored=len(test),tp=tp,fp=fp,fn=fn,tn=tn,F1=2*tp/max(1,2*tp+fp+fn))
