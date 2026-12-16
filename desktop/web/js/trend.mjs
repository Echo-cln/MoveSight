import {templates} from './traces.mjs';
// Align out and return separately. Absolute angle and time are deliberately judged outside DTW.
function span(a) {return Math.max(...a)-Math.min(...a)}
function scale(a){const m=Math.min(...a),s=span(a)||1;return a.map(x=>(x-m)/s)}
function peak(a){return a.indexOf(Math.max(...a))}
export function ncc(a,b){
  const avg=x=>x.reduce((s,v)=>s+v,0)/x.length, x=avg(a), y=avg(b);
  let xy=0,xx=0,yy=0;
  for(let i=0;i<a.length;i++){const u=a[i]-x,v=b[i]-y;xy+=u*v;xx+=u*u;yy+=v*v}
  return xx*yy>1e-10?Math.max(-1,Math.min(1,xy/Math.sqrt(xx*yy))):null;
}
function align(a,b,u,v,n,m){
  const d=Array.from({length:n+1},()=>new Float64Array(m+1).fill(Infinity));
  d[0][0]=0;
  for(let i=1;i<=n;i++)for(let j=1;j<=m;j++){
    if(Math.abs(i/n-j/m)>.33+1/n+1/m)continue;
    let cost=0;
    for(let k=0;k<a.length;k++)cost+=(a[k][i-1+u]-b[k][j-1+v])**2*(k===0?2:1);
    d[i][j]=cost/(a.length+1)+Math.min(d[i-1][j-1],d[i-1][j]+.008,d[i][j-1]+.008);
  }
  const path=[];let i=n,j=m;
  while(i&&j){
    path.push([i-1+u,j-1+v]);
    const x=d[i-1][j-1],y=d[i-1][j]+.008,z=d[i][j-1]+.008;
    if(x<=y&&x<=z){i--;j--}else if(y<z)i--;else j--;
  }
  return {cost:d[n][m],path:path.reverse()};
}
export function compare(series,f){
  if(series.length<5)return null;
  const t=templates[f]||Array.from({length:41},(_,i)=>{
    const x=(1-Math.cos(i*Math.PI/20))/2;
    const dir=({bench:1,legExtend:1,latPulldown:-1,machineCrunch:-1,seatedCableRow:-1,mountainClimber:-1,jumpingJack:1,supineCrunch:-1})[f]||0;
    return [x,dir*x,0];
  });
  const data=series.length<=81?series:Array.from({length:81},(_,i)=>series[Math.round(i*(series.length-1)/80)]);
  const a=[],b=[];
  for(let k=0;k<3;k++){
    const x=data.map(v=>v[k]),y=t.map(v=>v[k]);
    if(!x.every(Number.isFinite)||span(x)<1e-5||span(y)<1e-5){if(k===0)return null;continue}
    if(k>0&&span(y)>2&&span(x)<2)continue;
    a.push(scale(x));b.push(scale(y));
  }
  const i=peak(a[0]), j=peak(b[0]);
  if(!i||i===data.length-1)return null;
  const out=align(a,b,0,0,i+1,j+1), back=align(a,b,i,j,data.length-i,t.length-j);
  const path=out.path.concat(back.path.slice(1)), corr=a.map((arr,k)=>ncc(path.map(([u])=>arr[u]),path.map(([,v])=>b[k][v]))).filter(Number.isFinite);
  if(!corr.length)return null;
  return {distance:Math.sqrt((out.cost+back.cost)/path.length),ncc:corr.reduce((s,v)=>s+v,0)/corr.length,
    channels:corr.length,primary:corr[0],template:templates[f]?'运动学合成参考':'平滑往返参考'};
}
