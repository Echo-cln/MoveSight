// Motion increases away from rest. Ratios use individual torso length as unit.
// ready ceiling, enter, minimum excursion, target, tolerance. Engineering presets.
export const variants = {hammerCurl:'curl',lowCableCurl:'curl',machineShoulderPress:'press',
  inclinePushUp:'pushup',romanian:'deadlift',singleCalf:'calf',wristExtension:'wristCurl',
  machineChestPress:'bench',assistedPullUp:'latPulldown',legPress:'legExtend'};
export const extra = {
  lateralRaise:[25,34,25,75,6],
  // The shoulder extension in thousandths of a torso length: how far the wrist has risen above
  // where it hangs. A repetition starts at .06 and is one from .12. Seen from the side of the
  // arm, a correct one lifts the wrist by .19 to .74; at 45 degrees and from straight ahead by
  // .08 to .74, and from the other side of the body the arm is hidden altogether. Between
  // repetitions the wrist stays within .04 of where it hangs, and the arm may swing forward
  // after one by up to .19, more than the smallest repetitions seen from in front: .12 sits
  // between the two as well as they can be told apart. The range is counted and not judged: an
  // arm that was not extended far enough was not labelled on the recordings.
  shoulderExtension:[40,60,120,120,30,800],
  wristCurl:[20,26,14,38,4],
  overheadTricepsExtension:[118,128,23,155,6],cableTricepsPushdown:[120,130,20,155,6],
  legCurl:[32,40,20,77,6],seatedCalf:[.07,.09,.045,.135,.02],
  legExtend:[118,129,23,153,5],hipOut:[.83,.96,.23,1.23,.06],hipIn:[-.98,-.90,.23,-.58,.07],
  bench:[122,130,21,155,6],machineChestFly:[-1.32,-1.16,.3,-.65,.08],
  supineCrunch:[14,19,10,29,3],reverseCrunch:[111,118,14,131,5],
  forearmPlank:[1,1,1,1,0],machineCrunch:[19,24,12,38,4],
  seatedCableRow:[34,43,21,78,5],latPulldown:[37,45,25,85,6],cableFacePull:[35,44,22,84,6],
  jumpingJack:[26,39,31,124,8],mountainClimber:[31,44,23,74,6]
};
export const ratio = new Set(['calf','seatedCalf','hipOut','hipIn','machineChestFly']);
export const TILT_LIMIT = 19;
const keys = {lateralRaise:'sew',shoulderExtension:'sw',wristCurl:'ewi',overheadTricepsExtension:'ew',cableTricepsPushdown:'ew',
 legCurl:'ka',seatedCalf:'katf',legExtend:'ka',hipOut:'kK',hipIn:'kK',bench:'ew',machineChestFly:'ewW',
 supineCrunch:'k',reverseCrunch:'ka',forearmPlank:'ewa',machineCrunch:'k',seatedCableRow:'ew',
 latPulldown:'ew',cableFacePull:'ew',jumpingJack:'wWaA',mountainClimber:'kaw'};
export function extraMeasure(f,frame,side,conf,visible,angle,len,tilt,offset,rise=false,wristMin=.35){
  const idx = {s:11,h:23,e:13,w:15,i:19,k:25,a:27,t:31,f:29,K:26,W:16,A:28};
  const p={}, scores=[];
  // An arm raised to the side or swung behind the body mostly hides its elbow, and the wrist's
  // rise needs only the shoulder, the hip and the wrist: read that way, the elbow may be out, and
  // the wrist counts from a visibility of wristMin, where it already sits where it is.
  const wristRead=rise&&(f==='lateralRaise'||f==='shoulderExtension');
  for(const key of new Set('sh'+keys[f])){
    const i = idx[key]+(key===key.toUpperCase()?-side:side), a=frame.points?.[i];
    if(!visible(a,conf)&&!(wristRead&&(key==='e'||key==='w'&&visible(a,wristMin))))return null;
    p[key]=a?[a.x*frame.aspect,a.y]:null;
    if(a)scores.push(a.visibility);
  }
  const {s,h,k,a,e,w}=p, L=len(s,h), slope=tilt(s,h);
  if(L<.055)return null;
  const elbow=e&&w?angle(s,e,w):NaN, knee=k&&a?angle(h,k,a):0;
  const v={L,confidence:scores.reduce((a,b)=>a+b)/scores.length,hipY:h[1],shoulderY:s[1],hipX:h[0],shoulderX:s[0],tilt:slope,aux:0};
  if(!['supineCrunch','reverseCrunch','forearmPlank','mountainClimber','bench','legExtend','wristCurl'].includes(f) && s[1]>=h[1])return null;
  switch(f){
    case 'lateralRaise': v.value=e?angle(h,s,e):NaN;v.aux=elbow;v.issue=e?elbow<118:false;
      // How high the wrist is above the shoulder, in torso lengths: about -1.1 hanging, 0 level with it.
      v.rise=(s[1]-w[1])/L;break;
    // How high the wrist is above the shoulder, in torso lengths (about -1.1 hanging), and how far
    // to the side of it: the side tells a lift backwards from the swing forward that may follow.
    case 'shoulderExtension':{
      v.rise=(s[1]-w[1])/L;v.side=(w[0]-s[0])/L;v.trunk={...trunkGeometry(frame,side,L),turn:shoulderTurn(frame)};
      // The trunk's tilt is read on the midline of the body, the same whichever arm is read: the
      // ready pose may have been taken from the other arm.
      const so=frame.points?.[11+(1-side)],ho=frame.points?.[23+(1-side)];
      if(visible(so,conf)&&visible(ho,conf))v.tilt=Math.atan2(Math.abs(s[0]+so.x*frame.aspect-h[0]-ho.x*frame.aspect),Math.abs(s[1]+so.y-h[1]-ho.y))*180/Math.PI;
      break;
    }
    case 'wristCurl': if(len(w,p.i)<.01)return null;v.value=180-angle(e,w,p.i);v.aux=elbow;break;
    case 'overheadTricepsExtension': if(e[1]>s[1]+.12*L)return null;v.value=elbow;v.aux=angle(h,s,e);break;
    case 'cableTricepsPushdown': if(e[1]<s[1])return null;v.value=elbow;v.aux=angle(h,s,e);break;
    case 'legCurl':v.value=180-knee;v.aux=angle(s,h,k);break;
    case 'legExtend':v.value=knee;v.aux=angle(s,h,k);break;
    case 'seatedCalf':if(knee>145)return null;v.value=(p.t[1]-p.f[1])/L;v.aux=knee;v.foot=p.t;break;
    case 'hipOut':case 'hipIn':v.value=(f==='hipIn'?-1:1)*len(k,p.K)/L;v.aux=Math.abs(k[1]-p.K[1])/L;v.issue=v.aux>.24;break;
    case 'bench':v.value=elbow;v.aux=len(w,s)/L;break;
    case 'machineChestFly':v.value=-len(w,p.W)/L;v.aux=elbow;v.issue=Math.abs(w[1]-p.W[1])>.3*L;break;
    case 'supineCrunch':if(slope<30)return null;v.value=90-slope;v.aux=angle(s,h,k);break;
    case 'reverseCrunch':if(slope<48)return null;v.value=180-angle(s,h,k);v.aux=knee;break;
    case 'forearmPlank': if(slope<48||e[1]<=s[1]||elbow<48||elbow>135)return null;
      v.aux=offset(h,s,a);v.value=v.aux;v.issue=Math.abs(e[0]-s[0])>.34*L;break;
    case 'machineCrunch':v.value=slope;v.aux=angle(s,h,k);break;
    case 'seatedCableRow':case 'cableFacePull':case 'latPulldown':
      v.value=180-elbow;v.aux=angle(h,s,e);v.issue=f==='cableFacePull' && w[1]>s[1]+.45*L;break;
    case 'jumpingJack':v.value=angle(h,s,w);v.aux=len(a,p.A)/L;
      v.issue=Math.abs(w[1]-p.W[1])>.48*L;break;
    case 'mountainClimber':if(slope<40||w[1]<s[1])return null;v.value=180-angle(s,h,k);v.aux=knee;break;
    default: return null;
  }
  // Without its elbow a lateral raise carries its rise only, and a shoulder extension carries
  // its rise alone; the caller that reads the arm's angle finds no value in either.
  return Number.isFinite(v.value) && Number.isFinite(v.aux) || wristRead && Number.isFinite(v.rise)?v:null;
}
// What the picture shows of the trunk and of one arm for the deviation rules of the shoulder
// extension. Distances are shares of the thigh's length, which the shoulders do not move, or of
// the trunk's where no thigh is seen; the width of the shoulders and their offset are shares of
// the trunk. A landmark that is not seen leaves its reading out.
export function trunkGeometry(frame,side,trunk){
  const p=frame.points,o=1-side,see=(i,min=.5)=>{const a=p?.[i];return a&&a.visibility>=min?a:null};
  const s=see(11+side),so=see(11+o),h=see(23+side),ho=see(23+o),w=see(15+side,.35),e=see(13+side);
  if(!s||!h)return null;
  const dx=(a,b)=>(a.x-b.x)*frame.aspect,dy=(a,b)=>a.y-b.y,d=(a,b)=>Math.hypot(dx(a,b),dy(a,b));
  const thighs=[see(25+side),see(25+o)].map((k,i)=>k&&d(i?ho:h,k)).filter(v=>v>.02);
  const T=thighs.length?thighs.reduce((a,b)=>a+b,0)/thighs.length:trunk,out={};
  if(so&&ho){
    out.lean=dx({x:(s.x+so.x)/2,y:0},{x:(h.x+ho.x)/2,y:0})/trunk;
    out.width=d(s,so)/trunk;
  }
  // Which way the face points in the picture: the nose's offset from the middle of the shoulders,
  // positive towards the right, in trunk lengths; nothing where the nose is not seen.
  {const n=see(0);if(n&&so)out.face=dx({x:n.x,y:0},{x:(s.x+so.x)/2,y:0})/trunk;}
  for(const [key,i] of [['ear',7+side],['nose',0]]){
    const a=see(i);
    if(a)out[key]=dy(a,s)/T;
  }
  if(w&&e){const upper=d(s,e),fore=d(e,w);out.span=(upper+fore)/T;out.straight=d(s,w)/(upper+fore||1e-6);}
  return out;
}
// How far the shoulders are turned against the hips, in degrees, in the world landmarks
// (MediaPipe's 3-D estimate, metres, the origin between the hips): the angle from the sideways
// axis of the hips to that of the shoulders, each taken from the person's left to their right,
// about the trunk's own axis; 0 when they are square. In the picture a turn shows as the shoulders
// widening or narrowing only from round the side; this reads it from the front half as well, where
// the hips' axis lies in the picture. Round to the side that axis is read from depth alone and
// wanders, so the shoulder extension's rule asks how wide the shoulders show before it reads this
// (pose-coach.mjs). A joint not seen well enough leaves nothing to read.
export const WORLD_SEE = .3;
export function shoulderTurn(frame){
  const p=frame.world,see=i=>{const a=p?.[i];return a&&[a.x,a.y,a.z].every(Number.isFinite)&&a.visibility>=WORLD_SEE?[a.x,a.y,a.z]:null;};
  const ls=see(11),rs=see(12),lh=see(23),rh=see(24);
  if(!ls||!rs||!lh||!rh)return undefined;
  const up=[(ls[0]+rs[0]-lh[0]-rh[0])/2,(ls[1]+rs[1]-lh[1]-rh[1])/2,(ls[2]+rs[2]-lh[2]-rh[2])/2],hips=[rh[0]-lh[0],rh[1]-lh[1],rh[2]-lh[2]],shoulders=[rs[0]-ls[0],rs[1]-ls[1],rs[2]-ls[2]];
  const cross=(a,b)=>[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]],dot=(a,b)=>a[0]*b[0]+a[1]*b[1]+a[2]*b[2];
  const sin=dot(cross(hips,shoulders),up)/(Math.hypot(...up)||1e-9),cos=dot(hips,shoulders);
  return Math.abs(cos)+Math.abs(sin)>1e-9?Math.atan2(sin,cos)*180/Math.PI:undefined;
}
export function extraIssue(f,b,v){
  // A trunk that turns this far from the starting pose is a control problem of every exercise here.
  if(v.issue || (!['machineCrunch','supineCrunch','reverseCrunch'].includes(f) && Math.abs(v.tilt-b.tilt)>TILT_LIMIT)
     || (['wristCurl','cableTricepsPushdown','overheadTricepsExtension'].includes(f)&&Math.abs(v.aux-b.aux)>25)
     || (f==='jumpingJack'&&v.value>105&&v.aux<.75)
     || (f==='seatedCalf'&&Math.abs(v.aux-b.aux)>22))return f+'_control';
  return null;
}
export function extraTravel(f,b,v){
  switch(f){
    case 'jumpingJack':return v.aux>b.aux+.18;
    case 'supineCrunch':return b.shoulderY-v.shoulderY>.09*b.L;
    case 'reverseCrunch':return b.hipY-v.hipY>.025*b.L;
    case 'machineCrunch':return b.aux-v.aux>8;
    case 'bench':return v.aux>b.aux+.08;
    case 'seatedCalf':return Math.hypot(v.foot[0]-b.foot[0],v.foot[1]-b.foot[1])<.14*b.L;
    default:return true;
  }
}
