import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {PoseCoach,coachDefaults,releaseOptions,DROP_SCALE,SQUAT_DROP_RULE} from '../web/js/pose-coach.mjs';
import {EX} from '../web/js/library.mjs';
// Synthetic landmarks only: a person seen from the front, then from the side, squatting at a
// chosen depth. These check what the drop signal claims. How it fares on people is measured by
// tests/replay.mjs on annotated recordings.
const seed=readFileSync(new URL('pose-cycle-regression.mjs',import.meta.url),'utf8');
const extra=readFileSync(new URL('vision.mjs',import.meta.url),'utf8');
const {cases,frame}=Function(seed.slice(seed.indexOf('const mix='),seed.indexOf('function simulate'))+';'+
  extra.slice(extra.indexOf('const u='),extra.indexOf('function seq('))+';return {cases,frame}')();
let passed=0;
const check=(name,ok,detail='')=>{assert(ok,name+' '+detail);passed++;console.log('PASS',name,detail)};
const DROP={...coachDefaults,squatSignal:'drop'};

// One frame of a squat. `depth` is the fall of the hip as a share of its standing height above
// the ankle; the knee stays at its height in a frontal view and travels forward in a side view.
function pose(depth,{side=false,stand=.52,scale=1}={}){
  const ankle=.86,knee=.70,torso=.27,hip=stand+(ankle-stand)*depth;
  const points=Array.from({length:33},()=>null);
  const put=(i,x,y)=>points[i]={x:.5+(x-.5)*scale,y:.5+(y-.5)*scale,visibility:.98};
  for(const [h,k,a,off] of [[23,25,27,-.05],[24,26,28,.05]]){
    put(h,.5+off,hip);put(a,.5+off*1.1,ankle);
    put(k,.5+off*1.1+(side?.2*depth:0),side?knee-.04*depth:knee+(hip-stand)*.15);
    // Heel and toe on the floor, the foot pointing away from the camera's left.
    put(a+2,.5+off*1.1-.03,ankle+.01);put(a+4,.5+off*1.1+.05,ankle+.01);
  }
  put(11,.40,hip-torso);put(12,.60,hip-torso);
  put(13,.36,hip-torso+.05);put(14,.64,hip-torso+.05);
  for(const i of [0,2,5,7,8])put(i,.5+(i%2?1:-1)*.02,hip-torso-.12);
  return points;
}
// Squats at a frame rate: stand, descend, hold, rise, stand, with a standing pause after the
// last one so that its return can be confirmed. `edit(frame, fall, at, rep)` may change a
// frame; `fall` is the hip's fall as a share of its standing height at that moment.
function script(reps,{depth=.35,fps=15,down=600,hold=300,up=600,rest=800,side=false,edit}={}){
  const frames=[],period=1000/fps,duration=rest+down+hold+up;
  const add=(at,fall,n)=>{
    const f={at,aspect:.75,points:pose(fall,{side})};
    edit?.(f,fall,at,n);
    frames.push(f);
  };
  for(let n=0;n<reps;n++)for(let ms=0;ms<duration;ms+=period){
    let d=ms<rest?0:ms<rest+down?(ms-rest)/down:ms<rest+down+hold?1:ms<rest+down+hold+up?1-(ms-rest-down-hold)/up:0;
    d=Math.max(0,Math.min(1,d));d=d*d*(3-2*d);
    // A function gives each repetition its own depth.
    add(n*duration+ms,(typeof depth==='function'?depth(n):depth)*d,n);
  }
  for(let ms=duration;ms<duration+rest;ms+=period)add((reps-1)*duration+ms,0,reps);
  return frames;
}
function run(frames,options=DROP){
  const coach=new PoseCoach('squat','side','mediapipe',10,options),records=[],events=[];
  for(const f of frames){
    const r=coach.update(f);
    if(r.rep)records.push(r.rep);else if(r.incomplete)events.push({at:f.at,cue:r.cue});
  }
  return {records,events,coach};
}

// From the front the projected knee angle never bends: without depth estimates 0.16 counts
// nothing, while the hip's fall is plain to see.
const front=script(6);
const old=run(front,coachDefaults).records,byDrop=run(front).records;
check('0.16 counts no frontal squat without world landmarks',old.length===0);
check('the drop signal counts every frontal squat',byDrop.length===6,byDrop.map(r=>r.amplitude).join(','));
check('the reading is named in the evidence',byDrop.every(r=>r.evidence.metric==='hip_drop'));
check('the hip drop is recorded',Math.abs(byDrop[0].evidence.hipDrop-.35)<.02,byDrop[0].evidence.hipDrop);

// Depth verdicts: a shallow squat is counted and marked, a dip is not a repetition.
const shallow=run(script(4,{depth:.12})).records,dip=run(script(4,{depth:.05})).records;
check('a 12% squat is counted as too shallow',shallow.length===4&&shallow.every(r=>r.amplitude==='fail'&&r.error==='squat_depth'));
check('a 5% dip is not a repetition',dip.length===0);
check('the rule departs below the shallowest annotated squat',SQUAT_DROP_RULE[1]/DROP_SCALE<.09,'departs at '+(100*SQUAT_DROP_RULE[1]/DROP_SCALE).toFixed(1)+'%');

// Depth estimates do not enter: random world landmarks leave the count and the verdict alone.
const noise=script(5,{edit:f=>{f.world=f.points.map(p=>p?{x:p.x,y:p.y,z:.3*Math.sin(p.y*40),visibility:.9}:null)}});const noisy=run(noise).records,byWorld=run(noise,coachDefaults).records;
check('world landmarks are not consulted',noisy.length===5&&noisy.every(r=>r.amplitude==='pass'));
check('the same landmarks break the 3-D knee angle',byWorld.length<5,byWorld.length+' counted');

// The standing level follows the person and the camera, and never drifts between repetitions.
const closer=run(script(6,{edit:(f,fall,at,n)=>{if(n>=3)f.points=pose(fall,{scale:1.15})}})).records;
check('stepping closer to the camera keeps the count',closer.length===6,closer.length+' counted');
check('and the measured depth',closer.every(r=>Math.abs(r.evidence.hipDrop-.35)<.02),closer.map(r=>r.evidence.hipDrop?.toFixed(3)).join(' '));
const wider=run(script(6,{edit:(f,fall,at,n)=>{if(n>=3)f.points=pose(fall,{stand:.56})}})).records;
check('a lower stance keeps the count',wider.length===6,wider.length+' counted');
const steady=run(script(12)).records;
check('twelve repetitions in a row all count',steady.length===12,steady.length+' counted');
check('the measured depth does not drift',steady.every(r=>Math.abs(r.evidence.hipDrop-steady[0].evidence.hipDrop)<.015),steady.map(r=>r.evidence.hipDrop.toFixed(3)).join(' '));

// A slow descent is not a new standing pose, and a side view reads the same squat.
const slow=run(script(3,{down:1800,up:900})).records;
check('a 1.8-second descent still counts at full depth',slow.length===3&&slow.every(r=>r.amplitude==='pass'),slow.map(r=>r.evidence.hipDrop?.toFixed(3)).join(' '));
const side=run(script(4,{side:true})).records;
check('a side view counts the same way',side.length===4&&side.every(r=>r.amplitude==='pass'));

// Dynamic return and the return reminder behave on the drop signal as on the knee angle.
const fixed=run(script(4)).records,early=run(script(4),{...DROP,returnMode:'dynamic'}).records;
check('dynamic return confirms no later and keeps every verdict',early.length===fixed.length&&early.every((r,i)=>r.end<=fixed[i].end&&r.amplitude===fixed[i].amplitude&&r.quality===fixed[i].quality),
  'fixed '+fixed.map(r=>r.evidence.confirmMs).join('/')+' ms held, dynamic '+early.map(r=>r.evidence.confirmMs).join('/'));
// Stopping 40% down on the way up: one reminder, and the repetition still counts once finished.
// (The frames of the next repetition fall inside the stall too, so one repetition is left.)
const stall=(f,fall,at)=>{if(at>=1800&&at<3900)f.points=pose(.35*.4)};
const paused=run(script(2,{edit:stall}),{...DROP,returnMode:'dynamic',incompleteReturn:true});
check('stopping short of the top brings one reminder',paused.events.length===1&&paused.events[0].cue==='squat_return','at '+paused.events[0]?.at+' ms');
check('the paused repetition still counts',paused.records.length>=1&&paused.records[0].quality==='pass'&&paused.records[0].warning==='squat_return',
  'ended at '+paused.records[0]?.end+' ms');

// A hold of 700 ms just below the top ends the repetition instead of leaving it open.
const barely=(f,fall,at)=>{if(at>=1900&&at<4300)f.points=pose(.35*.25)};
const held=run(script(2,{edit:barely}),{...DROP,returnMode:'dynamic',incompleteReturn:true});
check('a hold just below the top closes the repetition',held.records.length>=1&&held.records[0].end<4300,'ended at '+held.records[0]?.end+' ms');
check('and is reported as an incomplete return',held.records[0]?.warning==='squat_return');

// A hidden knee (0.16 already tolerates a hidden ankle through its trunk-visible rule): the
// Kalman bridge keeps the cycle alive on predicted readings.
const hide=(f,fall,at)=>{if(at>=1700&&at<2100)for(const i of [25,26])f.points[i].visibility=.1};
const lost=run(script(2,{edit:hide}),DROP).records,kept=run(script(2,{edit:hide}),{...DROP,kalman:true}).records;
check('a 400 ms hidden knee loses the repetition',lost.length<2,lost.length+' counted');
check('the Kalman bridge keeps it',kept.length===2&&kept.some(r=>r.evidence.bridgedFrames>0),'bridged '+kept.map(r=>r.evidence.bridgedFrames).join('/'));

// A trained deviation corrects a squat only once the session has its own reference, and only
// when its model transfers well enough to accuse anyone.
const depthModel={id:'test',warmup:4,errors:{ERR_SHALLOW_SQUAT:{features:['drop'],relative:['drop'],mean:[0],scale:[1],coef:[-1],bias:0,threshold:.8,clear:.6,band:[0,91],flag:true}}};
const LIVE={...DROP,returnMode:'dynamic',formReview:true,formWeights:depthModel};
const mixed=run(script(8,{depth:n=>n>=6?.22:.35}),LIVE);
check('a squat shallower than the person\'s own is corrected after the warm-up',mixed.records.length===8&&mixed.records[6].error==='squat_depth'&&mixed.records[6].quality==='fail',mixed.records.map(r=>r.quality).join(','));
check('before the reference exists the fixed depth rule decides',mixed.records.slice(0,4).every(r=>r.amplitude==='pass'&&r.quality==='pass')&&mixed.records[0].evidence.form.review.checks[4].status==='warming');
check('the person\'s deep squats stay valid',mixed.records.slice(0,6).every(r=>r.quality==='pass'));
check('the review keeps its evidence',mixed.records[6].evidence.form.reference>=4&&mixed.records[6].evidence.form.review.checks[4].verdict==='likely');
check('the knee-angle depth review of the set yields to it',mixed.records[6].evidence.review===null);
const untrained=run(script(8,{depth:n=>n>=6?.22:.35}),DROP);
check('without the review the same squat passes the fixed rule',untrained.records.length===8&&untrained.records.every(r=>r.quality==='pass'));
// A model marked not to accuse stays a note even when it says "likely".
const noteModel={id:'test',warmup:2,errors:{ERR_KNEES_FORWARD:{features:['kneeAhead'],relative:[],mean:[0],scale:[1],coef:[1],bias:0,threshold:.5,clear:.3,band:[45,91],flag:false}}};
const noted=run(script(4,{side:true,edit:f=>{f.viewAngle=80}}),{...LIVE,formWeights:noteModel});
const note=noted.records.at(-1)?.evidence.form.review.checks[3];
check('a view-dependent deviation is scored once the view is known',note?.status==='scored'&&note?.verdict==='likely',note?.status+' '+note?.verdict);
check('a model that does not accuse leaves the squat valid',noted.records.length===4&&noted.records.every(r=>r.quality==='pass'&&!r.error));
const unviewed=run(script(4,{side:true}),{...LIVE,formWeights:noteModel});
check('without a view estimate it stays unconfirmed',unviewed.records.at(-1)?.evidence.form.review.checks[3].status==='uncheckedView');

// The whole library still cycles once with what the application ships with.
let ok=0;
for(const id of Object.keys(EX)){
  const pc=new PoseCoach(id,EX[id].camera,'mediapipe',2,releaseOptions),records=[];
  for(let i=0;i<=42;i++){
    const t=Math.max(0,Math.min((i-6)/12,1,(35-i)/12)),f=frame(cases[id],t,i*100);
    // Hand exercises are keyed on the finger landmarks, which the base frame leaves out.
    if(cases[id][0].i)for(const k of [19,20])f.points[k]={x:.72-.022*t,y:.39+.05*t,visibility:.98};
    const r=pc.update(f);
    if(r.rep)records.push(r.rep);
  }
  if(records.length===1&&records[0].quality==='pass')ok++;
  else console.log('BAD',id,records.map(r=>r.error||r.quality||r.seconds));
}
check('all 43 exercises cycle once with the release options',ok===43,ok+'/43');
console.log('PASS',passed,'squat drop checks');
