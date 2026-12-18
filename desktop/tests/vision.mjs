import assert from 'node:assert/strict';
import {PoseCoach,measure,supportedExercises} from '../web/js/pose-coach.mjs';
import {EX} from '../web/js/library.mjs';
import {compare,ncc} from '../web/js/trend.mjs';
import {track} from '../web/js/flow.mjs';
import {weekly} from '../web/js/report.mjs';
import {evaluate} from '../web/js/evaluate.mjs';
import {readFileSync} from 'node:fs';
const seed=readFileSync(new URL('pose-cycle-regression.mjs',import.meta.url),'utf8');
const {cases,frame,standing,curlHigh,pressLow,pressHigh,pushLow,pushTop,calfHigh}=Function(seed.slice(seed.indexOf('const mix='),seed.indexOf('function simulate'))+';return {cases,frame,standing,curlHigh,pressLow,pressHigh,pushLow,pushTop,calfHigh}')();
assert.deepEqual(new Set(Object.keys(EX)),supportedExercises);
const u=(v={})=>({...standing,...v}),A=standing,C=curlHigh;
const sit=u({k:[.65,.46],a:[.65,.68]}),extended={...sit,a:[.86,.46]};
const sup=u({s:[.22,.63],h:[.47,.63],k:[.62,.48],a:[.75,.66]});
const hand=u({e:[.48,.39],w:[.66,.39],i:[.72,.39]});
const wlow={...hand,i:[.698,.44]};
const high=u({e:[.48,.11],w:[.6,.18]}), overhead=u({e:[.48,.11],w:[.48,.015]});
const seatedLow=u({e:[.4,.28],w:[.51,.29]}),seatedHigh=u({e:[.63,.22],w:[.77,.22]});
const mid=u({s:[.28,.48],h:[.5,.55],k:[.65,.60],a:[.8,.65],e:[.28,.66],w:[.28,.83]});
const side=(x,y)=>u({s:[x,.22],h:[x,.46],k:[y,.56],a:[y,.79]});
const open=[side(.46,.32),side(.54,.68)],close=[side(.46,.45),side(.54,.55)];
const fly=(x,l)=>u({e:[.5+l*.13,.23],w:[x,.22]});
const jack=(x,t)=>u({s:[.5+x*.06,.24],h:[.5+x*.05,.48],a:[.5+x*(.07+t*.16),.87],w:[.5+x*(.08+.05*t),.55-.52*t]});
const plank={...mid,e:[.28,.67],w:[.15,.67]};
const calfSit={...sit,heel:[.64,.68],toe:[.74,.68]};
const pull=u({e:[.6,.22],w:[.56,.12]});
// The straight arm swung 60 degrees back and up behind the standing figure.
const extensionHigh=u({e:[.341,.30],w:[.211,.375]});
Object.assign(cases,{
 lateralRaise:[A,seatedHigh],shoulderExtension:[A,extensionHigh],hammerCurl:[A,C],wristCurl:[hand,wlow],wristExtension:[hand,wlow],
 overheadTricepsExtension:[high,overhead],machineShoulderPress:[pressLow,pressHigh],cableTricepsPushdown:[C,A],lowCableCurl:[A,C],
 romanian:cases.deadlift,legCurl:[extended,sit],singleCalf:[A,calfHigh],seatedCalf:[calfSit,{...calfSit,heel:[.64,.63]}],
 legPress:[sit,extended],legExtend:[sit,extended],hipOut:[close[0],open[0],close[1],open[1]],hipIn:[open[0],close[0],open[1],close[1]],
 bench:[seatedLow,seatedHigh],inclinePushUp:[pushTop,pushLow],machineChestPress:[seatedLow,seatedHigh],
 machineChestFly:[fly(.19,-1),fly(.47,-1),fly(.81,1),fly(.53,1)],supineCrunch:[sup,{...sup,s:[.29,.47]}],
 reverseCrunch:[{...sup,k:[.47,.43]},{...sup,h:[.43,.58],k:[.28,.52]}],forearmPlank:[plank,plank],
 machineCrunch:[sit,{...sit,s:[.64,.32]}],seatedCableRow:[seatedHigh,seatedLow],
 latPulldown:[pressHigh,pull],assistedPullUp:[pressHigh,pull],cableFacePull:[seatedHigh,pull],
 jumpingJack:[jack(-1,0),jack(-1,1),jack(1,0),jack(1,1)],mountainClimber:[mid,{...mid,k:[.34,.67],a:[.5,.75]}]
});
function seq(id,cycle,mode='normal'){
 const pc=new PoseCoach(id,EX[id].camera,'mediapipe',2), records=[];
 let start,peak;
 for(let i=0;i<=42;i++){
   const t=mode==='still'?0:Math.max(0,Math.min((i-6)/12,1,(35-i)/12));
   const f=frame(cycle,t,i*100);
   if(cycle[0].i)for(const k of [19,20])f.points[k]={x:.72-.022*t,y:.39+.05*t,visibility:.98};
   if(i===0||i===20){let v=measure(f,id,0)?.value;if(i===0)start=v;else peak=v}
   if(mode==='drop'&&i>=16&&i<26)f.points=[];
   const r=pc.update(f);if(r.rep)records.push(r.rep);
 }
 return {records,start,peak};
}
let passed=0;
for(const id of Object.keys(EX)){
 const c=cases[id],{records,start,peak}=seq(id,c);
 const still=seq(id,c,'still').records,drop=seq(id,c,'drop').records;
 if(records.length!==1||records[0].quality!=='pass'||(id!=='forearmPlank'&&(still.length||drop.length))){
  console.log('BAD',id,start,peak,records.map(x=>x.error||x.quality),still.length,drop.length);continue;
 }
 passed++;
}
console.log('Exercise cycles',passed,'/43');
const sag=seq('pushup',[pushTop,{...pushLow,h:[.51,.86]}]).records;
console.log('alignment test',sag.map(r=>r.error));
assert.equal(sag[0]?.error,'pushup_alignment');
assert.equal(ncc([1,2,3],[3,2,1]),-1);
assert.equal(ncc([2,2],[1,2]),null);
const curve=Array.from({length:51},(_,i)=>[Math.sin(Math.PI*i/50),0,0]);
assert(compare(curve,'lateralRaise').ncc>.98);
const prev=new Uint8Array(160*120),next=new Uint8Array(160*120);
for(let i=0;i<prev.length;i++)prev[i]=115+50*Math.sin(i%160/3)+46*Math.cos((i/160|0)/3);
for(let i=160;i<next.length;i++)next[i]=prev[i-160];
const delta=track(prev,next,51,39);
assert(delta&&Math.abs(delta[1]-1)<.12);
assert(!track(new Uint8Array(160*120),next,51,39));
const record={id:'test',date:'2026/12/15',plan:[{exercise:'squat'}],groupOutcomes:{'set-0-1':'completed','set-0-2':'partial'},source:'browser'};
const week=weekly([record,record,{...record,id:2,source:'demo'},{...record,id:3,date:'2026/12/13'}],record.date);
assert.equal(week['股四头肌'].primary,1);assert.equal(week['臀大肌'].secondary,1);
const ev=(t,q)=>({exercise:'squat',set_id:'set-0-1',quality:q,end_ms:t,issues:q==='fail'?['squat_depth']:[]});
const test={id:1,participant:'A',split:'test',labelsComplete:true,truth:[ev(1000,'fail'),ev(3000,'pass')],events:[{...ev(1040,'fail'),prompt:{cue:'squat_depth',start_ms:80}},ev(3000,'pass'),ev(3100,'pass')],lowConfidence:[{on:'回程',off:'丢点',truth:'回程'}]};
const m=evaluate([test]);
assert.equal(m.f1,2/3);assert.equal(m.balancedError,0);assert.equal(m.correctionRate,1);assert.equal(m.flowGainPP,100);
assert.throws(()=>evaluate([test,{...test,id:2,split:'calibration'}]));
assert.equal(evaluate([]).f1,null);
assert.equal(passed,43);
console.log('PASS catalog, FSM, form, DTW/NCC, LK, weekly goals, evaluation');


import {fit} from './calibrate.mjs';
import {fuseRegions,estimateParticipation} from '../web/js/muscle.mjs';
import {REGIONS} from '../web/js/library.mjs';
const branch=x=>Object.fromEntries(REGIONS.map(k=>[k,x]));
const data={video:{...branch(0),'胸部':.9},skeleton:branch(.3),cutoffs:branch(.5)};
assert.deepEqual(fuseRegions(data).map(r=>r.region),['胸部']);
assert.throws(()=>fuseRegions({...data,cutoffs:{}}));
assert.equal(await estimateParticipation(null,{},null,null),null);
let calibration=['A','B'].map(participant=>({participant,split:'calibration',labelsComplete:true,
 events:Array.from({length:10},(_,i)=>({...ev(1000*i,'pass'),view:'side',peak:i*10,metric:'world_flexion'})),
 truth:Array.from({length:10},(_,i)=>({...ev(1000*i,'pass'),range:i<5?'fail':'pass'}))}));
assert.equal(fit(calibration).suggestions['squat/world_flexion/side'],45);
assert.throws(()=>fit([test]));
console.log('PASS calibration split, region labels and dual-score fusion (fixtures only)');
