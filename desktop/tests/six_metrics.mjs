// The six metrics of the defense deck, in one command, from replayed recordings and from
// sessions the application exported.
//
// node tests/six_metrics.mjs <replay dir> [--exercise squat|lateralRaise|shoulderExtension] [--form form-evaluate.json]
//                           [--live session.json ...] [--json out.json] [--md out.md] [--tolerance 500]
//                           [--cam 3]   only the recordings of that camera of the viewing-angle set
//
// Replayed landmarks (no video, no screen, no speaker) give the counting F1, the form
// misjudgment and the time from the return to standing to the confirmation. The display and
// voice latency, the correction after a prompt and the gain of the optical flow need live
// recordings with human annotations; they come from web/js/evaluate.mjs, the evaluator of the
// application, when --live names such files.
import {readFileSync,readdirSync,writeFileSync} from 'node:fs';
import {join} from 'node:path';
import {framesOf,replay,match,START_TOLERANCE} from './replay.mjs';
import {coachDefaults,releaseOptions} from '../web/js/pose-coach.mjs';
import {FORM_ERRORS} from '../web/js/form-review.mjs';
import {evaluate} from '../web/js/evaluate.mjs';

const args=process.argv.slice(2),flags={};
const paths=[];
for(let i=0;i<args.length;i++)if(args[i].startsWith('--')){const list=flags[args[i].slice(2)]=[];while(args[i+1]!==undefined&&!args[i+1].startsWith('--'))list.push(args[++i])}else paths.push(args[i]);
if(!paths[0])throw Error('用法：node tests/six_metrics.mjs <replay dir> [--exercise squat|lateralRaise|shoulderExtension] [--cam 3] [--form form-evaluate.json] [--live 导出的训练记录.json ...] [--json out.json] [--md out.md]');
const one=k=>flags[k]?.[0];
// The exercise whose recordings are replayed: the camera position its counter is given, the
// words of the report, and what the configuration before this release read for it.
const EXERCISE={squat:{view:'side',title:'深蹲',low:'浅蹲',before:'0.16 同批'},lateralRaise:{view:'front',title:'抬臂',low:'幅度不足',before:'角度规则'},
  shoulderExtension:{view:'side',title:'肩后伸',low:'幅度不足',before:'默认配置'}};
const exercise=one('exercise')||'squat';
if(!EXERCISE[exercise])throw Error('未知的动作：'+exercise);
const spec=EXERCISE[exercise];
// The correction each annotated deviation should be named by (FORM_ERRORS). The shoulder
// extension has fixed rules only: its five labelled deviations and the rule that names each.
const EXTENSION_ERRORS=[['ERR_BENT_ARM','shoulderExtension_bent','手臂弯曲'],['ERR_TORSO_FORWARD','shoulderExtension_torso','躯干前倾'],
  ['ERR_TORSO_ROTATION','shoulderExtension_turn','躯干转动'],['ERR_ELEVATED_SHOULDER','shoulderExtension_shoulder','耸肩'],
  ['ERR_ARM_TO_SIDE','shoulderExtension_side','手臂向体侧甩开']];
const CUE=Object.fromEntries((FORM_ERRORS[exercise]||EXTENSION_ERRORS).map(([error,cue])=>[error,cue]));
const ERROR=Object.fromEntries(Object.entries(CUE).map(([error,cue])=>[cue,error]));
const [DEPTH_ERROR,DEPTH_CUE]=(FORM_ERRORS[exercise]||[]).find(([error])=>/SHALLOW|LOW_ABDUCTION/.test(error))||[];
const f1=(tp,fp,fn)=>2*tp+fp+fn?2*tp/(2*tp+fp+fn):null;
const share=(a,b)=>b?a/b:null;
const percentile=(a,q)=>{const x=a.filter(Number.isFinite).sort((m,n)=>m-n);return x.length?x[Math.min(x.length-1,Math.ceil(q*x.length)-1)]:null};

const files=readdirSync(paths[0]).filter(n=>n.endsWith('.ndjson')&&(!one('cam')||n.includes('_cam'+one('cam')+'_'))).map(n=>join(paths[0],n));
if(!files.length)throw Error('目录里没有回放文件：'+paths[0]);
const loaded=files.map(file=>framesOf(file,'auto'));

// One pass over the recordings for one configuration. "Valid" counts only repetitions the
// annotation calls correct, as the evaluator of the application does.
function measure(options){
  const t={truth:0,found:0,matched:0,delays:[],valid:{tp:0,fp:0,fn:0},form:{correct:0,calledWrong:0,deviations:0,missed:0,right:0},depth:{shallow:0,caught:0,correct:0,falseAlarm:0},prompts:0,corrected:0,people:{},byClass:{}};
  for(const {header,frames} of loaded){
    const {found}=replay(frames,{...coachDefaults,...options},{exercise,view:spec.view});
    const {pairs}=match(header.truth,found,2200,START_TOLERANCE[exercise]);
    const person=t.people[header.person]??={truth:0,matched:0};
    person.truth+=header.truth.length;t.truth+=header.truth.length;t.found+=found.length;
    for(const {truth,rep,delay} of pairs){
      person.matched++;t.matched++;t.delays.push(delay);
      const pass=rep.quality==='pass';
      if(truth.correct&&pass)t.valid.tp++;else if(!truth.correct&&pass)t.valid.fp++;else if(truth.correct&&!pass)t.valid.fn++;
      if(truth.correct)t.form.calledWrong+=!pass,t.form.correct++;
      else{t.form.deviations++;t.form.missed+=pass;t.form.right+=!pass&&CUE[truth.errors[0]]===rep.error}
      // Too low by the depth verdict, whoever gave it: the fixed cut, the person-relative model,
      // or (the squat) the knee-angle review of 0.16 (evidence.review).
      const low=pass===false&&rep.error===DEPTH_CUE||exercise==='squat'&&rep.evidence.review?.verdict==='review';
      if(truth.errors.includes(DEPTH_ERROR))t.depth.shallow++,t.depth.caught+=low;
      else if(truth.correct)t.depth.correct++,t.depth.falseAlarm+=low;
      // The repetition after a prompted one, in the same recording: did the same deviation show again?
      if(!pass&&ERROR[rep.error]){
        t.prompts++;
        const next=header.truth[header.truth.indexOf(truth)+1];
        if(next&&!next.errors.includes(ERROR[rep.error]))t.corrected++;
      }
      // Each labelled deviation on its own: how many were counted at all, and named right.
      const key=truth.errors.join('+')||'correct',cell=t.byClass[key]??={n:0,counted:0,right:0,alarmed:0};
      cell.n++;cell.counted++;
      if(truth.correct)cell.alarmed+=!pass;else cell.right+=!pass&&CUE[truth.errors[0]]===rep.error;
    }
    for(const truth of header.truth)if(!pairs.some(p=>p.truth===truth))(t.byClass[truth.errors.join('+')||'correct']??={n:0,counted:0,right:0,alarmed:0}).n++;
  }
  const fp=t.found-t.matched,fn=t.truth-t.matched;
  // The same two rates over every annotated repetition, a deviation that was not counted being one
  // that got no correction.
  const clean=t.byClass.correct||{n:0,alarmed:0},deviant=Object.entries(t.byClass).filter(([k])=>k!=='correct');
  const deviantN=deviant.reduce((s,[,v])=>s+v.n,0),named=deviant.reduce((s,[,v])=>s+v.right,0);
  return {truth:t.truth,found:t.found,matched:t.matched,falseCounts:fp,missedCounts:fn,f1:f1(t.matched,fp,fn),
    recall:share(t.matched,t.truth),precision:share(t.matched,t.found),
    validF1:f1(t.valid.tp,t.valid.fp,t.valid.fn),
    delayP50Ms:percentile(t.delays,.5),delayP95Ms:percentile(t.delays,.95),delayN:t.delays.length,
    falseAlarm:share(t.form.calledWrong,t.form.correct),missRate:share(t.form.missed,t.form.deviations),
    misjudged:share(t.form.calledWrong,t.form.correct)!==null&&share(t.form.missed,t.form.deviations)!==null?(share(t.form.calledWrong,t.form.correct)+share(t.form.missed,t.form.deviations))/2:null,
    // Over every annotation: a deviation that was not counted got no correction.
    misjudgedAll:clean.n&&deviantN?.5*(clean.alarmed/clean.n+1-named/deviantN):null,
    matchingCorrection:share(t.form.right,t.form.deviations),formN:{correct:t.form.correct,deviations:t.form.deviations},
    shallowCaught:share(t.depth.caught,t.depth.shallow),shallowCaughtN:t.depth.shallow+' 次'+spec.low,
    shallowFalseAlarm:share(t.depth.falseAlarm,t.depth.correct),shallowFalseAlarmN:t.depth.correct+' 次合格',
    promptedCorrection:share(t.corrected,t.prompts),promptedN:t.prompts,people:t.people,byClass:t.byClass};
}

const base=measure({}),release=measure(releaseOptions);
// --form: the judgments of models fitted without the person recorded (tests/form_evaluate.mjs).
// Without it the shipped models are used, which were fitted on these very people.
const form=one('form')?JSON.parse(readFileSync(one('form'),'utf8')).total:null;
const live=flags.live?.length?evaluate(flags.live.map(f=>JSON.parse(readFileSync(f,'utf8').replace(/^\uFEFF/,''))),Number(one('tolerance')||500)):null;

const pct=v=>v===null||v===undefined?'—':(100*v).toFixed(1)+'%';
const ms=v=>v===null||v===undefined?'—':Math.round(v)+' ms';
const judge=(value,goal,replayed='回放达标，实机待测')=>value===null||value===undefined?'需实机录制':goal(value)?replayed:'未达标';
const rows=[
  ['有效计数 F1','≥ 95%',pct(release.f1),release.matched+' / '+release.truth+' 次标注',judge(release.f1,v=>v>=.95,'达标'),
    '回放：'+spec.before+' '+pct(base.f1)+'；误计 '+release.falseCounts+'，漏计 '+release.missedCounts+'；只数合格动作 '+pct(form?.validF1??release.validF1)],
  ['规范性误判率','≤ 6%',pct(form?.misjudged??release.misjudged),(form?.correct??release.formN.correct)+' 次合格 + '+(form?.deviations??release.formN.deviations)+' 次偏差',judge(form?.misjudged??release.misjudged,v=>v<=.06,'达标'),
    '合格误报 '+pct(form?.falseAlarm??release.falseAlarm)+'，偏差漏报 '+pct(form?.missRate??release.missRate)+(form?'；模型未见过该人':FORM_ERRORS[exercise]?'；模型见过这些人，偏乐观':'；固定规则的阈值按这批标注定，偏乐观')+'；把未计到的也算上 '+pct(release.misjudgedAll)],
  ['判定延迟 P95','≤ 200 ms',live?ms(live.decisionP95ms):ms(release.delayP95Ms),(live?live.displayN:release.delayN)+' 次',judge(live?live.decisionP95ms:release.delayP95Ms,v=>v<=200),
    live?'实机：末帧采集到上屏':'回放：回正到确认，不含渲染'],
  ['语音响应延迟 P95','≤ 350 ms',ms(live?.voiceP95ms),live?live.voiceN+' 次':'',judge(live?.voiceP95ms,v=>v<=350,'达标'),live?'':'需实机录制'],
  // Nobody hears a prompt in a replay; what the next repetition looks like is the recording script's doing.
  ['提示后纠正率','≥ 80%',pct(live?.correctionRate),live?live.correctionN+' 次':'',judge(live?.correctionRate,v=>v>=.8,'达标'),live?'':'需实机录制；回放里提示后下一次未复现 '+pct(release.promptedCorrection)+'，是录制脚本决定的'],
  ['光流辅助识别增益','≥ 10 个百分点',live?.flowGainPP===null||live?.flowGainPP===undefined?'—':live.flowGainPP.toFixed(1)+' pp',live?live.flowN+' 帧':'',judge(live?.flowGainPP,v=>v>=10,'达标'),live?'':'需实机录制']
];
console.log('录像',files.length,'段 ·',Object.keys(release.people).length,'人 · '+spec.title);
for(const [name,goal,value,n,verdict] of rows)console.log(name.padEnd(12),goal.padEnd(12),value.padEnd(10),String(n).padEnd(16),verdict);
console.log('\n按人召回：'+Object.entries(release.people).map(([p,v])=>p+' '+v.matched+'/'+v.truth).join('，'));
if(DEPTH_ERROR)console.log(spec.low+'一项：'+spec.before+'检出 '+pct(base.shallowCaught)+'（'+base.shallowCaughtN+'），合格误报 '+pct(base.shallowFalseAlarm)+'（'+base.shallowFalseAlarmN+'）；本版 '+pct(release.shallowCaught)+'（'+release.shallowCaughtN+'），'+pct(release.shallowFalseAlarm)+'（'+release.shallowFalseAlarmN+'）。模型见过这些人时。');
// What was given a verdict is what was counted; a deviation that was not counted got none.
const labelled=Object.entries(release.byClass).sort();
if(labelled.some(([k])=>k!=='correct'))
  console.log('按标注（'+(one('cam')?'cam'+one('cam'):'全部机位')+'，分母含未计到的）：'+labelled.map(([k,v])=>k+' 命名对 '+v.right+'/'+v.n+'、计到 '+v.counted+'/'+v.n+(k==='correct'?'、误报 '+v.alarmed:'')).join('；'));
if(!live)console.log('\n语音延迟、上屏延迟、提示后纠正和光流增益要用应用导出的训练记录：--live 记录.json（含参与者、分组与人工标注）。');
const report={recordings:files.length,people:Object.keys(release.people),base,release,form,live,rows:rows.map(([name,goal,value,n,verdict,note])=>({name,goal,value,n,verdict,note}))};
if(one('json')){writeFileSync(one('json'),JSON.stringify(report,null,1));console.log('wrote',one('json'))}
if(one('md')){
  writeFileSync(one('md'),'| 指标 | 目标 | 实测 | 样本 | 结论 |\n|---|---|---|---|---|\n'+rows.map(r=>'| '+r[0]+' | '+r[1]+' | '+r[2]+' | '+r[3]+' | '+r[4]+' |').join('\n')+'\n\n'+rows.map(r=>'- '+r[0]+'：'+r[5]).join('\n')+'\n');
  console.log('wrote',one('md'));
}
