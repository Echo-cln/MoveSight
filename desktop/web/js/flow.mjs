// Short, local Lucas–Kanade track. Never synthesize angles, keypoint confidence or a rep.
const W=160,H=120;
const px=(a,x,y)=>{
  const i=Math.floor(x),j=Math.floor(y),k=j*W+i,u=x-i,v=y-j;
  return (1-v)*((1-u)*a[k]+u*a[k+1])+v*((1-u)*a[k+W]+u*a[k+W+1]);
};
function solve(a,b,x,y){
  const safe=(x,y)=>x>=6&&y>=6&&x<W-7&&y<H-7;
  if(!safe(x,y))return null;
  let u=0,v=0;
  for(let k=0;k<7;k++){
    if(!safe(x+u,y+v))return null;
    let xx=0,yy=0,xy=0,xt=0,yt=0,err=0;
    for(let i=x-4;i<=x+4;i++)for(let j=y-4;j<=y+4;j++){
      const gx=(px(a,i+1,j)-px(a,i-1,j))/2, gy=(px(a,i,j+1)-px(a,i,j-1))/2;
      const z=px(a,i,j)-px(b,i+u,j+v);
      xx+=gx*gx;yy+=gy*gy;xy+=gx*gy;xt+=gx*z;yt+=gy*z;err+=Math.abs(z);
    }
    const d=xx*yy-xy*xy;
    if(d<Math.max(150,xx+yy)*35)return null;
    const dx=(yy*xt-xy*yt)/d,dy=(xx*yt-xy*xt)/d;
    u+=dx;v+=dy;
    if(Math.hypot(u,v)>6)return null;
    if(Math.hypot(dx,dy)<.08)return err/81<20?[u,v]:null;
  }
  return null;
}
export function track(a,b,x,y){
  const d=solve(a,b,x,y);if(!d)return null;
  const back=solve(b,a,x+d[0],y+d[1]);
  return back&&Math.hypot(back[0]+d[0],back[1]+d[1])<.8?d:null;
}
export class SparseFlow {
  update(video,p,ids,valid,at,sign){
    if(!video?.videoWidth||video.readyState<2||!sign)return;
    if(!this.ctx){
      const el=document.createElement('canvas');el.width=W;el.height=H;
      this.ctx=el.getContext('2d',{willReadFrequently:true});
    }
    const c=this.ctx;c.drawImage(video,0,0,W,H);
    const rgba=c.getImageData(0,0,W,H).data, image=new Uint8Array(W*H);
    for(let i=0;i<image.length;i++)image[i]=(rgba[i*4]+2*rgba[i*4+1]+rgba[i*4+2])>>2;
    if(valid){
      this.prev=image;this.at=at;
      this.seeds=ids.map(i=>p?.[i]).filter(q=>q&&q.visibility>.45)
        .flatMap(q=>[[0,0],[-3,-3],[3,3]].map(([x,y])=>[q.x*W+x,q.y*H+y]));
      return;
    }
    if(!this.prev||at-this.at>250)return;
    const shifts=this.seeds.map(([x,y])=>track(this.prev,image,x,y)?.[1]).filter(Number.isFinite).sort((a,b)=>a-b);
    if(shifts.length<2)return;
    const dy=shifts[shifts.length>>1]*sign;
    if(Math.abs(dy)<.45||shifts.filter(s=>Math.abs(sign*s-dy)<1.4).length<Math.ceil(shifts.length*.6))return;
    return dy>0?'去程':'回程';
  }
}
