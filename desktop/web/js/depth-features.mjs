// Use only previous completed cycles in this set. Never peek at future reps.
export function relativeDepth(v,history){
 if(!v||history.length<3)return null;
 const median=i=>history.map(r=>r[i]).sort((a,b)=>a-b)[Math.floor(history.length/2)];
 return v.map((x,i)=>(x-median(i))/Math.max(.12,median(i<2?2:i)));
}
// Dimensionless, single-view features. Use visible joints only, never extrapolate a leg.
export function depthSample(points){
 const legs=[];
 for(const side of [0,1]){
  const p=[11,23,25,27].map(i=>points?.[i+side]);
  if(!p.every(j=>j&&j.visibility>=.45&&j.y>=0&&j.y<=1&&j.x>=0&&j.x<=1))continue;
  const [s,h,k,a]=p.map(j=>j.y);
  if(h>s&&a>k&&a>h)legs.push([k-h,a-h,h,s]);
 }
 if(!legs.length)return null;
 return legs[0].map((v,i)=>legs.length===1?v:(v+legs[1][i])/2);
}
export function depthVector(rows){
 const valid=rows.filter(Boolean);
 if(valid.length<8||valid.length<rows.length*.7)return null;
 const quant=(i,q)=>valid.map(r=>r[i]).sort((a,b)=>a-b)[Math.floor(q*(valid.length-1))];
 const L=quant(1,.9);
 if(L<.12)return null;
 return [quant(0,.1),quant(1,.1),quant(2,.9)-quant(2,.1),quant(3,.9)-quant(3,.1)].map(x=>x/L);
}
