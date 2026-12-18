import assert from 'node:assert/strict';
import {raiseFrame,raiseSummary,headOffset} from '../web/js/arm-form.mjs';
import {formReview,FORM_ERRORS,FORM_WEIGHTS} from '../web/js/form-review.mjs';
import {SessionReference,REFERENCE_FEATURES} from '../web/js/form-calibration.mjs';
import {PoseCoach,releaseOptions,RAISE_FOLD_CONFIRM} from '../web/js/pose-coach.mjs';
// Synthetic landmarks only: a standing person raising one arm, with one deviation at a time.
// These check what the features measure and that the counter keeps them with a repetition.
// How they separate people's deviations is measured by tests/form_evaluate.mjs on annotated
// recordings.
let passed=0;
const check=(name,ok,detail='')=>{assert(ok,name+' '+detail);passed++;console.log('PASS',name,detail)};
const near=(a,b,tol)=>Number.isFinite(a)&&Math.abs(a-b)<=tol;
const same=(a,b,tol=.01)=>['straight','elbowOut','shoulderUp','earNear','lineUp','armForward','earTilt','noseShift','rise'].every(k=>a[k]===b[k]||near(a[k],b[k],tol));
const ARM=.28,UPPER=.13,FORE=.15,TORSO=.27,EAR=.10,SPAN=Math.hypot(.05,TORSO);

// One frame. The arm of `side` (0 left, 1 right) hangs at `lift` 0 and swings up from there, in
// degrees (90 level with the shoulder). `bend` folds the forearm back towards the ear; `elbowAt`
// instead bends the elbow to that angle with the forearm at its full length. `forward` is the
// share of the swing that points at the camera instead of across the image, `shrug` raises the
// raising shoulder towards the ear, as a share of the torso, `tilt` leans the head, in degrees,
// towards the raising arm, `turn` moves the nose off the line of the ears, as a share of the
// torso. `hidden` joints are left out of the frame.
function pose({side=1,lift=0,bend=0,elbowAt=null,forward=0,shrug=0,tilt=0,turn=0,scale=1,hidden=[]}={}){
  const points=Array.from({length:33},()=>null);
  const put=(i,x,y,z=0)=>points[i]={x:.5+(x-.5)*scale,y:.5+(y-.5)*scale,z:z*scale,visibility:.98};
  const hip=.52,raise=shrug*TORSO,sy=hip-TORSO-raise;
  // Hips, knees, ankles, heels and feet of each leg.
  for(const h of [23,24]){const off=h===23?-.05:.05;
    put(h,.5+off,hip);put(h+2,.5+off,.70);put(h+4,.5+off,.86);put(h+6,.5+off-.03,.87);put(h+8,.5+off+.05,.87);
  }
  put(11,.40,hip-TORSO);put(12,.60,sy);
  // The other arm hangs.
  put(13,.38,hip-TORSO+UPPER);put(15,.37,hip-TORSO+UPPER+FORE);
  const a=lift*Math.PI/180,dir=[Math.sin(a)*(1-forward),Math.cos(a)];
  const elbow=[.60+UPPER*dir[0],sy+UPPER*dir[1]];
  const turned=Number.isFinite(elbowAt)?(180-elbowAt)*Math.PI/180:null;
  // The forearm: folded towards the ear, or turned back by the angle of the elbow.
  const fore=turned===null?[(1-bend)*dir[0]-bend*.6,(1-bend)*dir[1]-bend*.8]
    :[dir[0]*Math.cos(turned)+dir[1]*Math.sin(turned),-dir[0]*Math.sin(turned)+dir[1]*Math.cos(turned)];
  // The share of the swing that points at the camera is depth: the wrist nearer than the shoulder.
  put(14,elbow[0],elbow[1],-forward*UPPER*Math.sin(a));
  put(16,elbow[0]+FORE*fore[0],elbow[1]+FORE*fore[1],-forward*ARM*Math.sin(a));
  // The head sits on the torso, not on the shoulder that shrugs.
  const t=tilt*Math.PI/180,neck=hip-TORSO,head=([x,y])=>[.5+(x-.5)*Math.cos(t)-(y-neck)*Math.sin(t),neck+(x-.5)*Math.sin(t)+(y-neck)*Math.cos(t)];
  const [rx,ry]=head([.52,neck-EAR]),[lx,ly]=head([.48,neck-EAR]),[nx,ny]=head([.5,neck-.075]);
  put(8,rx,ry);put(7,lx,ly);put(0,nx+turn*TORSO,ny);
  // The same body raising the left arm: the frame is mirrored and both sides' joints are exchanged.
  if(side===0){
    const mirrored=points.map(p=>p?{...p,x:1-p.x}:null);
    for(const [a,b] of [[11,12],[13,14],[15,16],[7,8],[23,24]]){points[a]=mirrored[b];points[b]=mirrored[a];}
  }
  for(const i of hidden)points[i]=null;
  return points;
}
const row=(options,base=null,aspect=1)=>raiseFrame(pose(options),aspect,base,options.side??1);

// The hanging posture is the reference: every deviation is read against it.
const hang=row({});
check('a hanging arm is measured',hang&&near(hang.rise,-ARM/SPAN,.01)&&near(hang.standSpan,SPAN,1e-9),'rise '+hang?.rise?.toFixed(3));
check('without the hanging posture no deviation is claimed',['shoulderUp','lineUp','armForward','earTilt','noseShift'].every(k=>hang[k]===null));
check('a hanging arm is straight, its elbow above the wrist',near(hang.straight,0,.02)&&near(hang.elbowOut,0,.005),hang.elbowOut?.toFixed(4));
check('the ear hangs a fixed distance above the shoulder',near(hang.earNear,EAR/SPAN,1e-6),hang.earNear?.toFixed(4));
const still=row({},hang);
check('standing still raises nothing',['shoulderUp','lineUp','armForward','earTilt','noseShift'].every(k=>near(still[k],0,1e-9)),JSON.stringify([still.shoulderUp,still.lineUp,still.armForward,still.earTilt,still.noseShift].map(v=>+v.toFixed(6))));

// A straight arm swung up to the side: level with the shoulder, as long in the image as it hangs.
const level=row({lift:90},hang);
check('an arm level with the shoulder has risen by its own length',near(level.rise,0,.01)&&near(level.rise-hang.rise,ARM/SPAN,.02),level.rise?.toFixed(3));
check('a straight arm stays straight at any height',near(level.straight,0,.02),level.straight?.toFixed(3));
check('with its elbow a whole upper arm out to the side',near(level.elbowOut,UPPER/SPAN,.01),level.elbowOut?.toFixed(3));
check('a clean raise keeps the shoulder, the trunk and the head still',['shoulderUp','lineUp','armForward','earTilt','noseShift'].every(k=>near(level[k],0,1e-9))&&near(level.earNear,hang.earNear,1e-9));

// One deviation at a time, seen from the front.
const bent=row({lift:90,bend:1},hang);
check('a forearm folded to the ear reads as a bent arm',near(bent.straight,.55,.05),bent.straight?.toFixed(3));
const halfBent=row({lift:90,bend:.5},hang);
check('a slight bend reads as less',halfBent.straight>.1&&halfBent.straight<bent.straight,halfBent.straight?.toFixed(3));
check('an elbow at 110 degrees folds the arm by a fifth',near(row({lift:90,elbowAt:110},hang).straight,1-Math.hypot(UPPER+FORE*Math.cos(70*Math.PI/180),FORE*Math.sin(70*Math.PI/180))/(UPPER+FORE),1e-9),row({lift:90,elbowAt:110},hang).straight.toFixed(3));
check('a folded arm is not a forward swing',near(bent.armForward,0,1e-9)&&bent.straight>0);
const shrug=row({shrug:.08},hang);
check('a shrug reads as the shoulder rising towards the ear',near(shrug.shoulderUp,.08*TORSO/SPAN,.005),shrug.shoulderUp?.toFixed(3));
check('by the ear coming nearer',near(shrug.earNear,hang.earNear-.08*TORSO/SPAN,.005),shrug.earNear?.toFixed(3));
check('and by the shoulder line tilting',near(shrug.lineUp,.08*TORSO/SPAN,.005),shrug.lineUp?.toFixed(3));
check('a shrug alone leaves the arm and the head geometry alone',near(shrug.straight,0,.02)&&near(shrug.rise,hang.rise,.01)&&near(shrug.earTilt,0,.5)&&near(shrug.armForward,0,1e-9));
const tilted=row({tilt:10},hang);
check('a head leaning over reads as a tilt of the ear line',near(tilted.earTilt,10,1),tilted.earTilt?.toFixed(1)+'°');
// Each shoulder measure is taken against one ear, so a leaning head moves it a little; far less than a shrug.
const away=row({tilt:-10},hang);
check('a head leaning either way moves the shoulder measures less than a shrug does',[tilted,away].every(r=>Math.abs(r.shoulderUp)<.02&&Math.abs(r.lineUp)<.02)&&Math.abs(shrug.shoulderUp-.08*TORSO/SPAN)<.005,[tilted.shoulderUp,tilted.lineUp,away.shoulderUp,away.lineUp].map(v=>+v.toFixed(3)).join(' '));
const turned=row({turn:.1},hang);
check('a nose off the line of the ears is measured',near(turned.noseShift,.1*TORSO/SPAN,.005),turned.noseShift?.toFixed(3));
check('a turn of the nose alone is not a tilt of the head',near(turned.earTilt,0,.5)&&near(turned.earNear,hang.earNear,1e-9));
const left=row({side:0,tilt:10},row({side:0}));
check('the left arm is measured the same way',near(left.earTilt,10,1)&&near(left.straight,0,.02)&&near(left.elbowOut,0,.005),left.earTilt?.toFixed(1)+'°');

// An arm that points at the camera is foreshortened in the image whatever it does.
const atCamera=row({lift:90,forward:1},hang),halfWay=row({lift:90,forward:.5},hang);
check('an arm pointing at the camera is wholly shortened',near(atCamera.elbowOut,0,.005)&&atCamera.straight===null,atCamera.elbowOut?.toFixed(3)+' fold '+atCamera.straight);
check('and its wrist a whole arm nearer the camera than the shoulder',near(atCamera.armForward,ARM/SPAN,.01)&&near(halfWay.armForward,ARM/2/SPAN,.01),halfWay.armForward?.toFixed(3));
check('half of the swing forward still reads as a straight arm',near(halfWay.straight,0,.02)&&near(halfWay.elbowOut,UPPER/2/SPAN,.01),halfWay.straight?.toFixed(3));
const toward=row({lift:90,forward:.5,bend:1},hang);
check('a shortened arm still shows a clear fold',toward.straight>.2&&toward.straight<bent.straight,toward.straight?.toFixed(3));

// A frame that lacks a needed joint yields nothing, never a guess.
check('without the wrist, the shoulder or the hip there is no row',row({hidden:[16]})===null&&row({hidden:[12]},hang)===null&&row({lift:90,hidden:[24]},hang)===null);
const noElbow=row({lift:90,hidden:[14]},hang);
check('without the elbow only the bend is left out',noElbow.straight===null&&noElbow.elbowOut===null&&near(noElbow.shoulderUp,0,1e-9)&&near(noElbow.earNear,hang.earNear,1e-9)&&near(noElbow.rise,0,.01));
const deaf=row({lift:90,hidden:[7,8]},hang);
check('without the ears the shoulder and the head deviations are left out',['earNear','shoulderUp','lineUp','earTilt','noseShift'].every(k=>deaf[k]===null)&&near(deaf.straight,0,.02)&&near(deaf.armForward,0,1e-9));
const noNose=row({lift:90,hidden:[0]},hang);
check('without the nose the ear line is still read',noNose.noseShift===null&&near(noNose.earTilt,0,.5)&&near(noNose.shoulderUp,0,1e-9));
const oneEar=row({lift:90,hidden:[7]},hang);
check('with one ear the ear line and the nose are left out, the ear\'s distance to the shoulder is not',oneEar.noseShift===null&&oneEar.earTilt===null&&oneEar.lineUp===null&&near(oneEar.earNear,hang.earNear,1e-9)&&near(oneEar.shoulderUp,0,1e-9));

// The measures are shares of the body: another distance to the camera and another image shape
// change nothing.
const closer=row({scale:1.25,lift:90,forward:.5},row({scale:1.25}));
check('standing closer to the camera changes nothing',same(closer,halfWay,1e-6),JSON.stringify([closer.straight,closer.earTilt,closer.rise,closer.armForward].map(v=>+v.toFixed(4))));
const squeeze=points=>points.map(p=>p?{...p,x:.5+(p.x-.5)/.75,z:p.z/.75}:null);
const narrow=raiseFrame(squeeze(pose({lift:90,forward:.5})),.75,raiseFrame(squeeze(pose()),.75,null,1),1);
check('a portrait image is read in units of its height',same(narrow,halfWay,1e-6),JSON.stringify([narrow.straight,narrow.earTilt,narrow.rise,narrow.armForward].map(v=>+v.toFixed(4))));

// The head's offset comes from the world landmarks. They are built here from the image pose, x to
// the right, y down, z towards the camera, and may be turned about the vertical through the hips
// by `face` degrees: the same body seen from another place.
const worldOf=(points,{face=0}={})=>{
  const a=face*Math.PI/180,cx=.5,cz=0;
  return points.map(p=>p?{x:cx+(p.x-cx)*Math.cos(a)+(p.z-cz)*Math.sin(a),y:p.y,z:cz-(p.x-cx)*Math.sin(a)+(p.z-cz)*Math.cos(a),visibility:p.visibility}:undefined);
};
// The image the camera takes of a body given by world landmarks.
const imageOf=world=>world.map(p=>p?{x:p.x,y:p.y,z:p.z,visibility:p.visibility}:null);
const headAt=(options,face=0)=>raiseFrame(pose(options),1,hang,1,worldOf(pose(options),{face})).headSide;
check('without world landmarks the head\'s offset is not read',level.headSide===null&&headOffset(null,1)===null);
check('a level head stands on its shoulders',near(headAt({lift:90}),0,1e-9),headAt({lift:90})?.toFixed(6));
check('a head leaning towards the raising arm is offset towards it',near(headAt({lift:90,tilt:10}),EAR*Math.sin(10*Math.PI/180)/.2,1e-6),headAt({lift:90,tilt:10})?.toFixed(4));
check('and away from it is negative',near(headAt({lift:90,tilt:-10}),-EAR*Math.sin(10*Math.PI/180)/.2,1e-6),headAt({lift:90,tilt:-10})?.toFixed(4));
const leftOff=raiseFrame(pose({side:0,lift:90,tilt:10}),1,row({side:0}),0,worldOf(pose({side:0,lift:90,tilt:10}))).headSide;
check('for the other arm the offset is read towards that arm',near(leftOff,EAR*Math.sin(10*Math.PI/180)/.2,1e-6),leftOff?.toFixed(4));
const front=worldOf(pose({lift:90,tilt:10,forward:.5})),side=worldOf(pose({lift:90,tilt:10,forward:.5}),{face:35});
const fromFront=raiseFrame(imageOf(front),1,hang,1,front);
const turnedHang=raiseFrame(imageOf(worldOf(pose(),{face:35})),1,null,1);
const fromSide=raiseFrame(imageOf(side),1,turnedHang,1,side);
check('the offset does not change with the camera\'s place, where the image does',near(fromSide.headSide,fromFront.headSide,1e-9)&&Math.abs(fromSide.noseShift)>0&&Math.abs(fromSide.noseShift-fromFront.noseShift)>.002,[fromFront.headSide,fromSide.headSide,fromFront.noseShift,fromSide.noseShift].map(v=>+v.toFixed(4)).join(' '));
check('a joint missing from the world landmarks leaves no offset',headOffset(worldOf(pose({})).map((p,i)=>i===7?undefined:p),1)===null&&headOffset(worldOf(pose({})).map((p,i)=>i===24?null:p),1)===null);
check('a head offset is left out where the ears are missing',raiseFrame(pose({lift:90,hidden:[7,8]}),1,hang,1,worldOf(pose({lift:90,hidden:[7,8]}))).headSide===null);
check('an empty repetition has no head offset',raiseSummary([]).headSide===null);
// The summary reads the offset where the arm is held, like the head in the image.
const leanRow=options=>raiseFrame(pose(options),1,hang,1,worldOf(pose(options)));
const leanLow=leanRow({lift:40}),leanTop=leanRow({lift:90,tilt:15}),leanOver=leanRow({lift:95,tilt:15});
const lean=raiseSummary([hang,leanLow,leanTop,leanOver,hang],hang,90);
check('the head\'s offset of a repetition is the one where the arm was held',near(lean.headSide,EAR*Math.sin(15*Math.PI/180)/.2,1e-6),[leanTop.headSide,leanOver.headSide,leanLow.headSide,lean.headSide,lean.topFrames].map(v=>typeof v==='number'?+v.toFixed(4):v).join(' '));

// The deviation of one repetition: the largest fold of the arm, the rest where the arm was held.
const low=row({lift:40,shrug:.1},hang),top=row({lift:90,bend:1,forward:.4},hang),over=row({lift:95,bend:.3},hang);
const summary=raiseSummary([hang,null,low,top,null,over,hang],hang,88);
check('the frames near the highest wrist are the ones held',summary.frames===5&&summary.topFrames===2,summary.frames+' '+summary.topFrames);
check('the summary keeps the largest bend',near(summary.straight,top.straight,1e-9)&&summary.straight>over.straight,summary.straight?.toFixed(3));
check('a shrug on the way up is not what the top looked like',near(summary.shoulderUp,0,1e-9)&&near(summary.earNear,hang.earNear,1e-9),summary.shoulderUp?.toFixed(4));
check('the arm is read where it was held',near(summary.armForward,(top.armForward+over.armForward)/2,1e-9)&&over.armForward===0,summary.armForward?.toFixed(3));
const hunched=raiseSummary([hang,low,row({lift:90,shrug:.08},hang),hang],hang,88);
check('a shrug at the top is the top\'s',near(hunched.shoulderUp,.08*TORSO/SPAN,.005),hunched.shoulderUp?.toFixed(3));
check('the swing of the counter is carried',summary.swing===88,summary.swing);
check('an empty repetition has no deviations',Object.entries(raiseSummary([],null,30)).every(([k,v])=>k==='swing'?v===30:v===null||v===0)&&raiseSummary(null).frames===0&&raiseSummary(null).swing===null&&raiseSummary([null],hang).topFrames===0);

// The reference of the session keeps the raise's relative features; the models wait for it.
const models={id:'test',warmup:3,errors:{
  ERR_LOW_ABDUCTION:{features:['swing'],relative:['swing'],mean:[0],scale:[1],coef:[-1],bias:0,threshold:.8,clear:.6,band:[0,91],flag:true},
  ERR_BENT_ARM:{features:['straight'],relative:[],mean:[.2],scale:[.1],coef:[4],bias:-2,threshold:.75,clear:.4,band:[0,34],flag:true},
  ERR_ELEVATED_SHOULDER:{features:['earNear'],relative:[],mean:[.32],scale:[.03],coef:[-4],bias:-2,threshold:.75,clear:.4,band:[0,39],flag:true},
  ERR_HEAD_TO_SIDE:{features:['earTilt'],relative:[],mean:[3],scale:[2],coef:[4],bias:-2,threshold:.75,clear:.4,band:[0,39],flag:true}}};
const errors=FORM_ERRORS.lateralRaise,of=(list,error)=>list.find(c=>c.error===error);
check('the summary carries every feature of the reference',REFERENCE_FEATURES.lateralRaise.every(k=>k in summary)&&Object.keys(summary).length===REFERENCE_FEATURES.lateralRaise.length+3,Object.keys(summary).join(','));
const waiting=formReview(summary,0,null,models,errors).checks;
check('before the reference exists the depth waits',of(waiting,'ERR_LOW_ABDUCTION').status==='warming',of(waiting,'ERR_LOW_ABDUCTION').status);
check('the fold needs no reference',of(waiting,'ERR_BENT_ARM').status==='scored');
check('a deviation without a model stays a note',of(waiting,'ERR_ARM_FORWARD').status==='unscored');
const shipped=formReview(summary,0,null,FORM_WEIGHTS.lateralRaise,errors).checks;
check('the shipped raise models list every deviation',shipped.map(c=>c.error).join()===errors.map(e=>e[0]).join(),shipped.map(c=>c.error).join());
const foldModel=FORM_WEIGHTS.lateralRaise.errors.ERR_BENT_ARM;
check('the shipped fold model is absolute and reads up to 40 degrees',foldModel.relative.length===0&&foldModel.band.join()==='0,34',foldModel.band.join());
check('every other shipped raise model waits for the reference',shipped.filter(c=>c.error!=='ERR_BENT_ARM').every(c=>c.status==='warming'),[...new Set(shipped.map(c=>c.status))].join());
const reference=new SessionReference(3,REFERENCE_FEATURES.lateralRaise);
check('nothing is read before the warm-up',reference.relative(summary)===null);
for(let i=0;i<3;i++)reference.observe({...summary,swing:80+i});
const rel=reference.relative({...summary,swing:70});
check('after the warm-up the swing is read in the spreads of the person',rel&&rel.values.swing<-1&&rel.repetitions===3,rel&&rel.values.swing.toFixed(2));
const reviewed=formReview({straight:.5,earNear:.25,earTilt:12,swing:70,frames:10},20,rel,models,errors).checks;
check('a shallow raise against the person reads as likely',of(reviewed,'ERR_LOW_ABDUCTION').status==='scored'&&of(reviewed,'ERR_LOW_ABDUCTION').verdict==='likely',of(reviewed,'ERR_LOW_ABDUCTION').score+' '+of(reviewed,'ERR_LOW_ABDUCTION').verdict);
check('a bent arm is read without a reference',of(reviewed,'ERR_BENT_ARM').status==='scored'&&of(reviewed,'ERR_BENT_ARM').verdict==='likely',of(reviewed,'ERR_BENT_ARM').score+' '+of(reviewed,'ERR_BENT_ARM').verdict);
check('a shrug is read without a reference',of(reviewed,'ERR_ELEVATED_SHOULDER').status==='scored'&&of(reviewed,'ERR_ELEVATED_SHOULDER').verdict==='likely',of(reviewed,'ERR_ELEVATED_SHOULDER').score+'');
check('a tilted head is scored inside its viewing range',of(reviewed,'ERR_HEAD_TO_SIDE').status==='scored'&&of(reviewed,'ERR_HEAD_TO_SIDE').verdict==='likely',of(reviewed,'ERR_HEAD_TO_SIDE').score+'');
const sideways=formReview({straight:.5,earTilt:12,frames:10},80,rel,models,errors).checks;
check('outside their viewing ranges neither the head nor the fold is scored',of(sideways,'ERR_HEAD_TO_SIDE').status==='view'&&of(sideways,'ERR_BENT_ARM').status==='view');
const unknown=formReview({straight:.5,earNear:.25,earTilt:12,swing:70,frames:10},null,rel,models,errors).checks;
check('without a viewing angle a limited model scores but does not judge',of(unknown,'ERR_BENT_ARM').status==='uncheckedView'&&of(unknown,'ERR_BENT_ARM').verdict==='likely'&&of(unknown,'ERR_LOW_ABDUCTION').status==='scored');
const own=reference.relative({...summary,swing:80}),cleanChecks=formReview({straight:0,earNear:EAR/SPAN,earTilt:0,swing:80,frames:10},0,own,models,errors).checks;
check('a repetition like the person\'s own is cleared by every model',cleanChecks.filter(c=>c.status==='scored').every(c=>c.verdict==='clear'),cleanChecks.map(c=>c.verdict).join());
const average={values:Object.fromEntries(REFERENCE_FEATURES.lateralRaise.map(k=>[k,0])),repetitions:3};
const ownShipped=formReview({straight:0,earNear:EAR/SPAN,earTilt:0,noseShift:0,swing:0,frames:10},0,average,FORM_WEIGHTS.lateralRaise,errors).checks;
check('the shipped models call nobody\'s own average a deviation',ownShipped.every(c=>c.status==='scored'&&c.verdict!=='likely'&&Number.isFinite(c.score)),ownShipped.map(c=>c.error.slice(4)+':'+c.score+':'+c.verdict).join(' '));
check('and a folded arm seen from the front is corrected by the shipped fold model alone',of(formReview({straight:.3,frames:10},0,null,FORM_WEIGHTS.lateralRaise,errors).checks,'ERR_BENT_ARM').verdict==='likely');

// Through the counter: the geometry travels with the counted repetition, for either arm. A
// deviation grows with the arm so that it shows where the counter looks.
function script(reps,{side=1,peak=115,bend=0,elbowAt=null,forward=0,shrug=0,tilt=0,fps=15,rest=700,up=700,hold=200,down=700}={}){
  const frames=[],period=1000/fps,duration=rest+up+hold+down,part=(l,from,width)=>Math.min(1,Math.max(0,(l-from)/width));
  const add=(at,l)=>frames.push({at,aspect:1,viewAngle:0,points:pose({side,lift:l,bend:bend*part(l,50,30),elbowAt:elbowAt===null?null:180-(180-elbowAt)*part(l,40,40),forward:forward*part(l,40,40),shrug:shrug*part(l,20,30),tilt:tilt*part(l,20,30)})});
  for(let n=0;n<reps;n++)for(let ms=0;ms<duration;ms+=period){
    const s=ms<rest?0:ms<rest+up?(ms-rest)/up:ms<rest+up+hold?1:1-(ms-rest-up-hold)/down;
    add(n*duration+ms,peak*s*s*(3-2*s));
  }
  for(let ms=duration;ms<duration+rest;ms+=period)add((reps-1)*duration+ms,0);
  return frames;
}
function run(frames,options={}){
  const coach=new PoseCoach('lateralRaise','front','mediapipe',10,{...releaseOptions,...options}),records=[],cues=new Set();
  for(const f of frames){const r=coach.update(f);if(r.rep)records.push(r.rep);else cues.add(r.cue);}
  return {records,cues};
}
const controlCount=r=>r.evidence.issues?.lateralRaise_control||0;
const clean=run(script(5),{formWeights:models}).records;
check('every clean raise is counted',clean.length===5&&clean.every(r=>r.quality==='pass'),clean.map(r=>r.quality).join(','));
check('the review travels with the repetition',clean.every(r=>r.evidence.form?.review.model==='test'&&r.evidence.form.review.checks.length===5));
check('the arm\'s swing is kept with its geometry',clean.every(r=>near(r.evidence.form.swing,r.evidence.wristAngle,.2)&&r.evidence.form.swing>85),clean.map(r=>r.evidence.form.swing).join(' '));
check('a straight raise measures as straight',clean.every(r=>near(r.evidence.form.straight,0,.03)),clean.map(r=>r.evidence.form.straight?.toFixed(3)).join(' '));
const depthOf=r=>of(r.evidence.form.review.checks,'ERR_LOW_ABDUCTION').status;
check('before the reference exists the depth is not scored, then it is',clean.slice(0,3).every(r=>depthOf(r)==='warming')&&clean.slice(3).every(r=>depthOf(r)==='scored'),clean.map(depthOf).join(','));
// The head's offset needs the world landmarks that come with the frames.
const withWorld=frames=>frames.map(f=>({...f,world:worldOf(f.points)}));
const tiltedRun=run(withWorld(script(5,{tilt:12}))).records;
check('with world landmarks the head\'s offset is kept with the repetition',tiltedRun.length===5&&tiltedRun.every(r=>near(r.evidence.form.headSide,EAR*Math.sin(12*Math.PI/180)/.2,.002)),tiltedRun.map(r=>r.evidence.form.headSide?.toFixed(3)).join(' '));
check('without world landmarks it is left out',clean.every(r=>r.evidence.form.headSide===null));
// A folded forearm: the rule of the image and the model both see it, and the model names it.
const folded=run(script(5,{bend:1}),{formWeights:models});
check('a folded forearm is corrected by the model\'s name',folded.records.length===5&&folded.records.every(r=>r.error==='lateralRaise_bent'&&r.quality==='fail'),folded.records.map(r=>r.error).join(','));
check('with the rule of the image standing behind it',folded.records.every(r=>controlCount(r)>0)&&folded.cues.has('lateralRaise_control'),folded.records.map(controlCount).join(','));
const ruleOnly=run(script(5,{bend:1}),{formWeights:{id:'test',warmup:3,errors:{ERR_LOW_ABDUCTION:models.errors.ERR_LOW_ABDUCTION}}});
check('without a fold model the rule of the image corrects it',ruleOnly.records.length===5&&ruleOnly.records.every(r=>r.error==='lateralRaise_control'&&r.quality==='fail'),ruleOnly.records.map(r=>r.error).join(','));
// An elbow under the limit without a fold of the arm: from the side the angle bends with the
// viewing direction, so the rule alone corrects nobody, while the arm is up or once it hangs.
const slack=run(script(5,{elbowAt:110}),{formWeights:models});
check('an elbow under the limit without a fold corrects nobody',slack.records.length===5&&slack.records.every(r=>r.quality==='pass'&&controlCount(r)>0)&&!slack.cues.has('lateralRaise_control'),slack.records.map(r=>r.quality+'/'+controlCount(r)+'/'+r.evidence.form.straight?.toFixed(3)).join(','));
const leaning=run(script(5,{tilt:12}),{formWeights:models});
check('a head leaning over is corrected by its model',leaning.records.length===5&&leaning.records.every(r=>r.error==='lateralRaise_head'&&r.quality==='fail'),leaning.records.map(r=>r.error).join(','));
// A shrug of about a twelfth of the torso, as a real one: the count must not notice it.
const shrugged=run(script(5,{shrug:.08}),{formWeights:models});
check('a shrug is corrected by its model',shrugged.records.length===5&&shrugged.records.every(r=>r.error==='lateralRaise_shoulder'&&r.quality==='fail'),shrugged.records.map(r=>r.error).join(','));
const leftArm=run(script(4,{side:0,bend:1}),{formWeights:models}).records;
check('the left arm is reviewed the same way',leftArm.length===4&&leftArm.every(r=>r.evidence.side===0&&r.error==='lateralRaise_bent'&&r.evidence.form.straight>.3),leftArm.map(r=>r.error).join(','));
const shippedClean=run(script(5)).records;
check('with the shipped models a clean raise passes',shippedClean.length===5&&shippedClean.every(r=>r.quality==='pass'),shippedClean.map(r=>r.error).join(','));
const shippedFold=run(script(5,{bend:1})).records;
check('and a folded one is corrected from the first repetition on',shippedFold.length===5&&shippedFold.every(r=>r.error==='lateralRaise_bent'&&r.quality==='fail'),shippedFold.map(r=>r.error).join(','));
const off=run(script(5,{tilt:12}),{formWeights:models,formReview:false}).records;
check('with the review switched off the counter keeps its verdicts',off.length===5&&off.every(r=>r.quality==='pass'&&r.evidence.form===undefined),off.map(r=>r.error).join(','));
check('the fold that confirms the elbow rule is a fifth of the arm',RAISE_FOLD_CONFIRM===.2,RAISE_FOLD_CONFIRM);
console.log('PASS',passed,'arm form checks');
