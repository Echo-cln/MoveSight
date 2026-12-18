import assert from 'node:assert/strict';
import {OneEuroVector,JointTrack,LandmarkSmoother,LandmarkTracks} from '../web/js/smoothing.mjs';
// Synthetic signals only: these check filter behaviour, not human-video accuracy.
const lcg=(seed=>()=>(seed=(seed*1664525+1013904223)>>>0)/4294967296)(7);
const noise=sigma=>sigma*2*((lcg()+lcg()+lcg())-1.5);
const mean=a=>a.reduce((s,v)=>s+v,0)/a.length;
const std=a=>Math.sqrt(mean(a.map(v=>(v-mean(a))**2)));
let passed=0;
const check=(name,ok,detail='')=>{assert(ok,name+' '+detail);passed++;console.log('PASS',name,detail)};

// 1. Still signal: One Euro removes more than half of the jitter.
const still=new OneEuroVector(1,{minCutoff:1.1,beta:.02});
const raw=[],out=[];
for(let i=0;i<240;i++){const x=12+noise(1),y=still.filter([x],i*66.667)[0];if(i>60){raw.push(x);out.push(y)}}
check('One Euro still jitter',std(out)<.5*std(raw),'raw '+std(raw).toFixed(2)+' filtered '+std(out).toFixed(2));

// 2. Ramp: lag stays a small fraction of a second at 60 degrees per second.
const ramp=new OneEuroVector(1,{minCutoff:1.1,beta:.02});
let lag=0;
for(let i=0;i<200;i++){const t=i/60,x=10+60*t,y=ramp.filter([x],t*1000)[0];if(i>90)lag=Math.max(lag,(x-y)/60)}
check('One Euro ramp lag',lag<.12,'max lag '+Math.round(lag*1000)+' ms');

// 3. A gap or unusable input restarts from the new sample instead of sliding over.
const gap=new OneEuroVector(1,{minCutoff:1.1,beta:.02});
gap.filter([10],0);gap.filter([10],100);
check('One Euro restarts after a gap',gap.filter([50],600)[0]===50);
assert.equal(gap.filter([NaN],700),null);
check('One Euro rejects unusable input',gap.p===null);

// 4. Constant-velocity track predicts through a 200 ms hide better than holding the last position.
const track=new JointTrack(2,{accel:6,noise:.004,maxGap:280});
let t=0;
for(let i=0;i<30;i++){t=i*66.667;track.update([.3+.6*t/1000+noise(.003),.5+noise(.003)],t)}
const hiddenAt=t+200,predicted=track.predict(hiddenAt).p,truth=[.3+.6*hiddenAt/1000,.5];
const error=Math.hypot(predicted[0]-truth[0],predicted[1]-truth[1]);
check('Kalman prediction error',error<.02,'error '+error.toFixed(4)+' hold-last error '+Math.abs(truth[0]-(.3+.6*t/1000)).toFixed(3));
assert.ok(track.predict(t+200));
assert.equal(track.predict(t+281),null);
check('Kalman prediction stops at maxGap',true);
assert.equal(new JointTrack(2).predict(0),null);
check('Kalman needs one observation',true);
track.update([.31,.5],hiddenAt+50);
const hold=track.predict(hiddenAt+100).p;
check('Kalman teleport resets velocity',Math.abs(hold[0]-.31)<.002&&Math.abs(hold[1]-.5)<.002);

// 5. Tracks fill only hidden joints and refuse when any hidden joint is unknown for too long.
const tracks=new LandmarkTracks({maxGap:280});
const frame=(at,hidden=[])=>({at,points:Array.from({length:33},(_,i)=>hidden.includes(i)?null:{x:.4+i*.001,y:.5,visibility:.9})});
for(let i=0;i<12;i++)tracks.update(frame(i*66.667));
const partial=frame(900,[25,26]);
tracks.update(partial);
const filled=tracks.fill({...partial,aspect:1.5},.55);
check('fill predicts hidden joints',!!filled&&filled.points[25].predicted===true&&filled.points[26].predicted===true&&filled.points[24]===partial.points[24]&&Math.abs(filled.gap-166.663)<1e-6&&filled.aspect===1.5&&filled.count===2);
assert.equal(tracks.fill(frame(1500,[25]),.55),null);
check('fill refuses a joint hidden for too long',true);
assert.equal(tracks.fill(frame(1000),.55),null);
check('fill returns null when nothing is hidden',true);
const sparse=new LandmarkTracks();
for(let i=0;i<5;i++)sparse.update({at:i*66.667,points:Array.from({length:33},(_,j)=>j<20?{x:.4,y:.5,visibility:.9}:null)});
const partly=sparse.fill({at:400,points:Array.from({length:33},(_,j)=>j===5?null:j<20?{x:.4,y:.5,visibility:.9}:null)},.55);
check('fill predicts what it can',!!partly&&partly.points[5].predicted===true&&partly.points[25]===null&&partly.count===1);
assert.equal(sparse.fill({at:400,points:Array.from({length:33},(_,j)=>j<20?{x:.4,y:.5,visibility:.9}:null)},.55),null);
check('fill leaves never-seen joints alone',true);

// 6. Smoothing keeps hidden landmarks untouched and restarts them where they reappear.
const smoother=new LandmarkSmoother({world:false});
let input=[],smoothedX=[];
for(let i=0;i<120;i++){
  const points=Array.from({length:33},(_,j)=>j===27?(i<60?{x:.5+noise(.01),y:.6,visibility:.9}:null):{x:.4+noise(.008),y:.5,visibility:.9});
  const smoothed=smoother.smooth({at:i*66.667,points});
  if(i>90){input.push(points[0].x);smoothedX.push(smoothed.points[0].x)}
  if(i===119)check('hidden landmark stays hidden',smoothed.points[27]===null);
}
check('landmark smoothing reduces jitter',std(smoothedX)<.6*std(input),'input '+std(input).toFixed(4)+' smoothed '+std(smoothedX).toFixed(4));
const back=smoother.smooth({at:120*66.667,aspect:1.5,points:Array.from({length:33},(_,j)=>({x:j===27?.9:.4,y:.5,visibility:.9}))});
check('landmark restarts where it reappears',back.points[27].x===.9);
check('smoothed frame keeps the other frame fields',back.aspect===1.5&&back.at===120*66.667);
console.log('PASS',passed,'smoothing checks');
