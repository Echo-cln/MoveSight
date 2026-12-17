// Motion increases away from rest. Ratios use individual torso length as unit.
// ready ceiling, enter, minimum excursion, target, tolerance. Engineering presets.
export const variants = {hammerCurl:'curl',lowCableCurl:'curl',machineShoulderPress:'press',
  inclinePushUp:'pushup',romanian:'deadlift',singleCalf:'calf',wristExtension:'wristCurl',
  machineChestPress:'bench',assistedPullUp:'latPulldown',legPress:'legExtend'};
export const extra = {
  lateralRaise:[25,34,25,75,6],wristCurl:[20,26,14,38,4],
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
const keys = {lateralRaise:'sew',wristCurl:'ewi',overheadTricepsExtension:'ew',cableTricepsPushdown:'ew',
 legCurl:'ka',seatedCalf:'katf',legExtend:'ka',hipOut:'kK',hipIn:'kK',bench:'ew',machineChestFly:'ewW',
 supineCrunch:'k',reverseCrunch:'ka',forearmPlank:'ewa',machineCrunch:'k',seatedCableRow:'ew',
 latPulldown:'ew',cableFacePull:'ew',jumpingJack:'wWaA',mountainClimber:'kaw'};
export function extraMeasure(f,frame,side,conf,visible,angle,len,tilt,offset,rise=false,wristMin=.35){
  const idx = {s:11,h:23,e:13,w:15,i:19,k:25,a:27,t:31,f:29,K:26,W:16,A:28};
  const p={}, scores=[];
  for(const key of new Set('sh'+keys[f])){
    const i = idx[key]+(key===key.toUpperCase()?-side:side), a=frame.points?.[i];
    // An arm raised behind the body mostly hides its elbow, and the wrist's rise needs only the
    // shoulder, the hip and the wrist: for the lateral raise read by that rise the elbow may be
    // out, and the wrist counts from a visibility of wristMin, where it already sits where it is.
    if(!visible(a,conf)&&!(rise&&f==='lateralRaise'&&(key==='e'||key==='w'&&visible(a,wristMin))))return null;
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
  // Without its elbow a lateral raise carries its rise only; the caller that reads the arm's angle
  // finds no value in it.
  return Number.isFinite(v.value) && Number.isFinite(v.aux) || rise && f==='lateralRaise' && Number.isFinite(v.rise)?v:null;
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
