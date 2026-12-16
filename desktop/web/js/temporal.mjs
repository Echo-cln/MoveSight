import model from './learned/activity-weights.mjs';
import {fromCamera,summarize} from './temporal-features.mjs';

function dense(x,W,b){
 const out=b.slice();
 for(let i=0;i<x.length;i++){
  const row=W[i],z=x[i];
  for(let j=0;j<out.length;j++)out[j]+=row[j]*z;
 }
 return out;
}
export function inferVector(vec){
 if(vec?.length!==model.mean.length||!vec.every(Number.isFinite))return null;
 const u=vec.map((v,i)=>Math.min(4,Math.max(-4,(v-model.mean[i])/model.scale[i])));
 const [W,b,A,c,B,d]=model.weights;
 const h=dense(u,W,b).map(Math.tanh);
 const logits=dense(h,A,c),m=Math.max(...logits),probs=logits.map(x=>Math.exp(x-m));
 const top=logits.indexOf(m),sum=probs.reduce((a,b)=>a+b,0);
 const labels=dense(h,B,d).map((n,i)=>({name:model.regions[i],p:1/(1+Math.exp(-n))})).filter(x=>x.p>=.5);
 return {model:model.id,family:model.names[top],score:1/sum,labels:labels.map(x=>x.name)};
}
// The trained model only reviews already segmented motion. It never starts a counter.
export class ActivityWindow{
 constructor(){this.queue=[]}
 push(frame){
  const t=frame.at;
  if(!Number.isFinite(t))return;
  if(this.queue.length&&(t<=this.queue.at(-1).t||t-this.queue.at(-1).t>500))this.queue=[];
  this.queue.push({t,v:fromCamera(frame.points,frame.aspect)});
  while(this.queue.length&&this.queue[0].t<t-4000)this.queue.shift();
 }
 review(id,rep){
  if(!model.names.includes(id)||this.queue.length<8)return null;
  // Keep a delayed lockout from replacing the moving portion with standing frames.
  const end=Math.min(rep.end,(rep.turn??rep.end)+1050),start=Math.max(end-1920,rep.start-350);
  if(end-start<750)return null;
  const samples=[],unique=new Set();
  for(let i=0;i<20;i++){
   const at=start+(end-start)*i/19;
   let best=null,delta=111;
   for(const item of this.queue){
    if(Math.abs(at-item.t)<delta){best=item;delta=Math.abs(at-item.t)}
   }
   if(best?.v){samples.push(best.v);unique.add(best.t)}
  }
  if(samples.length<14||unique.size<8)return null;
  const r=inferVector(summarize(samples));
  if(!r)return null;
  const aligned=r.family===id&&r.score>=.75;
  return {model:r.model,aligned,family:r.family,score:+r.score.toFixed(4),labels:aligned?r.labels:[]};
 }
}
