import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {PoseCoach,coachDefaults,releaseOptions,RAISE_SCALE,RAISE_RISE_RULE,armSwing} from '../web/js/pose-coach.mjs';
import {EX} from '../web/js/library.mjs';
// Synthetic landmarks only: a standing person raising the straightened arm, seen from the front,
// from the side (the arm pointing at the camera) and from in between. These check what the rise
// signal claims. How it fares on people is measured by tests/replay.mjs on annotated recordings.
const seed=readFileSync(new URL('pose-cycle-regression.mjs',import.meta.url),'utf8');
const extra=readFileSync(new URL('vision.mjs',import.meta.url),'utf8');
const {cases,frame}=Function(seed.slice(seed.indexOf('const mix='),seed.indexOf('function simulate'))+';'+
  extra.slice(extra.indexOf('const u='),extra.indexOf('function seq('))+';return {cases,frame}')();
let passed=0;
const check=(name,ok,detail='')=>{assert(ok,name+' '+detail);passed++;console.log('PASS',name,detail)};
const RISE={...coachDefaults,armSignal:'rise'};

// One frame. `lift` is how far the arm has swung up from hanging, in degrees: 0 hanging, 90 level
// with the shoulder, 180 overhead. `depth` is the share of the swing that points at the camera
// instead of across the image (0 frontal, 1 the arm points at the camera).
function pose(lift,{depth=0,scale=1,seen=.98,hang=.9}={}){
  const points=Array.from({length:33},()=>null);
  const put=(i,x,y,visibility=.98)=>points[i]={x:.5+(x-.5)*scale,y:.5+(y-.5)*scale,visibility};
  const hip=.52,torso=.27,sy=hip-torso;
  put(23,.45,hip);put(24,.55,hip);
  for(const h of [23,24]){const off=h===23?-.05:.05;
    put(h+2,.5+off,.70);put(h+4,.5+off,.86);put(h+6,.5+off-.03,.87);put(h+8,.5+off+.05,.87);
  }
  put(11,.40,sy);put(12,.60,sy);
  // The left arm hangs; the right one swings.
  put(13,.38,sy+.13,hang);put(15,.37,sy+.28,hang);
  const a=lift*Math.PI/180,side=Math.sin(a)*(1-depth),up=Math.cos(a);
  put(14,.60+.14*side,sy+.14*up,seen);put(16,.60+.28*side,sy+.28*up,seen);
  for(const i of [0,2,5,7])put(i,.5+(i%2?1:-1)*.02,sy-.12);
  return points;
}
// Raises at a frame rate: rest, raise, hold, lower, rest, with a pause after the last one so that
// its return can be confirmed. `restLift` keeps the arm partly raised between repetitions.
function script(reps,{lift=115,fps=15,depth=0,up=900,hold=200,down=900,rest=900,scale=1,restLift=0,seen=.98,hang=.9,edit}={}){
  const frames=[],period=1000/fps,duration=rest+up+hold+down;
  const add=(at,l,n)=>{
    const f={at,aspect:.75,points:pose(l,{depth,scale:typeof scale==='function'?scale(n):scale,seen,hang})};
    edit?.(f,l,at,n);
    frames.push(f);
  };
  for(let n=0;n<reps;n++)for(let ms=0;ms<duration;ms+=period){
    const peak=typeof lift==='function'?lift(n):lift;
    const share=ms<rest?0:ms<rest+up?(ms-rest)/up:ms<rest+up+hold?1:ms<rest+up+hold+down?1-(ms-rest-up-hold)/down:0;
    // Eased, as a person moves: slow at the ends, quick in the middle.
    const eased=share*share*(3-2*share);
    add(n*duration+ms,restLift+(peak-restLift)*eased,n);
  }
  for(let ms=duration;ms<duration+rest;ms+=period)add((reps-1)*duration+ms,restLift,reps);
  return frames;
}
function run(frames,options=RISE){
  const coach=new PoseCoach('lateralRaise','front','mediapipe',10,options),records=[],events=[];
  for(const f of frames){
    const r=coach.update(f);
    if(r.rep)records.push(r.rep);else if(r.incomplete)events.push({at:f.at,cue:r.cue});
  }
  return {records,events,coach};
}

// The reading is the wrist's share of the way from hanging to level with the shoulder, in a
// straight line: a straight arm swung by an angle has risen by 1 minus its cosine.
const rest=-.28/Math.hypot(.05,.27);
const travel=deg=>1-Math.cos(deg*Math.PI/180);
check('hanging reads zero, level 250, overhead 500',armSwing(rest,rest)===0&&Math.abs(armSwing(0,rest)-RAISE_SCALE)<1e-9&&Math.abs(armSwing(-rest,rest)-2*RAISE_SCALE)<1e-9);
check('a wrist below its hanging level reads zero, not a negative number',armSwing(rest*1.1,rest)===0,armSwing(rest*1.1,rest));
check('an arm swaying by three percent of its hanging height moves the reading by seven and a half units',Math.abs(armSwing(rest*.97,rest)-.03*RAISE_SCALE)<1e-9,(.03*RAISE_SCALE).toFixed(1));
check('without a usable hanging level the rise itself serves',armSwing(.2,.2)===0&&Math.abs(armSwing(.2,-.3)-.5*80)<1e-9,armSwing(.2,-.3));

// From the front both signals work and agree. Seen from the side the arm points at the camera:
// its projection stays on the vertical through the shoulder, so the projected angle never bends
// and 0.16 counts nothing, while the wrist still rises to the shoulder.
const front=script(6);
const byAngle=run(front,coachDefaults).records,byRise=run(front).records;
check('from the front 0.16 counts every raise',byAngle.length===6,byAngle.length+' counted');
check('and so does the rise signal, at the same moments',byRise.length===6&&byRise.every((r,i)=>Math.abs(r.end-byAngle[i]?.end)<=135),byRise.map((r,i)=>String(r.end-byAngle[i]?.end)).join(' '));
const profile=script(6,{depth:1,lift:80}),oblique=script(6,{depth:.5,lift:80});
const oldSide=run(profile,coachDefaults).records,side=run(profile).records,slanted=run(oblique).records;
check('0.16 counts no raise seen from the side',oldSide.length===0,oldSide.length+' counted');
check('the rise signal counts every raise seen from the side',side.length===6,side.length+' counted');
check('and from in between',slanted.length===6,slanted.length+' counted');
check('the reading is named in the evidence',byRise.every(r=>r.evidence.metric==='wrist_rise'));
const expected=-rest*travel(115);
check('the swing of the arm is read from the wrist',byRise.every(r=>Math.abs(r.evidence.wristAngle-90*travel(115))<2),byRise.map(r=>r.evidence.wristAngle).join(' '));
check('and its rise above the hanging level is recorded',byRise.every(r=>Math.abs(r.evidence.wristRise-expected)<.03),byRise[0].evidence.wristRise+' expected '+expected.toFixed(3));
check('as a share of the way to the shoulder',byRise.every(r=>Math.abs(r.evidence.wristTravel-100*travel(115))<1&&r.evidence.travelGoal===100*RAISE_RISE_RULE[3]/RAISE_SCALE),byRise.map(r=>r.evidence.wristTravel).join(' ')+' / '+byRise[0].evidence.travelGoal);
check('the return was seen',byRise.every(r=>r.evidence.returnSeen===true));
check('both read the same from every direction',[side,slanted].every(list=>list.length===6&&list.every(r=>Math.abs(r.evidence.wristAngle-90*travel(80))<2&&Math.abs(r.evidence.wristRise+rest*travel(80))<.05)),[side[0],slanted[0]].map(r=>r.evidence.wristAngle+'° '+r.evidence.wristRise?.toFixed(2)).join(' | '));

// Amplitude: a half raise is counted and marked, a small swing of the arm is not a repetition.
const half=run(script(4,{lift:60})).records,shrug=run(script(4,{lift:40})).records,dip=run(script(4,{lift:25})).records;
check('a 60-degree raise is counted as too low',half.length===4&&half.every(r=>r.amplitude==='fail'&&r.error==='lateralRaise_depth'),half.map(r=>r.amplitude).join(','));
check('a 40-degree swing is not a repetition',shrug.length===0,shrug.length+' counted');
check('a 25-degree swing is not a repetition',dip.length===0,dip.length+' counted');
check('the rule wants 30% of the way before it counts a raise',RAISE_RISE_RULE[2]===75&&RAISE_RISE_RULE[1]===45,RAISE_RISE_RULE.join());
const low=run(script(4,{lift:80})).records,levelRaise=run(script(4,{lift:90})).records;
check('an 80-degree raise is low for everybody',low.length===4&&low.every(r=>r.amplitude==='fail'),low.map(r=>r.evidence.wristTravel+' '+r.amplitude).join(', '));
check('a raise to the shoulder\'s level passes the fixed rule',levelRaise.length===4&&levelRaise.every(r=>r.amplitude==='pass'),levelRaise.map(r=>r.evidence.wristTravel+' '+r.amplitude).join(', '));

// The level is measured against the shoulder, so the distance to the camera and an arm kept
// partly raised between repetitions change nothing.
const closer=run(script(6,{scale:n=>n>=3?1.2:1})).records;
check('stepping closer to the camera keeps the count',closer.length===6,closer.length+' counted');
check('and the measured rise',closer.every(r=>Math.abs(r.evidence.wristRise-expected)<.03),closer.map(r=>r.evidence.wristRise?.toFixed(3)).join(' '));
const held=run(script(6,{restLift:40})).records;
check('an arm kept partly raised between repetitions loses nothing',held.length===6&&held.every(r=>r.amplitude==='pass'),held.map(r=>r.amplitude).join(','));

// A hold at the top, however long, is still inside one repetition: the hanging level is taken
// from between repetitions and does not drift up to the arm while it is held there.
const long=run(script(4,{hold:4000})).records;
check('a four-second hold at the top is one repetition',long.length===4&&long.every(r=>r.amplitude==='pass'),long.map(r=>r.amplitude).join(','));
check('and does not shrink the next raise',long.every(r=>Math.abs(r.evidence.wristRise-expected)<.03),long.map(r=>r.evidence.wristRise?.toFixed(3)).join(' '));
check('confirmed after the arm came down, not during the hold',long.every((r,i)=>r.end>=i*5900+900+4000+300),long.map(r=>r.end).join(' '));

// The end of a lowering is where the arm goes behind the body. A wrist that was about to hang
// when it left the frame, and stays out, has brought the arm down.
const raised=new Set();
const hideBelow=limit=>(f,l,at,n)=>{if(l>60)raised.add(n);if(raised.has(n)&&l<limit)f.points[16]=null;};
const hidden=run(script(5,{edit:hideBelow(30)})).records;
check('a wrist that vanishes near the bottom still closes the repetition',hidden.length===5&&hidden.every(r=>r.amplitude==='pass'),hidden.map(r=>r.amplitude).join(','));
check('and the repetition says its return was not seen',hidden.every(r=>r.evidence.returnSeen===false));
const topHidden=run(script(3,{edit:(f,l)=>{if(l>60)f.points[16]=null;}})).records;
check('a wrist hidden whenever the arm is up counts nothing',topHidden.length===0,topHidden.length+' counted');

// Behind the body the elbow goes first. The rise needs the shoulder, the hip and the wrist only.
const noElbow=script(6,{edit:f=>{f.points[14]=null}});
check('without an elbow the rise signal still counts',run(noElbow).records.length===6,run(noElbow).records.length+' counted');
check('while the arm angle counts nothing',run(noElbow,coachDefaults).records.length===0);
const dimWrist=run(script(6,{seen:.4})).records;
check('a wrist seen at .4 still counts by its rise',dimWrist.length===6,dimWrist.length+' counted');
check('a wrist seen at .2 does not',run(script(6,{seen:.2})).records.length===0,run(script(6,{seen:.2})).records.length+' counted');

// A hanging arm seen better than the moving one must not draw the count to itself: 0.16 follows
// the better-seen arm and counts nothing, the rise signal follows the rising wrist.
const dim=run(script(5,{seen:.75})).records;
check('the rising arm is followed even when the hanging one is seen better',dim.length===5&&dim.every(r=>r.evidence.side===1),dim.length+' counted, sides '+dim.map(r=>r.evidence.side).join(','));
check('by the arm angle the better-seen hanging arm is followed instead',run(script(5,{seen:.75}),coachDefaults).records.length===0);

// An arm that is up and down within a moment has been jerked, not raised.
const jerk=run(script(3,{up:250,hold:50,down:250,rest:1500})).records;
check('a jerk of half a second is not a repetition',jerk.length===0,jerk.length+' counted');

// The hanging level is a proportion of the body and outlives a gap in tracking: the gap falls in
// the rest before the second repetition and still leaves it a moment to get ready again.
const whole=script(5,{rest:1600}),start=1600+900+200+900;
const gap=whole.filter(f=>f.at<start+200||f.at>start+1200);
const afterGap=run(gap).records;
check('a one-second gap in tracking between repetitions costs no repetition',afterGap.length===5,afterGap.length+' counted');
check('nor the measured rise',afterGap.every(r=>Math.abs(r.evidence.wristRise-expected)<.03),afterGap.map(r=>r.evidence.wristRise?.toFixed(3)).join(' '));

// The reminder for a return that stops short works on the rise as on the hip's fall.
const stalled=(f,l,at,n)=>{if(at>=1800&&at<3900)f.points=pose(40)};
const paused=run(script(2,{edit:stalled}),{...RISE,returnMode:'dynamic',incompleteReturn:true});
check('stopping short of the rest brings one reminder',paused.events.length===1&&paused.events[0].cue==='lateralRaise_return','at '+paused.events[0]?.at+' ms');
check('the paused repetition still counts',paused.records.length>=1&&paused.records[0].quality==='pass','ended at '+paused.records[0]?.end+' ms');

// Every exercise still cycles once with what the application ships with and the rise signal on.
let ok=0;
for(const id of Object.keys(EX)){
  const pc=new PoseCoach(id,EX[id].camera,'mediapipe',2,{...releaseOptions,armSignal:'rise'}),records=[];
  for(let i=0;i<=42;i++){
    const t=Math.max(0,Math.min((i-6)/12,1,(35-i)/12)),f=frame(cases[id],t,i*100);
    // Hand exercises are keyed on the finger landmarks, which the base frame leaves out.
    if(cases[id][0].i)for(const k of [19,20])f.points[k]={x:.72-.022*t,y:.39+.05*t,visibility:.98};
    const r=pc.update(f);
    if(r.rep)records.push(r.rep);
  }
  if(records.length===1&&records[0].quality==='pass')ok++;
}
check('every exercise still cycles once with the rise signal on',ok===Object.keys(EX).length,ok+' of '+Object.keys(EX).length);
check('the scale is exported for the training scripts',RAISE_SCALE===250);
console.log('PASS',passed,'arm rise checks');
