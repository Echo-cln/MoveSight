// One row per annotated repetition, with the deviation geometry the application itself measures
// for that repetition. The training script (form_train.py) fits its models on these rows, so the
// numbers trained on and the numbers judged at runtime come from the same code.
//
// node training/form_features.mjs <replay dir> [--exercise squat|lateralRaise] [--out features.json]
// The replay dir holds what training/rehab_export.py wrote.
import {readdirSync,writeFileSync} from 'node:fs';
import {join,resolve} from 'node:path';
import {framesOf,replay,match} from '../tests/replay.mjs';
import {releaseOptions} from '../web/js/pose-coach.mjs';

const args=process.argv.slice(2),flags={};
const paths=[];
for(let i=0;i<args.length;i++)if(args[i].startsWith('--'))flags[args[i].slice(2)]=args[++i];else paths.push(args[i]);
const exercise=flags.exercise||'squat';
if(!paths.length)throw Error('用法：node training/form_features.mjs <replay dir> [--exercise squat|lateralRaise] [--out features.json]');
// The features of each exercise's summary, and the camera position its counter is given.
const FEATURES={squat:['valgus','kneeMedial','kneeSpan','sideLean','shoulderTilt','hipTilt','lateralShift','heelRaise','kneeAhead'],lateralRaise:['straight','elbowOut','shoulderUp','earNear','lineUp','armForward','earTilt','noseShift','headSide']};
const VIEW={squat:'side',lateralRaise:'front'};
// The depth reading of the counter: the squat's hip drop, the raise's swing of the arm.
const DEPTH={squat:e=>e.hipDrop??null,lateralRaise:e=>e.form?.swing??null};
if(!FEATURES[exercise])throw Error('未知的动作：'+exercise);
const files=readdirSync(paths[0]).filter(n=>n.endsWith('.ndjson')).map(n=>join(paths[0],n));
const rows=[];
let annotated=0;
for(const file of files){
  const {header,frames}=framesOf(file,'auto');
  const {found}=replay(frames,releaseOptions,{exercise,view:VIEW[exercise]});
  const {pairs}=match(header.truth,found);
  annotated+=header.truth.length;
  for(const {truth,rep:detected} of pairs){
    const rep=truth,evidence=detected.evidence,form=evidence.form||{};
    rows.push({
      person:header.person,camera:header.camera,rep:header.truth.indexOf(truth),side:evidence.side,
      // The annotated viewing angle is only for choosing and judging the training sets. At
      // runtime the view is estimated; that estimate is kept apart in viewEstimate.
      viewAngle:rep.view_angle,correct:rep.correct,errors:rep.errors,
      [exercise==='squat'?'drop':'swing']:DEPTH[exercise](evidence),viewEstimate:form.viewAngle??null,world:header.world,
      ...Object.fromEntries(FEATURES[exercise].map(k=>[k,Number.isFinite(form[k])?form[k]:null]))
    });
  }
}
const out=flags.out||'training/features-'+exercise+'.json';
writeFileSync(out,JSON.stringify(rows));
console.log('exercise',exercise,'recordings',files.length,'annotated',annotated,'matched',rows.length,'people',new Set(rows.map(r=>r.person)).size,'->',resolve(out));
