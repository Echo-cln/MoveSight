import assert from 'node:assert/strict';
import {PoseCoach,coachDefaults,releaseOptions,measure,supportedExercises,RULE,EXTENSION_SCALE} from '../web/js/pose-coach.mjs';
import {EX} from '../web/js/library.mjs';
import {expandRules} from '../web/js/feedback.mjs';
import {repeatTips} from '../web/js/coach-tracker.mjs';
import {evidenceText} from '../web/js/report.mjs';
import {exportMetrics} from '../web/js/evaluate.mjs';
// Synthetic landmarks only: a standing person swinging a straight arm back and up, seen from the
// side of the arm (the arm crosses the picture), from straight ahead (it only rises) and from in
// between. These check what the counter claims. How it fares on people is measured by
// tests/replay.mjs on the annotated recordings (docs/优化记录_V0.18.md).
let passed=0;
const check=(name,ok,detail='')=>{assert(ok,name+' '+detail);passed++;console.log('PASS',name,detail)};
const ID='shoulderExtension',BEHIND='手臂被身体挡住 · 请移到抬起手臂的一侧拍摄';
const TORSO=.27,ARM=.27,HIP=.52;

// One frame. `back` and `front` are how far the right arm has swung from hanging, in degrees:
// backwards, and forwards (the swing after a repetition). `side` is the share of a swing that
// shows across the picture: 1 from the side of the arm, 0 from straight ahead. `sign` -1 has
// backwards go to the left of the picture, 1 to its right (the person turned round). `tilt`
// leans the trunk forward, `low` hangs the wrist lower than usual, `seen` is the visibility of
// the working wrist, `other` raises the other arm forwards and up. `bend` folds the forearm
// back on the upper arm by so many degrees, `shrug` lifts the working shoulder towards the
// head, `turn` carries the other shoulder backwards (the trunk turning), `wide` is how far the
// working shoulder sits from the middle of the trunk, the other as far again on its other side
// (.09: as wide as the hips, the trunk exactly TORSO long; a side view shows them closer).
// `face` is how far the nose sits from the middle of the shoulders in the picture, in torso
// lengths: by default a tenth of it ahead of them, opposite to where backwards goes, as of a
// person seen from the side; 0 sets it over the middle, as from straight ahead.
function pose({back=0,front=0,side=1,sign=-1,tilt=0,low=0,seen=.98,other=0,bend=0,shrug=0,turn=0,wide=.09,narrow=.03,face}={}){
  const points=Array.from({length:33},()=>null);
  const put=(i,x,y,visibility=.98)=>{points[i]={x,y,visibility}};
  const lean=tilt*Math.PI/180,dx=Math.sin(lean)*TORSO;
  // The working shoulder sits above its hip, so that an upright trunk is exactly TORSO long;
  // a leaning trunk carries the shoulders forwards (to the right) while the hips stay. Seen from
  // the side of the arm, the other shoulder shows close to it.
  put(23,.5-.09,HIP);put(24,.5+.09,HIP);
  for(const h of [23,24]){const off=h===23?-.09:.09;put(h+2,.5+off,.70);put(h+4,.5+off,.86);put(h+6,.5+off-.03,.87);put(h+8,.5+off+.05,.87);}
  const sx=.5+dx,sy=HIP-TORSO*Math.cos(lean),ox=sx-narrow-turn;
  put(11,ox,sy);put(12,sx+wide,sy-shrug);
  const a=(back-front)*Math.PI/180,across=sign*Math.sin(a)*ARM*side,up=Math.cos(a)*ARM;
  // The upper arm follows the swing; the forearm is turned on by the fold.
  const b=a+bend*Math.PI/180,fold=sign*Math.sin(b)*ARM*side;
  put(14,sx+wide+across*.5,sy-shrug+up*.5);put(16,sx+wide+across*.5+fold*.5,sy-shrug+up*.5+Math.cos(b)*ARM*.5+low,seen);
  const b2=other*Math.PI/180;
  put(13,ox+Math.sin(b2)*ARM*.5,sy+Math.cos(b2)*ARM*.5);put(15,ox+Math.sin(b2)*ARM,sy+Math.cos(b2)*ARM);
  for(const i of [2,5,7])put(i,sx+(i%2?1:-1)*.02,sy-.12);
  put(0,(ox+sx+wide)/2+(face??-sign*.1),sy-.12);
  put(8,sx+.05,sy-.14);
  return points;
}
// World landmarks for the same person (metres, y down, z away from the camera), standing square
// to the camera with the shoulders as wide as in the picture, their axis turned `turn` degrees
// against the hips' in the horizontal plane. Trunk, head and the working arm are placed; the rest
// is not seen.
function worldPose({turn=0,wide=.09}={}){
  const w=Array.from({length:33},()=>undefined),put=(i,x,y,z)=>{w[i]={x,y,z,visibility:.98}};
  const a=turn*Math.PI/180,place=(x,y)=>[x*Math.cos(a),y,x*Math.sin(a)];
  put(23,.09,0,0);put(24,-.09,0,0);
  const [lx,ly,lz]=place(wide,-TORSO),[rx,ry,rz]=place(-wide,-TORSO);
  put(11,lx,ly,lz);put(12,rx,ry,rz);put(14,rx,ry+ARM/2,rz);put(16,rx,ry+ARM,rz);
  put(0,rx+wide,-TORSO-.13,.06);put(7,rx+wide-.02,-TORSO-.09,.02);put(8,rx+wide+.02,-TORSO-.09,.02);
  return w;
}
const ease=t=>t*t*(3-2*t);

// Repetitions at a frame rate: rest, swing back, hold, lower; then a pause so that the return is
// confirmed. `swing` adds a swing forwards of so many degrees after every repetition, `hide`
// keeps the working wrist out of sight for the first milliseconds of the hold, `dip` hangs it
// lower than usual for two frames before every repetition but the first, `others` raises the
// other arm that many times after the repetitions, `turns` makes the repetitions from that one
// on go the other way across the picture. `world` gives every frame world landmarks, in which the
// shoulders are turned `worldTurn` degrees against the hips once the arm is more than 20 degrees up.
function script(reps,{back=70,front=0,side=1,sign=-1,fps=15,rest=700,up=800,hold=200,down=800,seen=.98,hide=0,swing=0,tilt=0,dip=0,others=0,other=60,turns=null,bend=0,shrug=0,turn=0,wide=.09,narrow=.03,world=false,worldTurn=0,edit}={}){
  const frames=[],period=1000/fps;
  let at=0;
  const add=(ms,options)=>{for(let m=0;m<ms;m+=period){
    const f={at,aspect:1,points:pose({side,sign,tilt,bend,shrug,turn,wide,narrow,...options})};
    if(world)f.world=worldPose({wide,turn:(options.back??0)>20?worldTurn:0});
    edit?.(f,options);
    frames.push(f);at+=period;
  }};
  const ramp=(ms,key,from,to,base={})=>{for(let m=0;m<ms;m+=period)add(period,{...base,[key]:from+(to-from)*ease((m+period)/ms)})};
  const lastSign=turns!==null&&reps>turns?1:sign;
  for(let n=0;n<reps;n++){
    const way=turns!==null&&n>=turns?1:sign;
    add(rest/2,{sign:way});
    if(n&&dip)add(2*period,{low:dip,sign:way});
    add(rest/2,{sign:way});
    ramp(up,'back',0,back,{sign:way});
    for(let m=0;m<hold;m+=period)add(period,{back,sign:way,seen:m<hide?.1:seen});
    ramp(down,'back',back,0,{sign:way});
    if(swing){ramp(400,'front',0,swing,{sign:way});add(200,{front:swing,sign:way});ramp(400,'front',swing,0,{sign:way});}
  }
  for(let k=0;k<others;k++){add(300,{});ramp(500,'other',0,other,{});add(200,{other});ramp(500,'other',other,0,{});}
  add(rest+400,{sign:lastSign});
  return frames;
}
function run(frames,options=releaseOptions){
  const coach=new PoseCoach(ID,'side','mediapipe',10,{...coachDefaults,...options}),records=[],states=[];
  for(const f of frames){
    const r=coach.update(f);
    states.push({at:f.at,phase:r.phase,cue:r.cue,discarded:r.discarded||null});
    if(r.rep)records.push(r.rep);
  }
  return {records,states,coach};
}
const back=r=>r.evidence.wristBack;

// The catalogue, the rules and the evidence of the exercise.
check('the exercise is in the catalogue, counted by the coach, with the side of the arm as its camera',
  EX[ID]?.name==='哑铃肩后伸'&&EX[ID].camera==='side'&&supportedExercises.has(ID));
const rules=Object.fromEntries(['squat','pushup','goblet','barbellSquat'].map(k=>[k,[]]));expandRules(rules);
check('its rules are a depth rule, a control rule and the return reminder',
  ['shoulderExtension_depth','shoulderExtension_control','shoulderExtension_return'].every(id=>rules[ID].some(r=>r.id===id)),rules[ID].map(r=>r.id).join(','));
check('the control rule has a tip for when it keeps coming back',repeatTips[ID+'_control']?.includes('向后伸展'));
const reading=measure({points:pose({back:60}),aspect:1},ID,1,.55,'side',true,.35);
check('measure reads how high and how far sideways the wrist sits against its shoulder, and needs no elbow',
  !!reading&&Math.abs(reading.rise+.5)<.01&&Math.abs(reading.side+.866)<.01,JSON.stringify({rise:reading?.rise,side:reading?.side}));
check('the rule is in thousandths of a torso length, counted from .12',RULE[ID].join()==='40,60,120,120,30,800'&&EXTENSION_SCALE===1000);
const text=evidenceText({metric:'wrist_back',peak:658,target:120,wristBack:.658,backGoal:.12,validFrames:30});
check('the report says the rise in torso lengths',text.includes('腕部抬升约 0.66 躯干长'));
const read=evidenceText({metric:'wrist_back',peak:658,target:120,wristBack:.658,backGoal:.12,validFrames:30,extension:{straight:.95,lean:null,width:0,near:.1,travel:-.6}});
check('the report says what the deviation rules read, and leaves out what could not be read',read.includes('手臂伸直度 0.95')&&read.includes('腕部侧移 0.60')&&!read.includes('肩前移'),read.slice(read.indexOf('手臂伸直度'),read.indexOf('手臂伸直度')+90));
const shipped=exportMetrics({id:1,reps:[{exercise:ID,set_id:'set-0-1',start_ms:0,end_ms:1000,quality:'pass',evidence:{metric:'wrist_back',peak:658,wristBack:.658,backGoal:.12,reach:-.94,extension:{straight:.95}}}]});
check('an exported record keeps the rise, the sideways reach and the readings',shipped.events[0].wrist_back===.658&&shipped.events[0].reach===-.94&&shipped.events[0].ext?.straight===.95);

// Counting.
const side=run(script(3));
check('three extensions seen from the side of the arm count three times, all clean',side.records.length===3&&side.records.every(r=>r.quality==='pass'),side.records.map(back).join(','));
check('the rise is read against the hanging level in torso lengths',side.records.every(r=>Math.abs(back(r)-.66)<.08)&&side.records[0].evidence.metric==='wrist_back',side.records.map(back).join(','));
check('the top is as far sideways as the arm is long',side.records.every(r=>Math.abs(r.evidence.reach+.94)<.1),side.records.map(r=>r.evidence.reach).join(','));
const front=run(script(3,{side:0,back:50}));
check('from straight ahead the same extensions count by the rise alone',front.records.length===3&&front.records.every(r=>Math.abs(back(r)-.36)<.08),front.records.map(back).join(','));
check('a swing that lifts the wrist by less than .12 of the torso is not a repetition',run(script(3,{side:0,back:20})).records.length===0&&run(script(3,{side:0,back:30})).records.length===3);
check('the first repetition counts at once',run(script(1)).records.length===1);
const leaning=run(script(1,{up:800,edit:(f,o)=>{if(o.back>20)f.points=pose({back:o.back,tilt:26})}}));
check('a trunk that leans during the repetition is a control problem',leaning.records[0]?.error===ID+'_control',leaning.records.map(r=>r.error||r.quality).join(','));
// The deviations of the recordings, read against the hanging posture once the way backwards is
// known (the first repetition cannot say which side of the picture is the front).
const named=records=>records.map(r=>r.error||r.quality).join(',');
const leaningLater=run(script(3,{edit:(f,o)=>{if(o.back>20)f.points=pose({back:o.back,tilt:18})}}));
check('a trunk carried forwards during a repetition is named a lean',leaningLater.records.length===3&&leaningLater.records.slice(1).every(r=>r.error===ID+'_torso'),named(leaningLater.records));
const fold=run(script(2,{bend:40}));
check('an arm folded at the elbow is named',fold.records.length===2&&fold.records.every(r=>r.error===ID+'_bent'),named(fold.records));
const twisted=run(script(2,{edit:(f,o)=>{if(o.back>20)f.points=pose({back:o.back,turn:.07})}}));
check('shoulders carried round during the repetition are named a turn',twisted.records.every(r=>r.error===ID+'_turn'),named(twisted.records));
// The same turn from straight ahead, where the shoulders keep their width in the picture: read in
// the world landmarks as the turn of the shoulders' axis against the hips', only where the
// shoulders show wide enough when hanging for the hips' axis to lie in the picture.
const swivelled=(degrees,width=.1)=>run(script(2,{side:0,back:50,world:true,worldTurn:degrees,wide:width,narrow:width}));
const square=run(script(2,{side:0,back:50}));
check('from straight ahead a square trunk is not named',square.records.length===2&&square.records.every(r=>!r.error),named(square.records));
check('shoulders turned 20 degrees against the hips in the world landmarks are named a turn',swivelled(20).records.length===2&&swivelled(20).records.every(r=>r.error===ID+'_turn'),named(swivelled(20).records));
check('a turn of 5 degrees is not named',swivelled(5).records.every(r=>!r.error),named(swivelled(5).records));
check('where the shoulders show narrow when hanging the world landmarks are not read',swivelled(20,.09).records.every(r=>!r.error),named(swivelled(20,.09).records));
check('the turn read travels with the repetition and is named in the report',Math.abs(swivelled(20).records[0]?.evidence.extension?.turn)>=15&&evidenceText({metric:'wrist_back',peak:500,target:120,wristBack:.5,backGoal:.12,validFrames:30,extension:{straight:1,turn:-17.2}}).includes('肩线相对髋线转动 17.20 度'),JSON.stringify(swivelled(20).records[0]?.evidence.extension));
const shrugged=run(script(2,{edit:(f,o)=>{if(o.back>20)f.points=pose({back:o.back,shrug:.04})}}));
check('a shoulder lifted towards the head is named a shrug',shrugged.records.every(r=>r.error===ID+'_shoulder'),named(shrugged.records));
const carried=run(script(2,{wide:.14,narrow:.14}));
check('a wrist carried sideways, seen with the shoulders wide, is named out to the side',carried.records.every(r=>r.error===ID+'_side'),named(carried.records));
check('the readings behind the verdicts travel with the repetition',Number.isFinite(fold.records[0]?.evidence.extension?.straight)&&fold.records[0].evidence.extension.straight<.96,JSON.stringify(fold.records[0]?.evidence.extension));
check('every deviation has its rule and its tip for when it keeps coming back',
  ['bent','torso','turn','shoulder','side'].every(k=>rules[ID].some(r=>r.id===ID+'_'+k)&&rules[ID].some(r=>r.id===ID+'_'+k+'_repeat')&&repeatTips[ID+'_'+k]));
for(const fps of [10,30])check(fps+' frames a second: the same three repetitions',run(script(3,{fps})).records.length===3);
check('with the plain defaults, without the released techniques, three as well',run(script(3),{}).records.length===3);

// The swing forwards after a repetition.
const swung=run(script(3,{swing:45}));
check('the swing forwards after each repetition is not counted',swung.records.length===3&&swung.states.filter(s=>s.discarded?.why==='forward').length===3,swung.records.length+' counted, '+swung.states.filter(s=>s.discarded?.why==='forward').length+' swings let go');
const flung=run(script(3,{swing:75}));
const letGo=states=>states.filter(s=>['held','forward','short'].includes(s.discarded?.why)).length;
check('a single swing forwards as large as a repetition is not taken for a change of side either',
  flung.records.length===3&&letGo(flung.states)>=3&&flung.states.some(s=>s.discarded?.why==='held'),flung.records.length+' counted, '+letGo(flung.states)+' swings let go');
const turned=run(script(4,{turns:2}));
check('when the person turns round, the repetitions going the other way count from the first one',turned.records.length===4&&turned.states.filter(s=>s.discarded?.why==='held').length===1,turned.records.map(r=>r.evidence.reach).join(','));

// The face says which way is backwards (extensionFace, off in the release). Two tall repetitions
// one way, then three about half as tall the other way across the picture: seen from the side
// these carry the wrist away from where the nose points, so with the option on they are
// repetitions made after the person turned and not the swing forward, and like a turn they are
// held for the next like it. As released they are the swing forward; from in front, the nose
// over the middle of the shoulders, the option reads nothing.
const shifted=(frames,by)=>frames.map(f=>({...f,at:f.at+by}));
const large=script(2,{sign:1,back:100}),turnedWay=script(3,{sign:-1,back:60});
const followed=[...large,...shifted(turnedWay,large.at(-1).at+1000/15)];
const fromInFront=followed.map(f=>({...f,points:f.points.map((p,i)=>i===0?{...p,x:(f.points[11].x+f.points[12].x)/2}:p)}));
const tally=states=>({counted:states.records.length,held:states.states.filter(s=>s.discarded?.why==='held').length,forward:states.states.filter(s=>s.discarded?.why==='forward').length});
const withFace=run(followed,{extensionFace:true}),asReleased=run(followed),noseMiddle=run(fromInFront,{extensionFace:true});
check('with extensionFace a smaller repetition the other way across the picture, away from where the face points, counts from the second one',withFace.records.length===5&&tally(withFace).held===1&&tally(withFace).forward===0,JSON.stringify(tally(withFace)));
check('as released, without reading the face, it is the swing forward',asReleased.records.length===2&&tally(asReleased).forward===3,JSON.stringify(tally(asReleased)));
check('from in front, the nose over the middle of the shoulders, nothing is read from the face',noseMiddle.records.length===2&&tally(noseMiddle).forward===3,JSON.stringify(tally(noseMiddle)));

// The wrist out of sight at the top.
const brief=run(script(2,{side:0,hold:1100,hide:800}));
check('a wrist behind the trunk at the top for .8 s is waited for and the repetition counts',brief.records.length===2&&brief.states.some(s=>s.phase==='手腕暂被遮挡 · 继续完成动作'),brief.records.length+' counted');
const lost=run(script(2,{side:0,hold:3200,hide:3200}));
check('a wrist out of sight for longer than 2 s lets the repetition go and says why',lost.records.length===0&&lost.states.some(s=>s.phase===BEHIND&&s.cue==='framing'),lost.records.length+' counted');

// The other arm.
const gesture=run(script(2,{others:1}));
check('the other arm raised once is a gesture, not a repetition',gesture.records.length===2&&gesture.states.some(s=>s.discarded?.why==='held'),gesture.records.length+' counted');
const switched=run(script(2,{others:2}));
check('the other arm raised twice in a row is a change of arms: both count, the held one after the second',switched.records.length===4&&switched.records[3].start<switched.records[2].start,switched.records.map(r=>r.evidence.side).join(','));

// The hanging level.
const dipped=run(script(3,{dip:.15}));
check('a wrist that hangs lower for a couple of frames does not move the hanging level',dipped.records.length===3&&dipped.records.every(r=>Math.abs(back(r)-.66)<.08),dipped.records.map(back).join(','));
console.log('PASS',passed,'shoulder extension checks');
