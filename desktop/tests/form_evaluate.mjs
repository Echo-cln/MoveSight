// Judges every recorded repetition through the application's own code path with deviation models
// that never saw the person in the recording, and reports what those judgments are worth.
//
// node tests/form_evaluate.mjs <replay dir> <features.json> <work dir> [--exercise squat|lateralRaise]
//                             [--python python] [--ceiling .03] [--warmup 3] [--view truth]
//
// For each person it fits the models on everyone else (training/form_train.py --exclude), then
// replays that person's recordings with releaseOptions and those models. "Called wrong" is a
// finished repetition the application reports as a quality problem; a deviation is "missed" when
// it is not. The two rates and their mean are the form misjudgment of the deck.
import {readFileSync,readdirSync,writeFileSync,mkdirSync} from 'node:fs';
import {join,resolve} from 'node:path';
import {spawnSync} from 'node:child_process';
import {pathToFileURL} from 'node:url';
import {framesOf,replay,match} from './replay.mjs';
import {releaseOptions} from '../web/js/pose-coach.mjs';

const args=process.argv.slice(2),flags={};
const paths=[];
for(let i=0;i<args.length;i++)if(args[i].startsWith('--'))flags[args[i].slice(2)]=args[++i];else paths.push(args[i]);
const exercise=flags.exercise||'squat';
if(paths.length<3)throw Error('用法：node tests/form_evaluate.mjs <replay dir> <features.json> <work dir> [--exercise squat|lateralRaise]');
// The correction each annotated deviation should be named by, and the camera position the
// counter is given. They match FORM_ERRORS in web/js/form-review.mjs.
const CUES={
  squat:{ERR_KNEES_INSIDE:'squat_knee',ERR_TORSO_TO_SIDE:'squat_side',ERR_LIFTED_HEELS:'squat_heel',ERR_KNEES_FORWARD:'squat_knees_forward',ERR_SHALLOW_SQUAT:'squat_depth'},
  lateralRaise:{ERR_BENT_ARM:'lateralRaise_bent',ERR_ELEVATED_SHOULDER:'lateralRaise_shoulder',ERR_HEAD_TO_SIDE:'lateralRaise_head',ERR_ARM_FORWARD:'lateralRaise_forward',ERR_LOW_ABDUCTION:'lateralRaise_depth'}
};
const VIEW={squat:'side',lateralRaise:'front'},PREFIX={squat:'form',lateralRaise:'raise'};
if(!CUES[exercise])throw Error('未知的动作：'+exercise);
const python=flags.python||'python';
const people=[...new Set(JSON.parse(readFileSync(paths[1],'utf8')).map(r=>r.person))].sort();
mkdirSync(paths[2],{recursive:true});
const files=readdirSync(paths[0]).filter(n=>n.endsWith('.ndjson')).map(n=>join(paths[0],n));
const report={people:[],total:{correct:0,calledWrong:0,deviations:0,missed:0,byError:{},checks:{}}};
for(const person of people){
  const weights=join(paths[2],PREFIX[exercise]+'-weights-without-'+person.toLowerCase()+'.mjs');
  const fit=spawnSync(python,['training/form_train.py',paths[1],'--exercise',exercise,'--exclude',person,'--out',weights,'--report',join(paths[2],PREFIX[exercise]+'-report-without-'+person.toLowerCase()+'.json'),
    ...(flags.ceiling?['--ceiling',flags.ceiling]:[]),...(flags.warmup?['--warmup',flags.warmup]:[])],{encoding:'utf8'});
  if(fit.status!==0)throw Error(fit.stderr||'form_train.py failed');
  const models=(await import(pathToFileURL(resolve(weights)).href)).default;
  // --view truth: the judge is told the annotated viewing angle, as an application with world
  // landmarks and a perfect view estimate would know it. Edges return to annotated degrees (the
  // estimate of the application reads 45 annotated degrees as 38).
  const truth=flags.view==='truth';
  if(truth)for(const model of Object.values(models.errors))model.band=model.band.map(v=>v===0||v===91?v:Math.round(v*45/38));
  const tally={person,correct:0,calledWrong:0,deviations:0,missed:0,valid:{tp:0,fp:0,fn:0},byError:{},checks:{}};
  for(const file of files){
    const {header,frames}=framesOf(file,'auto');
    if(header.person!==person)continue;
    const edit=truth?(f)=>{const rep=header.truth.find(t=>f.at>=t.first_ms-400&&f.at<=t.last_ms+900);f.viewAngle=rep?Math.abs(rep.view_angle):f.viewAngle}:null;
    const {found}=replay(frames,{...releaseOptions,formWeights:models},{exercise,view:VIEW[exercise],edit});
    for(const {truth,rep} of match(header.truth,found).pairs){
      const error=truth.errors[0]||null,reported=rep.quality==='fail';
      // Reported for the right reason: the correction named is the deviation annotated.
      const right=reported&&CUES[exercise][error]===rep.error;
      // Which correction spoke: on a correct repetition that is a false alarm to attribute.
      const spoken=tally.spoken??={};
      if(reported){const c=spoken[rep.error]??={correct:0,other:0};truth.correct?c.correct++:c.other++;}
      const check=(key,t)=>{const c=tally[key][t]??={n:0,flagged:0,right:0};c.n++;c.flagged+=reported;c.right+=right};
      // A deviation the application lets through is a false count of a valid repetition.
      if(truth.correct){tally.correct++;tally.calledWrong+=reported;tally.valid.tp+=!reported;tally.valid.fn+=reported;check('byError','correct')}
      else{tally.deviations++;tally.missed+=!reported;tally.valid.fp+=!reported;check('byError',error)}
      // Every model's own verdict, to see which one carried the judgment.
      for(const c of rep.evidence.form?.review?.checks||[]){
        if(c.status!=='scored')continue;
        const cell=tally.checks[c.error]??={scored:0,likely:0,error:truth.errors.includes(c.error),trueError:0,caught:0,falseLikely:0};
        cell.scored++;cell.likely+=c.verdict==='likely';
        if(truth.errors.includes(c.error)){cell.trueError++;cell.caught+=c.verdict==='likely'}
        else cell.falseLikely+=c.verdict==='likely';
      }
    }
  }
  report.people.push(tally);
}
const sum=key=>report.people.reduce((n,p)=>n+p[key],0);
report.total={correct:sum('correct'),calledWrong:sum('calledWrong'),deviations:sum('deviations'),missed:sum('missed')};
report.total.falseAlarm=report.total.correct?report.total.calledWrong/report.total.correct:null;
report.total.missRate=report.total.deviations?report.total.missed/report.total.deviations:null;
report.total.misjudged=report.total.falseAlarm!==null&&report.total.missRate!==null?(report.total.falseAlarm+report.total.missRate)/2:null;
// The counting F1 of the deck when only repetitions the annotation calls correct are valid events.
report.total.valid={};for(const k of ['tp','fp','fn'])report.total.valid[k]=report.people.reduce((n,p)=>n+p.valid[k],0);
report.total.validF1=2*report.total.valid.tp/(2*report.total.valid.tp+report.total.valid.fp+report.total.valid.fn)||null;
report.total.checks={};
const pct=v=>v===null||v===undefined?'-':(100*v).toFixed(1)+'%';
console.log('judged with models fitted without the person (training/form_train.py --exclude), exercise',exercise);
console.log(pad('person',8),pad('合格',8),pad('误报',8),pad('偏差',8),pad('漏报',8),pad('误报率',9),pad('漏报率',9),pad('平均',8));
const show=(name,t)=>console.log(pad(name,8),pad(t.correct,8),pad(t.calledWrong,8),pad(t.deviations,8),pad(t.missed,8),pad(pct(t.falseAlarm),9),pad(pct(t.missRate),9),pad(pct(t.misjudged),8));
function pad(v,w){return String(v??'-').padStart(w)}
for(const t of report.people)show(t.person,{...t,falseAlarm:t.correct?t.calledWrong/t.correct:null,missRate:t.deviations?t.missed/t.deviations:null,misjudged:t.correct&&t.deviations?(t.calledWrong/t.correct+t.missed/t.deviations)/2:null});
show('all',report.total);
console.log('counting only the correct repetitions as valid events: F1 '+pct(report.total.validF1)+' (deviations let through '+report.total.valid.fp+', correct repetitions rejected '+report.total.valid.fn+')');
console.log('\ndeviations per type: reported at all / reported with the matching correction:');
const byError={};
for(const p of report.people)for(const [error,c] of Object.entries(p.byError)){const cell=byError[error]??={n:0,flagged:0,right:0};for(const k of Object.keys(cell))cell[k]+=c[k]}
for(const [error,c] of Object.entries(byError))console.log('  '+pad(error,22),pad(c.flagged+'/'+c.n,10),pad(c.right,6),error==='correct'?pct(c.flagged/c.n)+'  <- false alarms':pct(c.flagged/c.n)+' / '+pct(c.right/c.n));
console.log('\neach correction that spoke: on correct repetitions (false alarms to attribute) / on deviating ones:');
const spoken={};
for(const p of report.people)for(const [cue,c] of Object.entries(p.spoken||{})){const cell=spoken[cue]??={correct:0,other:0};cell.correct+=c.correct;cell.other+=c.other}
for(const [cue,c] of Object.entries(spoken).sort((a,b)=>b[1].correct-a[1].correct))console.log('  '+pad(cue,26),pad(c.correct,6),pad(c.other,8));
console.log('\neach model on its own (only repetitions inside its viewing range and after the warm-up):');
for(const p of report.people)for(const [error,c] of Object.entries(p.checks)){const cell=report.total.checks[error]??={scored:0,likely:0,trueError:0,caught:0,falseLikely:0};
  for(const k of Object.keys(cell))cell[k]+=c[k]}for(const [error,c] of Object.entries(report.total.checks))console.log('  '+pad(error,22),'caught '+pad(c.caught+'/'+c.trueError,10),' false "likely" on others '+pad(c.falseLikely,6),' scored '+c.scored);
const out=join(paths[2],PREFIX[exercise]+'-evaluate.json');
writeFileSync(out,JSON.stringify(report,null,1));
console.log('\nwrote',out);
