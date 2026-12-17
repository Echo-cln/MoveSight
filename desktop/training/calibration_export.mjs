// Writes calibration files in the format tests/calibrate.mjs accepts, from replayed
// recordings: the fixed depth threshold of an exercise is then chosen on labelled people
// and checked on others, as the deck describes (one group to calibrate, another to review).
//
// node training/calibration_export.mjs <replay dir> --calibrate Honza,Mima,Vasil --review Petra,Terka
//                                      [--exercise squat|lateralRaise] [--out training/calibration] [--set cut=84]
//
// A repetition's range is "fail" when its annotation names the exercise's depth error (the
// squat's ERR_SHALLOW_SQUAT, the raise's ERR_LOW_ABDUCTION), else "pass". Its end is the return
// to standing that the export located from the hip height, because the application confirms
// within a few frames of that moment.
import {readdirSync,writeFileSync,mkdirSync} from 'node:fs';
import {join,resolve} from 'node:path';
import {framesOf,replay,match} from '../tests/replay.mjs';
import {coachDefaults,releaseOptions} from '../web/js/pose-coach.mjs';

const args=process.argv.slice(2),flags={};
const paths=[];
for(let i=0;i<args.length;i++)if(args[i].startsWith('--'))flags[args[i].slice(2)]=args[++i];else paths.push(args[i]);
if(!paths.length||!flags.calibrate)throw Error('用法：node training/calibration_export.mjs <replay dir> --calibrate 名1,名2 --review 名3,名4 [--exercise squat|lateralRaise] [--set cut=84]');
// The depth of the squat is the hip's fall seen from the side; of the lateral raise, the wrist's
// rise, which needs no particular camera position (the frontal one is given to the counter).
const EXERCISE={
  squat:{view:'side',metric:'hip_drop',error:'ERR_SHALLOW_SQUAT',peak:'hip drop peak',low:'too shallow',accused:'correct squats called too shallow'},
  lateralRaise:{view:'front',metric:'wrist_rise',error:'ERR_LOW_ABDUCTION',peak:'wrist rise peak',low:'too low',accused:'correct raises called too low'}
};
const exercise=flags.exercise||'squat';
if(!EXERCISE[exercise])throw Error('未知的动作：'+exercise);
const spec=EXERCISE[exercise];
const out=flags.out||'training/calibration';
const files=readdirSync(paths[0]).filter(n=>n.endsWith('.ndjson')).map(n=>join(paths[0],n));
const groups={calibrate:new Set(flags.calibrate.split(',')),review:new Set((flags.review||'').split(',').filter(Boolean))};
// --set cut=84: judge the written files at that threshold instead of fitting one.
const cut=flags.set?Number(flags.set.split('=')[1]):null;
// One calibration file per person, as tests/calibrate.mjs counts participants by file; the
// review group is one file.
const filesOfGroup={};
mkdirSync(out,{recursive:true});
for(const file of files){
  const {header,frames}=framesOf(file,'auto');
  const group=[...Object.keys(groups)].find(g=>groups[g].has(header.person));
  if(!group)continue;
  const {found}=replay(frames,{...releaseOptions,formReview:false},{exercise,view:spec.view});
  const {pairs}=match(header.truth,found);
  const key=group+'-'+header.person;
  const file0=filesOfGroup[key]??={group,split:group==='calibrate'?'calibration':'test',labelsComplete:true,participant:header.person,truth:[],events:[]};
  for(const {truth,rep} of pairs){
    const set_id='rehab26-'+header.person+'-cam'+header.camera;
    file0.truth.push({exercise,set_id,end_ms:truth.return_ms??truth.last_ms,range:truth.errors.includes(spec.error)?'fail':'pass'});
    file0.events.push({exercise,set_id,end_ms:rep.end,peak:rep.evidence.peak,metric:rep.evidence.metric,view:spec.view,person:header.person});
  }
}
const review=Object.values(filesOfGroup).filter(f=>f.group==='review');
for(const f of review)f.participant=[...new Set(review.map(r=>r.participant))].join(',');
const targets=[];
for(const data of Object.values(filesOfGroup)){
  if(data.group==='review'&&data!==review[0])continue;
  const target=join(out,data.group==='calibrate'?'calibration-'+data.participant+'.json':'review.json');
  writeFileSync(target,JSON.stringify(data));
  targets.push(target);
  const values=data.events.filter(e=>e.metric===spec.metric).map(e=>e.peak);
  console.log(data.group.padEnd(10),String(data.participant).padEnd(14),'repetitions',String(data.truth.length).padEnd(5),values.length?spec.peak+' '+Math.min(...values).toFixed(0)+'–'+Math.max(...values).toFixed(0):'','->',resolve(target));
  if(cut!==null&&values.length){
    let pass=0,passTotal=0,fail=0,failTotal=0;
    for(const event of data.events.filter(e=>e.metric===spec.metric)){
      const truth=data.truth.find(t=>t.set_id===event.set_id&&Math.abs(t.end_ms-event.end_ms)<=700);
      if(!truth)continue;
      const flagged=event.peak<cut;
      if(truth.range==='fail'){failTotal++;fail+=flagged}else{passTotal++;pass+=flagged}
    }
    console.log('           at cut '+cut+': '+spec.low+' caught '+fail+'/'+failTotal+', '+spec.accused+' '+pass+'/'+passTotal
      +' ('+(100*pass/Math.max(1,passTotal)).toFixed(1)+'%)');
  }
}
