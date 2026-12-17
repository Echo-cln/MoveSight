// Writes calibration files in the format tests/calibrate.mjs accepts, from replayed
// recordings: the fixed depth threshold of an exercise is then chosen on labelled people
// and checked on others, as the deck describes (one group to calibrate, another to review).
//
// node training/calibration_export.mjs <replay dir> --calibrate Honza,Mima,Vasil --review Petra,Terka
//                                      [--out training/calibration] [--set cut=84] [--filter squat]
//
// A repetition's range is "fail" when its annotation says ERR_SHALLOW_SQUAT, else "pass". Its
// end is the return to standing that the export located from the hip height, because the
// application confirms within a few frames of that moment.
import {readdirSync,writeFileSync,mkdirSync} from 'node:fs';
import {join,resolve} from 'node:path';
import {framesOf,replay,match} from '../tests/replay.mjs';
import {coachDefaults,releaseOptions} from '../web/js/pose-coach.mjs';

const args=process.argv.slice(2),flags={};
const paths=[];
for(let i=0;i<args.length;i++)if(args[i].startsWith('--'))flags[args[i].slice(2)]=args[++i];else paths.push(args[i]);
if(!paths.length||!flags.calibrate)throw Error('用法：node training/calibration_export.mjs <replay dir> --calibrate 名1,名2 --review 名3,名4 [--set cut=84]');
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
  const {found}=replay(frames,{...releaseOptions,formReview:false},{exercise:'squat',view:'side'});
  const {pairs}=match(header.truth,found);
  const key=group+'-'+header.person;
  const file0=filesOfGroup[key]??={group,split:group==='calibrate'?'calibration':'test',labelsComplete:true,participant:header.person,truth:[],events:[]};
  for(const {truth,rep} of pairs){
    const set_id='rehab26-'+header.person+'-cam'+header.camera;
    file0.truth.push({exercise:'squat',set_id,end_ms:truth.return_ms??truth.last_ms,range:truth.errors.includes('ERR_SHALLOW_SQUAT')?'fail':'pass'});
    file0.events.push({exercise:'squat',set_id,end_ms:rep.end,peak:rep.evidence.peak,metric:rep.evidence.metric,view:'side',person:header.person});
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
  const values=data.events.filter(e=>e.metric==='hip_drop').map(e=>e.peak);
  console.log(data.group.padEnd(10),String(data.participant).padEnd(14),'repetitions',String(data.truth.length).padEnd(5),values.length?'hip drop peak '+Math.min(...values).toFixed(0)+'–'+Math.max(...values).toFixed(0):'','->',resolve(target));
  if(cut!==null&&values.length){
    let pass=0,passTotal=0,fail=0,failTotal=0;
    for(const event of data.events.filter(e=>e.metric==='hip_drop')){
      const truth=data.truth.find(t=>t.set_id===event.set_id&&Math.abs(t.end_ms-event.end_ms)<=700);
      if(!truth)continue;
      const flagged=event.peak<cut;
      if(truth.range==='fail'){failTotal++;fail+=flagged}else{passTotal++;pass+=flagged}
    }
    console.log('           at cut '+cut+': too shallow caught '+fail+'/'+failTotal+', correct squats called too shallow '+pass+'/'+passTotal
      +' ('+(100*pass/Math.max(1,passTotal)).toFixed(1)+'%)');
  }
}
