// One shared feature implementation for training and the renderer. Inputs are
// 12 pixel-space joints in MediaPipe 11..16,23..28 order, one row per frame.
const dist=(p,q)=>Math.hypot(p[0]-q[0],p[1]-q[1]);
const sub=(p,q)=>[p[0]-q[0],p[1]-q[1]];
const avg=a=>a.reduce((s,v)=>s+v,0)/a.length;
const mid=(a,b)=>[(a[0]+b[0])/2,(a[1]+b[1])/2];
function bend(a,b,c){
 const u=sub(a,b),v=sub(c,b);
 return (u[0]*v[0]+u[1]*v[1])/Math.max(1e-7,Math.hypot(...u)*Math.hypot(...v));
}
export function poseVector(points){
 const [s,t,e,f,w,x,h,g,k,j,a,b]=points;
 if(points.length!==12||points.some(p=>!p||!p.every(Number.isFinite)||(p[0]===0&&p[1]===0)))return null;
 const S=mid(s,t),H=mid(h,g),A=mid(a,b);
 const L=dist(S,H);
 if(L<1e-4||points.some(p=>dist(p,H)/L>4))return null;
 const features=[Math.abs(S[0]-H[0])/L,(H[1]-S[1])/L,
   (A[1]-H[1])/L,dist(A,S)/L,dist(w,x)/L,dist(a,b)/L,dist(k,j)/L,
   (mid(w,x)[1]-S[1])/L,dist(mid(w,x),S)/L,dist(e,f)/L,
   Math.abs(k[1]-j[1])/L,Math.abs(a[1]-b[1])/L,Math.abs(w[1]-x[1])/L];
 const arm=(s,e,w,h,k,a)=>[bend(s,e,w),bend(h,s,e),bend(s,h,k),bend(h,k,a),
   dist(s,w)/L,dist(h,a)/L,(w[1]-e[1])/L,(e[1]-s[1])/L,(k[1]-h[1])/L,
   (a[1]-k[1])/L,dist(h,w)/L,dist(s,k)/L,Math.abs(w[0]-s[0])/L];
 const left=arm(s,e,w,h,k,a),right=arm(t,f,x,g,j,b);
 left.forEach((v,i)=>features.push(.5*(v+right[i]),Math.abs(v-right[i])));
 return features;
}
export function summarize(vectors){
 if(vectors.length<8)return null;
 const result=[];
 for(let k=0;k<vectors[0].length;k++){
  const x=vectors.map(v=>v[k]).sort((a,b)=>a-b),mean=avg(x);
  result.push(x[Math.floor(x.length*.10)],x[Math.floor(x.length*.5)],x[Math.floor(x.length*.90)],
   Math.sqrt(avg(x.map(n=>(n-mean)**2))));
 }
 return result;
}
export const jointOrder=[11,12,13,14,15,16,23,24,25,26,27,28];
export function fromCamera(points,aspect){
 if(!Number.isFinite(aspect))return null;
 const xy=jointOrder.map(i=>{
   const p=points?.[i];return p&&p.visibility>=.18&&p.x>=0&&p.x<=1&&p.y>=0&&p.y<=1?[p.x*aspect,p.y]:null;
 });
 // Side-on overlap of arms. This proxy never feeds the counter or form rules.
 if([0,1,6,7].every(i=>xy[i])){
  const L=dist(mid(xy[0],xy[1]),mid(xy[6],xy[7]));
  if(dist(xy[0],xy[1])<.44*L&&dist(xy[6],xy[7])<.32*L){
   for(const i of [2,3,4,5]){
    if(!xy[i]&&xy[i^1])xy[i]=xy[i^1].map((x,k)=>x+xy[i%2][k]-xy[1-i%2][k]);
   }
  }
 }
 return poseVector(xy);
}
