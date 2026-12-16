import assert from 'node:assert/strict';
import {PoseCoach,measure,supportedExercises} from '../web/js/pose-coach.mjs';
const mix=(a,b,t)=>a.map((x,i)=>x+(b[i]-x)*t);
// Synthetic anatomical landmarks in an aspect-correct Cartesian image plane, not human-video accuracy data.
const P=(x,y)=>[x,y];const F=(s,h,k,a,e,w,heel,toe)=>({s,h,k,a,e,w,heel,toe});
const standing=F(P(.48,.22),P(.48,.46),P(.48,.67),P(.48,.88),P(.48,.38),P(.48,.53),P(.45,.90),P(.56,.90));
const squat=F(P(.59,.40),P(.45,.60),P(.60,.64),P(.48,.88),P(.67,.48),P(.74,.48),P(.45,.90),P(.56,.90));
const pushTop=F(P(.29,.49),P(.51,.55),P(.69,.59),P(.86,.65),P(.29,.66),P(.29,.82));
const pushLow=F(P(.20,.73),P(.51,.73),P(.69,.70),P(.86,.65),P(.38,.76),P(.29,.82));
const bridgeTop=F(P(.23,.72),P(.43,.72),P(.58,.48),P(.71,.76));
const bridgeHigh=F(P(.23,.72),P(.41,.60),P(.58,.48),P(.71,.76));
const curlHigh=F(standing.s,standing.h,standing.k,standing.a,P(.49,.39),P(.60,.24));
const pressLow=F(standing.s,standing.h,standing.k,standing.a,P(.63,.30),P(.65,.15));
const pressHigh=F(standing.s,standing.h,standing.k,standing.a,P(.49,.11),P(.49,.012));
const rowLow=F(P(.30,.33),P(.53,.46),P(.55,.67),P(.53,.88),P(.31,.50),P(.32,.66));
const rowHigh=F(rowLow.s,rowLow.h,rowLow.k,rowLow.a,P(.48,.37),P(.38,.43));
const deadLow=F(P(.29,.46),P(.53,.49),P(.54,.68),P(.48,.88),P(.36,.58),P(.47,.73));
const lungeLow=F(P(.47,.39),P(.47,.63),P(.62,.67),P(.48,.88));
const lungeRear=F(P(.47,.39),P(.47,.63),P(.34,.76),P(.22,.88));
const bugTop=F(P(.24,.66),P(.46,.66),P(.46,.46),P(.63,.46),P(.24,.50),P(.24,.34));
const bugExtArm=F(bugTop.s,bugTop.h,bugTop.k,bugTop.a,P(.12,.62),P(.035,.60));
const bugExtLeg=F(bugTop.s,bugTop.h,P(.65,.64),P(.84,.63),bugTop.e,bugTop.w);
const calfHigh=F(P(.48,.17),P(.48,.41),P(.48,.62),P(.48,.83),standing.e,standing.w,P(.45,.84),standing.toe);
const cases={squat:[standing,squat],goblet:[standing,squat],barbellSquat:[standing,squat],pushup:[pushTop,pushLow],lunge:[standing,lungeLow,standing,lungeRear],bridge:[bridgeTop,bridgeHigh],deadbug:[bugTop,bugExtArm,bugTop,bugExtLeg],calf:[standing,calfHigh],curl:[standing,curlHigh],press:[pressLow,pressHigh],row:[rowLow,rowHigh],deadlift:[standing,deadLow]};
const sides=[[11,23,25,27,13,15,29,31],[12,24,26,28,14,16,30,32]],keys=['s','h','k','a','e','w','heel','toe'];
function frame(c,t,at){const points=Array(33).fill(null);for(let i=0;i<2;i++){const top=i===1&&c[2]?c[2]:c[0],end=i===1&&c[3]?c[3]:c[1];for(let j=0;j<keys.length;j++){const a=top[keys[j]],b=end[keys[j]];if(a&&b){let [x,y]=mix(a,b,t);points[sides[i][j]]={x,y,visibility:i===0?.99:.95};}}}return {points,aspect:1,at};}
function simulate(ex,c,amp=1,drop=false){const pc=new PoseCoach(ex,'side','mediapipe');let result=[],at=0,last;function update(t,missing=false){let f=frame(c,t,at+=100);if(missing)f.points=[];last=pc.update(f);if(last.rep)result.push(last.rep);}
for(let i=0;i<5;i++)update(0);for(let i=1;i<=12;i++)update(amp*i/12);for(let i=0;i<5;i++)update(amp,drop);for(let i=11;i>=0;i--)update(amp*i/12);for(let i=0;i<6;i++)update(0);return {result,last};}
for(const [ex,c] of Object.entries(cases)){const m0=measure(frame(c,0,0),ex,0),m1=measure(frame(c,1,0),ex,0);const {result,last}=simulate(ex,c);console.log(ex,'metric',m0?.value.toFixed(2),m1?.value.toFixed(2),'evidence',m0?.hipY,m1?.hipY,m1?.aux,'outcome',result.map(r=>[r.amplitude,r.error,r.evidence.peak]),last.phase);}
let total=0;
for(const [ex,c] of Object.entries(cases)){
 assert(supportedExercises.has(ex));const normal=simulate(ex,c);assert.equal(normal.result.length,1,ex);assert.equal(normal.result[0].amplitude,'pass',ex);total++;
 assert.equal(simulate(ex,c,0).result.length,0,ex+' static');total++;
 assert.equal(simulate(ex,c,1,true).result.length,0,ex+' lost tracking');total++;
 const shallow=Array.from({length:17},(_,i)=>.15+i*.05).map(x=>[x,simulate(ex,c,x).result[0]]).find(([,r])=>r?.amplitude==='fail');assert(shallow,ex+' no shallow failure');console.log('shallow',ex,shallow[0].toFixed(2),shallow[1].evidence.peak.toFixed(2),shallow[1].error);total++;
 const borderline=Array.from({length:41},(_,i)=>i*.025).map(x=>simulate(ex,c,x).result[0]).find(r=>r?.amplitude==='unknown');assert(borderline,ex+' no unknown boundary');total++;
}
console.log('PASS',total,'synthetic checks');
