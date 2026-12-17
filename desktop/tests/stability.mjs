import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {PoseCoach,measure} from '../web/js/pose-coach.mjs';
import {EX} from '../web/js/library.mjs';
import {viewAngle,viewBand} from '../web/js/view.mjs';
// Synthetic landmarks only. These check that each 0.17 technique does what it claims and
// that the whole library still cycles with every technique switched on. They say nothing
// about human-video accuracy; tests/replay.mjs measures that on annotated recordings.
const seed=readFileSync(new URL('pose-cycle-regression.mjs',import.meta.url),'utf8');
const extra=readFileSync(new URL('vision.mjs',import.meta.url),'utf8');
const {cases,frame}=Function(seed.slice(seed.indexOf('const mix='),seed.indexOf('function simulate'))+';'+
  extra.slice(extra.indexOf('const u='),extra.indexOf('function seq('))+';return {cases,frame}')();
const all={smooth:true,kalman:true,metricFilter:'oneEuro',returnMode:'dynamic',incompleteReturn:true,autoView:true,worldBelow:55,rebase:true};
const V016={},V017=all;
let passed=0;
const check=(name,ok,detail='')=>{assert(ok,name+' '+detail);passed++;console.log('PASS',name,detail)};

// Runs one exercise cycle at 10 frames per second: start, descent, hold, return, stand.
function seq(id,cycle,mode='normal',options=V016,edit,until=42){
 const pc=new PoseCoach(id,EX[id].camera,'mediapipe',2,options),records=[],events=[];
 for(let i=0;i<=until;i++){
  const t=mode==='still'?0:Math.max(0,Math.min((i-6)/12,1,(35-i)/12));
  const f=frame(cycle,t,i*100);
  if(cycle[0].i)for(const k of [19,20])f.points[k]={x:.72-.022*t,y:.39+.05*t,visibility:.98};
  if(mode==='drop'&&i>=16&&i<26)f.points=[];
  edit?.(f,i,t);
  const r=pc.update(f);
  if(r.rep)records.push(r.rep);else if(r.incomplete)events.push({at:f.at,cue:r.cue});
 }
 return {records,events,coach:pc};
}
let ok=0;
for(const id of Object.keys(EX)){
 const c=cases[id],{records}=seq(id,c,'normal',V017),still=seq(id,c,'still',V017).records,drop=seq(id,c,'drop',V017).records;
 if(records.length===1&&records[0].quality==='pass'&&(id==='forearmPlank'||(still.length===0&&drop.length===0)))ok++;
 else console.log('BAD',id,records.map(r=>r.error||r.quality||r.seconds),still.length,drop.length);
}
assert.equal(ok,42);
check('all 42 exercises cycle with every technique on',true);

// Dynamic return: the same cycle is confirmed earlier, without changing the verdict.
const slow=seq('squat',cases.squat).records[0],fast=seq('squat',cases.squat,'normal',{returnMode:'dynamic'}).records[0];
check('dynamic return confirms sooner',fast.end<=slow.end-100,'0.16 at '+slow.end+' ms, dynamic at '+fast.end+' ms');
check('dynamic return keeps the verdict',fast.amplitude===slow.amplitude&&fast.quality===slow.quality&&Math.abs(fast.evidence.range-slow.evidence.range)<1,'confirm held '+fast.evidence.confirmMs+' ms');
const ratio=seq('calf',cases.calf,'normal',{returnMode:'dynamic'}).records[0],calf=seq('calf',cases.calf).records[0];
check('ratio families keep their return level',ratio.amplitude===calf.amplitude&&ratio.end<=calf.end,'0.16 at '+calf.end+' ms, dynamic at '+ratio.end+' ms');

// Incomplete return: stopping halfway up brings one reminder, and a later finish still counts.
const freeze=f=>{if(f.at>=2900&&f.at<4400)f.points=frame(cases.squat,.5,f.at).points};
const stuckOld=seq('squat',cases.squat,'normal',V016,freeze,50),stuck=seq('squat',cases.squat,'normal',{returnMode:'dynamic',incompleteReturn:true},freeze,50);
check('0.16 says nothing on an incomplete return',stuckOld.records.length===1&&stuckOld.events.length===0);
check('incomplete return brings one reminder',stuck.events.length===1&&stuck.events[0].cue==='squat_return','at '+stuck.events[0]?.at+' ms');
check('a paused repetition that finishes still counts',stuck.records.length===1&&stuck.records[0].quality==='pass');

// Kalman bridge: a 400 ms hidden knee in the middle of a cycle no longer discards the repetition.
// (0.16 already tolerates a hidden ankle through its trunk-visible rule; it has no such rule for the knee.)
const hidden=f=>{if(f.at>=1900&&f.at<=2200)f.points[25]={x:f.points[25].x,y:f.points[25].y,visibility:.1}};
const lost=seq('squat',cases.squat,'normal',V016,hidden),kept=seq('squat',cases.squat,'normal',{kalman:true},hidden);
check('0.16 loses the cycle when a knee hides for 400 ms',lost.records.length===0);
check('Kalman bridge keeps the cycle',kept.records.length===1&&kept.records[0].evidence.bridgedFrames===2,'bridged frames '+kept.records[0]?.evidence.bridgedFrames);

// Auto view: the knee is read in the image plane once the body is turned toward a side view.
const turned=(f,yaw)=>{
 const r=yaw*Math.PI/180,w=.16,side=i=>(i%2?1:-1)*w/2;
 f.world=f.points.map(p=>p?{x:p.x,y:p.y,z:0,visibility:p.visibility}:null);
 for(const i of [23,24,25,26,27,28,11,12])f.world[i]={x:f.points[i].x+side(i)*Math.cos(r),y:f.points[i].y,z:side(i)*Math.sin(r),visibility:.9};
};
const front=seq('squat',cases.squat,'normal',{autoView:true,worldBelow:55},(f)=>turned(f,10)).coach;
const side=seq('squat',cases.squat,'normal',{autoView:true,worldBelow:55},(f)=>turned(f,80)).coach;
const fixed=seq('squat',cases.squat,'normal',V016,(f)=>turned(f,80)).coach;
check('frontal body uses world coordinates',front.projection==='front','yaw '+front.viewEstimate?.angle?.toFixed(1));
check('side-on body uses the image plane',side.projection==='side','yaw '+side.viewEstimate?.angle?.toFixed(1));
check('0.16 always uses world coordinates for squats',fixed.projection==='front');
check('2-D width fallback reports low confidence',viewAngle(frame(cases.squat,0,0).points).confidence<=.4);
assert.equal(viewBand(12),'front');assert.equal(viewBand(45),'oblique');assert.equal(viewBand(88),'side');
check('view bands are named',true);

// Rebase: stepping closer to the camera between cycles moves the baseline with the person.
// The synthetic ankle would leave the frame at a larger step, so 1.2 is used here.
const closer=f=>{if(f.at>=3900){const h=f.points[23];for(let i=0;i<33;i++){const p=f.points[i];if(p)f.points[i]={x:h.x+(p.x-h.x)*1.2,y:h.y+(p.y-h.y)*1.2,visibility:p.visibility}}}};
const stale=seq('squat',cases.squat,'normal',V016,closer,52).coach,moved=seq('squat',cases.squat,'normal',{rebase:true},closer,52).coach;
check('0.16 keeps the old baseline',Math.abs(stale.base.L/moved.base.L-1/1.2)<.02,'L ratio '+(stale.base.L/moved.base.L).toFixed(3));
check('rebase adopts the new distance',Math.abs(moved.base.L/stale.base.L*1.2-1)<.02||moved.base.L>stale.base.L*1.15,'L '+stale.base.L.toFixed(3)+' -> '+moved.base.L.toFixed(3));

// Landmark smoothing leaves every verdict untouched on clean synthetic input.
const smooth=seq('pushup',cases.pushup,'normal',{smooth:true,metricFilter:'oneEuro'}).records[0],raw=seq('pushup',cases.pushup).records[0];
check('smoothing keeps a clean cycle',smooth.amplitude===raw.amplitude&&Math.abs(smooth.evidence.peak-raw.evidence.peak)<2,'peak '+raw.evidence.peak.toFixed(1)+' -> '+smooth.evidence.peak.toFixed(1));
const sag=seq('pushup',[cases.pushup[0],{...cases.pushup[1],h:[.51,.86]}],'normal',V017).records[0];
check('push-up sag still detected with everything on',sag?.error==='pushup_alignment');
console.log('PASS',passed,'stability checks');
