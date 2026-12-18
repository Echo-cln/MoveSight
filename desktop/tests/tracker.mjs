import assert from 'node:assert/strict';
import {CorrectionTracker,repeatTips} from '../web/js/coach-tracker.mjs';
const depth={error:'squat_depth',manual:false},clean={error:null,manual:false},torso={error:'squat_torso',manual:false};
let passed=0;
const check=(name,ok,detail='')=>{assert(ok,name+' '+detail);passed++;console.log('PASS',name,detail)};

// A prompted issue that is gone on the very next repetition is acknowledged once.
let tracker=new CorrectionTracker();
assert.equal(tracker.review(depth),null);
const improved=tracker.review(clean);
check('improvement is acknowledged',improved?.kind==='improved'&&improved.cue==='squat_depth'&&/改善/.test(improved.text),improved?.text);
check('a clean repetition is not acknowledged twice',tracker.review(clean)===null);

// Three of the same issue in a row bring a specific tip, then again on the sixth.
tracker=new CorrectionTracker();
tracker.review(depth);tracker.review(depth);
const third=tracker.review(depth);
check('three in a row bring a tip',third?.kind==='repeat'&&third.run===3&&third.text===repeatTips.squat_depth&&third.cue==='squat_depth_repeat',third?.cue);
tracker.review(depth);tracker.review(depth);
check('the tip repeats every third',tracker.review(depth)?.run===6);
const loaded=new CorrectionTracker();
loaded.review({error:'goblet_depth',manual:false});loaded.review({error:'goblet_depth',manual:false});
const carried=loaded.review({error:'goblet_depth',manual:false});
check('a loaded squat uses the squat tip',carried?.cue==='squat_depth_repeat'&&carried.issue==='goblet_depth'&&carried.text===repeatTips.squat_depth,carried?.cue);
tracker.review(torso);
assert.equal(tracker.review(torso),null);
const switched=tracker.review(torso);
check('a different issue starts a new run',switched?.run===3&&switched.text===repeatTips.squat_torso);
check('every listed tip is a full sentence',Object.values(repeatTips).every(t=>t.startsWith('连续三次')&&t.length>16));
const other=new CorrectionTracker();
other.review({error:'curl_depth',manual:false});other.review({error:'curl_depth',manual:false});
check('an unlisted issue falls back to a generic tip',/连续三次幅度不足/.test(other.review({error:'curl_depth',manual:false})?.text));

// Manual repetitions are left alone and nothing is said on the first repetition.
tracker=new CorrectionTracker();
tracker.review(depth);
check('manual repetitions are ignored',tracker.review({error:'squat_depth',manual:true})===null);
tracker.review(depth);
check('a manual repetition does not change the run',tracker.review(depth)?.run===3);
assert.equal(new CorrectionTracker().review(depth),null);
assert.equal(new CorrectionTracker().review(clean),null);
check('nothing is said on the first repetition',true);
tracker.review(depth);tracker.reset();
assert.equal(tracker.review(depth),null);
check('reset forgets the run',true);
console.log('PASS',passed,'correction tracking checks');
