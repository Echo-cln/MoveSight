import assert from 'node:assert/strict';
import {expandRules} from '../web/js/feedback.mjs';
import {EX} from '../web/js/library.mjs';
import {repeatTips} from '../web/js/coach-tracker.mjs';
// The rule table drives names, on-screen guidance and voice lines. Every cue the counter can
// emit must resolve to a rule, or the application falls back to the exercise's generic text.
// The application starts from its earlier squat and push-up rules; the other entries are added here.
const stub=id=>({id,name:id,cue:id,basis:id,views:['front','side','oblique']});
const checks={squat:['squat_depth','squat_knee','squat_tempo'].map(stub),pushup:['pushup_alignment','pushup_depth'].map(stub),goblet:['goblet_depth'].map(stub),barbellSquat:['barbellSquat_depth'].map(stub)};
expandRules(checks);
const ids=Object.fromEntries(Object.entries(checks).map(([k,v])=>[k,new Set(v.map(r=>r.id))]));
let passed=0;
const check=(name,ok,detail='')=>{assert(ok,name+' '+detail);passed++;console.log('PASS',name,detail)};
for(const ex of ['squat','goblet','barbellSquat'])for(const cue of ['squat_return','squat_heel','squat_knee','squat_side','squat_knees_forward'])
  assert(ids[ex].has(cue),ex+' '+cue);
check('every squat family carries the taxonomy rules',true);
for(const cue of ['squat_depth_repeat','squat_torso_repeat','squat_knee_repeat'])assert(ids.squat.has(cue),cue);
assert(!ids.goblet.has('goblet_depth_repeat'));
check('repeat tips live under the plain squat and are looked up by tip id',true);
for(const [id] of Object.entries(repeatTips))assert(ids[id.slice(0,id.indexOf('_'))].has(id+'_repeat'),id);
check('every repeat tip is a rule',true);
for(const ex of ['lunge','pushup','bridge','deadbug','calf','curl','press','row','deadlift','hammerCurl','inclinePushUp','romanian','singleCalf','lowCableCurl','machineShoulderPress'])assert(ids[ex].has(ex.replace(/^(hammerCurl|lowCableCurl)$/,'curl').replace(/^(inclinePushUp)$/,'pushup').replace(/^(romanian)$/,'deadlift').replace(/^(singleCalf)$/,'calf').replace(/^(machineShoulderPress)$/,'press')+'_return'),ex);
check('cyclic exercises and their variants carry the return reminder',true);
for(const cue of ['lateralRaise_depth','lateralRaise_control','lateralRaise_return','lateralRaise_bent','lateralRaise_shoulder','lateralRaise_head','lateralRaise_forward'])assert(ids.lateralRaise.has(cue),cue);
check('the lateral raise carries its counting cues, its return reminder and its taxonomy rules',true);
const all=Object.values(checks).flat();
check('every rule has a name, a cue and a basis',all.every(r=>r.id&&r.name&&r.cue&&r.basis));
const views=id=>checks.squat.find(r=>r.id===id).views.join();
check('the heel rule names every view and the knee-forward rule the side half',views('squat_heel')==='front,side,oblique'&&views('squat_knees_forward')==='side,oblique');
check('the side-lean rule names the frontal half',views('squat_side')==='front,oblique');
const raiseViews=id=>checks.lateralRaise.find(r=>r.id===id).views.join();
check('the trained raise rules name the frontal half, its control, depth and return rules every view',['lateralRaise_bent','lateralRaise_shoulder','lateralRaise_head','lateralRaise_forward'].every(id=>raiseViews(id)==='front,oblique')&&['lateralRaise_control','lateralRaise_depth','lateralRaise_return'].every(id=>raiseViews(id)==='front,side,oblique'));
console.log('PASS',passed,'feedback rule checks');
