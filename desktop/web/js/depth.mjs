import weights from './learned/depth-weights.mjs';
import {depthVector,relativeDepth} from './depth-features.mjs';
export function depthScore(v){
 if(v?.length!==4||!v.every(Number.isFinite))return null;
 const logit=v.reduce((t,x,i)=>t+weights.coef[i]*Math.max(-4,Math.min(4,(x-weights.mean[i])/weights.scale[i])),weights.bias);
 return 1/(1+Math.exp(-logit));
}
export class DepthWindow{
 constructor(){this.history=[]}
 update(samples){
  const v=depthVector(samples);
  if(!v)return null;
  const score=depthScore(relativeDepth(v,this.history));
  const previous=this.history.length;
  this.history.push(v);
  if(this.history.length>10)this.history.shift();
  return {model:weights.id,previous,score:score===null?null:+score.toFixed(5),
    verdict:score===null?'calibrating':score>=weights.threshold?'review':'clear'};
 }
}
