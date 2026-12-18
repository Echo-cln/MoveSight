// Writes the standard profile of every exercise of the library, section by section, and checks
// that whatever claims to be calibrated is really reached by the application as it ships.
//
// node training/profile.mjs [--out training/standard-profiles] [--form training/form-report.json]
//                           [--raise-form training/raise-report.json]
//
// Writes <out>.json and <out>.md. Leaves with exit code 1 when a check fails, so a threshold
// entry that nothing reads, or a model whose correction has no rule, is caught before a release.
import {readFileSync,writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {EX,REGIONS} from '../web/js/library.mjs';
import {variants,ratio} from '../web/js/profiles.mjs';
import {templates} from '../web/js/traces.mjs';
import {thresholds} from '../web/js/thresholds.mjs';
import {PoseCoach,RULE,SQUAT_DROP_RULE,RAISE_RISE_RULE,DROP_SCALE,RAISE_SCALE,EXTENSION_SCALE,releaseOptions} from '../web/js/pose-coach.mjs';
import squatWeights from '../web/js/learned/form-weights.mjs';
import raiseWeights from '../web/js/learned/raise-weights.mjs';
import {FORM_ERRORS} from '../web/js/form-review.mjs';
import {expandRules} from '../web/js/feedback.mjs';

const args=process.argv.slice(2),flags={};
for(let i=0;i<args.length;i++)if(args[i].startsWith('--'))flags[args[i].slice(2)]=args[++i];
const out=resolve(flags.out||'training/standard-profiles');
const read=file=>file?JSON.parse(readFileSync(file,'utf8')):null;
const family=e=>['goblet','barbellSquat'].includes(e)?'squat':(variants[e]||e);
const VIEWS=['side','front','oblique'];
// The exercises with deviation models fitted on professionally labelled repetitions: their
// weights, their training reports and the words of the document.
const REVIEWED={
  squat:{weights:squatWeights,report:read(flags.form),title:'深蹲',word:'深蹲',landmarks:'肩、髋、膝、踝、脚跟、脚尖'},
  lateralRaise:{weights:raiseWeights,report:read(flags['raise-form']),title:'抬臂（侧平举）',word:'抬臂',landmarks:'肩、肘、腕、髋、耳、鼻'}
};
// The correction each trained model speaks and its name, as the application lists them.
const CUE=Object.fromEntries(Object.values(FORM_ERRORS).flat().map(([error,cue])=>[error,cue]));
const NAMES=Object.fromEntries(Object.values(FORM_ERRORS).flat().map(([error,,name])=>[error,name]));
// The metric the shipped configuration reads for an exercise: the squat family by the hip's fall,
// the lateral raise by the wrist's rise, the shoulder extension by the wrist's rise from its
// hanging level, the ratio families by their torso-normalised ratio, everything else by a
// projected angle.
const metricOf=e=>family(e)==='squat'?'hip_drop':family(e)==='lateralRaise'?'wrist_rise':family(e)==='shoulderExtension'?'wrist_back':ratio.has(e)?'torso_ratio':'projected_angle';
const METRIC_NAMES={projected_angle:'投影角度',torso_ratio:'躯干归一化比值',hip_drop:'髋部下降量',wrist_rise:'腕部抬起量',wrist_back:'腕部相对垂臂的抬升量'};
const pct=v=>v===null||v===undefined?'—':(100*v).toFixed(1)+'%';
const mark=(ok,text)=>ok?'✔ '+text:'— '+text;

// The rules of the plain squat, as the application assembles them (app.js keeps its own two).
const appSource=readFileSync(new URL('../web/js/app.js',import.meta.url),'utf8');
const appViews=id=>appSource.match(new RegExp("id: '"+id+"'[\\s\\S]*?views: \\[([^\\]]*)\\]"))[1].match(/front|side|oblique/g);
const table={squat:['squat_depth','squat_knee'].map(id=>({id,views:['front','side','oblique'].filter(v=>appViews(id).includes(v))})),pushup:[],goblet:[],barbellSquat:[]};
expandRules(table);
const rulesOf=id=>table[id].map(r=>r.id);
// The deviations that fixed rules name, their thresholds set on labelled repetitions of the
// viewing-angle set without fitting a model (pose-coach.mjs EXTENSION_*).
const FIXED={shoulderExtension:[['shoulderExtension_bent','手臂弯曲'],['shoulderExtension_torso','躯干前倾'],['shoulderExtension_turn','躯干转动'],
  ['shoulderExtension_shoulder','耸肩'],['shoulderExtension_side','手臂向体侧甩开']]};
const FIXED_TITLE={shoulderExtension:'哑铃肩后伸'};
// How each fixed rule reads, in a word (feedback.mjs carries the full basis).
const FIXED_READS={shoulderExtension_bent:'手臂在画面内：腕到肩的距离短于臂长的 96%',shoulderExtension_torso:'手臂一侧：肩比髋向体前移出超过躯干长的 10%',
  shoulderExtension_turn:'各角度：两肩比垂臂时分开超出躯干长的 20%；正面半圈（两肩垂臂时显示 ≥ 0.7 躯干宽）另读世界坐标：肩线相对髋线转动 ≥ 15 度',shoulderExtension_shoulder:'耳或鼻到抬起侧肩膀比垂臂时靠近超过大腿长的 15%，躯干前倾时不读',
  shoulderExtension_side:'正面半圈：腕向体侧移出超过躯干长的一半'};

const rows=[],failures=[];
for(const [id,ex] of Object.entries(EX)){
  // The range rule the shipped configuration reads: the squat's by the hip drop, the lateral
  // raise's by the wrist's rise when that signal is the released one.
  const f=family(id),rule=f==='squat'?SQUAT_DROP_RULE:f==='lateralRaise'&&releaseOptions.armSignal==='rise'?RAISE_RISE_RULE:RULE[f],metric=metricOf(id),reviewed=REVIEWED[id];
  if(!rule)failures.push(id+' has no range rule');
  const entry=VIEWS.map(view=>id+'/'+metric+'/'+view);
  const calibrated=entry.every(key=>thresholds[key]!==undefined);
  if(entry.some(key=>thresholds[key]!==undefined)&&!calibrated)failures.push(id+' is calibrated for some camera positions only');
  // The coach of the shipped configuration must construct for every exercise (options resolve).
  new PoseCoach(id,ex.camera,'mediapipe',1,{...releaseOptions});
  rows.push({id,name:ex.name,en:ex.en,category:ex.category,type:ex.type,family:f,primary:ex.primary,secondary:ex.secondary,
    camera:ex.camera,landmarks:ex.landmarks,
    // 空间： what is measured, and from when a repetition counts
    spatial:{metric,rule,calibrated,goal:calibrated?thresholds[entry[0]]:rule?.[3]},
    // 时序： the phases of the catalogue, and whether a reference trajectory exists for the family
    temporal:{phases:ex.phases,trajectory:!!templates[f],trajectoryPoints:templates[f]?.length||0},
    // 偏差样本： deviation models fitted on professionally labelled repetitions. The loaded
    // variants share the squat's calibrated depth cut, not its models.
    deviations:reviewed?Object.entries(reviewed.weights.errors).map(([error,m])=>({error,name:NAMES[error],flag:m.flag,relative:(m.relative||[]).length>0,band:m.band,
      leftOut:m.leftOut?{auc:m.leftOut.auc,recall:m.leftOut.cautious.recall,falseAlarm:m.leftOut.cautious.falseAlarm}:null,
      samples:reviewed.report?.models[error]?{rows:reviewed.report.models[error].rows,positives:reviewed.report.models[error].positives}:null})):null,
    // 偏差样本： the deviations that fixed rules name, where no model was fitted.
    fixed:FIXED[id]?FIXED[id].map(([rule,name])=>({rule,name,reads:FIXED_READS[rule]})):null,
    // 拍摄条件： the camera the catalogue recommends and, for a reviewed exercise, where each rule applies
    cameraConditions:{recommended:ex.camera,note:ex.view.split('\n')[0],rules:reviewed?table[id].map(r=>({id:r.id,views:r.views})):null},
    // 个体适配： read against the person's own earlier repetitions
    adaptation:reviewed?{reference:'SessionReference',warmup:reviewed.weights.warmup,relativeModels:Object.values(reviewed.weights.errors).filter(m=>m.relative?.length).length}:null});
}
// Every threshold entry must name an exercise, a metric the application reads and a camera position.
for(const key of Object.keys(thresholds)){
  const [id,metric,view]=key.split('/');
  if(!EX[id])failures.push('threshold '+key+' names no exercise of the library');
  else if(metricOf(id)!==metric)failures.push('threshold '+key+' is never read: the application measures '+metricOf(id)+' for '+id);
  else if(!VIEWS.includes(view))failures.push('threshold '+key+' names no camera position');
}
for(const [id,{weights}] of Object.entries(REVIEWED))
  for(const [error,m] of Object.entries(weights.errors)){
    if(!rulesOf(id).includes(CUE[error]))failures.push('model '+error+' corrects through a rule '+id+' does not have');
    if((m.relative||[]).some(name=>!m.features.includes(name)))failures.push('model '+error+' reads '+m.relative.find(name=>!m.features.includes(name))+' relative, but was not fitted on it');
    if(!m.band||m.band[0]>=m.band[1])failures.push('model '+error+' has no viewing range');
  }
for(const row of rows){
  for(const region of [...row.primary,...row.secondary])if(!REGIONS.includes(region))failures.push(row.id+' names a region outside the catalogue: '+region);
  if(row.temporal.trajectory&&templates[row.family].some(point=>point.length!==3))failures.push(row.id+' has a reference trajectory that is not three channels');
  for(const m of row.fixed||[])if(!rulesOf(row.id).includes(m.rule))failures.push('fixed rule '+m.rule+' is not a rule '+row.id+' has');
}

const withCalibration=rows.filter(r=>r.spatial.calibrated).map(r=>r.id);
const withTrajectory=rows.filter(r=>r.temporal.trajectory).map(r=>r.id);
const withModels=rows.filter(r=>r.deviations?.length).map(r=>r.id);
const withFixed=rows.filter(r=>r.fixed?.length).map(r=>r.id);
const withAdaptation=rows.filter(r=>r.adaptation).map(r=>r.id);
const goalText=r=>r.spatial.metric==='hip_drop'?'目标 '+r.spatial.goal+'（髋部下降 '+(100*r.spatial.goal/DROP_SCALE).toFixed(0)+'%）'
  :r.spatial.metric==='wrist_rise'?'目标 '+r.spatial.goal+'（腕部行程 '+(100*r.spatial.goal/RAISE_SCALE).toFixed(0)+'%）'
  :r.spatial.metric==='wrist_back'?'目标 '+r.spatial.goal+'（腕部抬升 '+(r.spatial.goal/EXTENSION_SCALE).toFixed(2)+' 躯干长；只计次，不判幅度）'
  :r.spatial.metric==='torso_ratio'?'目标 '+Number(r.spatial.goal).toFixed(3):'目标 '+Math.round(r.spatial.goal)+'°';
const lines=[];
lines.push('# 标准动作档案','');
lines.push('由 `node training/profile.mjs` 从代码与训练报告生成，请勿手改。“✔”表示该部分有据可查，“—”表示仍是空的或只有工程预设。','');
lines.push('## 总览','');
lines.push('- 空间（幅度规则）：'+rows.length+' 项都有度量与目标；其中 '+withCalibration.length+' 项的目标值来自真人标定（'+(withCalibration.join('、')||'无')+'），其余 '+(rows.length-withCalibration.length)+' 项是 web/js/profiles.mjs 与 pose-coach.mjs 的工程预设。');
lines.push('- 时序（阶段与参考轨迹）：'+rows.length+' 项都有目录阶段；'+withTrajectory.length+' 项有所属家族的参考轨迹（web/js/traces.mjs，'+[...new Set(withTrajectory.map(id=>family(id)))].join('、')+'），为合成序列，不是真人标定。');
lines.push('- 偏差样本（按专业标注训练的偏差模型）：'+(withModels.length?withModels.map(id=>REVIEWED[id].title).join('、'):'无')+'。负重深蹲变式沿用深蹲的标定幅度阈值，不使用这些模型。');
lines.push('- 固定规则纠错（阈值按标注回放定，未训练模型）：'+(withFixed.length?withFixed.map(id=>FIXED_TITLE[id]+'（'+rows.find(r=>r.id===id).fixed.map(m=>m.name).join('、')+'）').join('；'):'无')+'。');
lines.push('- 个体适配（对照本人此前动作）：'+(withAdaptation.length?withAdaptation.map(id=>REVIEWED[id].title).join('、'):'无')+'。');
lines.push('- 拍摄条件：每项有推荐机位与所需关键点，见逐项登记。','');
lines.push('## 逐项登记','');
lines.push('| 动作 | 类别 | 主练 | 推荐机位 | 空间：度量 / 目标 | 时序：阶段 / 参考轨迹 | 偏差样本 | 个体适配 |');
lines.push('|---|---|---|---|---|---|---|---|');
for(const r of rows){
  lines.push('| '+r.name+' '+r.en+' | '+r.category+' | '+r.primary.join('、')+' | '+({side:'侧面',front:'正面',oblique:'斜侧'}[r.camera])+' | '
    +mark(!!r.spatial.rule,METRIC_NAMES[r.spatial.metric]+'，'+goalText(r)+(r.spatial.calibrated?'，真人标定':'，预设'))
    +' | ✔ '+r.temporal.phases.length+' 步 / '+(r.temporal.trajectory?'✔ 参考轨迹 '+r.temporal.trajectoryPoints+' 点':'—')
    +' | '+(r.deviations?r.deviations.map(m=>m.name+(m.flag?'':'（仅复核）')).join('、'):r.fixed?r.fixed.map(m=>m.name).join('、')+'（固定规则）':'—')
    +' | '+(r.adaptation?'✔ '+r.adaptation.warmup+' 次后对照本人基准':'—')+' |');
}
lines.push('');
for(const [id,{report,title,word,landmarks}] of Object.entries(REVIEWED)){
  lines.push('## '+title+'的拍摄条件与纠错规则','');
  lines.push('推荐机位：'+({side:'侧面',front:'正面',oblique:'斜侧'}[EX[id].camera])+'；所需关键点：'+EX[id].landmarks.join('、')+'（MediaPipe 编号：'+landmarks+'）。','');
  lines.push('| 规则 | 可纠错的机位 |');
  lines.push('|---|---|');
  for(const r of table[id])lines.push('| '+r.id+' | '+r.views.map(v=>({side:'侧面',front:'正面',oblique:'斜侧'}[v])).join('、')+' |');
  lines.push('');
  lines.push('## '+title+'偏差模型','');
  if(report)lines.push('训练集：'+report.rows+' 次专业标注的'+word+'，'+report.people.length+' 人（'+report.people.join('、')+'）；本人基准预热 '+report.warmup+' 次；留出验证的误报上限 '+pct(report.falseAlarmCeiling)+'。','');
  lines.push('| 偏差 | 可见角度范围（应用估计） | 特征相对本人 | 样本（正例/总数） | 留出 AUC | 留出召回 | 留出误报 |');
  lines.push('|---|---|---|---|---|---|---|');
  for(const m of rows.find(r=>r.id===id).deviations)lines.push('| '+m.name+' | '+m.band[0]+'–'+m.band[1]+'° | '+(m.relative?'是':'否')+' | '+(m.samples?m.samples.positives+' / '+m.samples.rows:'—')+' | '+(m.leftOut?m.leftOut.auc.toFixed(3):'—')+' | '+pct(m.leftOut?.recall)+' | '+pct(m.leftOut?.falseAlarm)+' |');
  lines.push('');
  lines.push('“留出”指轮流用其余四人拟合、在本人身上验证。标“仅复核”的模型留出误报过高，只出现在复核里，不进入纠错提示。角度是世界坐标估计值，比真实机位角小：45 度读作约 38–40 度，90 度读作约 77 度。');
  if(id==='lateralRaise')lines.push('“特征相对本人”为“否”的手臂弯曲模型在 40° 内直接读折臂量（腕到肩的距离短于上臂加前臂之和）：手臂前摆时同样显短，关节点分不开两者，因此会按弯臂一并提示；它的误报上限因此放宽到 5%，留出验证里合格抬臂被点名约 0.8%。抬臂被身体挡住的机位（约 60° 以外）不读。');
  lines.push('');
}
for(const id of withFixed){
  const row=rows.find(r=>r.id===id);
  lines.push('## '+FIXED_TITLE[id]+'的拍摄条件与纠错规则','');
  lines.push('推荐机位：'+({side:'侧面',front:'正面',oblique:'斜侧'}[EX[id].camera])+'；'+EX[id].view.split('\n')[0].replace(/。$/,'')+'；所需关键点：'+EX[id].landmarks.join('、')+'（MediaPipe 编号）。','');
  lines.push('| 偏差 | 规则 | 读什么 |');
  lines.push('|---|---|---|');
  for(const m of row.fixed)lines.push('| '+m.name+' | '+m.rule+' | '+m.reads+' |');
  lines.push('');
  lines.push('阈值按 REHAB26-ViewAngles 的标注回放定（CC BY-NC 4.0，仅非商业研究），没有训练模型，也不对照本人基准。每次读的是动作上半程的中位读数，对照本人垂臂时的姿势。');
  lines.push('');
}
writeFileSync(out+'.json',JSON.stringify({generated:new Date().toISOString(),exercises:rows.length,withCalibration,withTrajectory,withModels,withAdaptation,checks:failures,rows},null,1));
writeFileSync(out+'.md',lines.join('\n')+'\n');
console.log('exercises',rows.length,'| calibrated',withCalibration.length,withCalibration.join(','),'| trajectory',withTrajectory.length,'| models',withModels.length,withModels.join(','),'| adaptation',withAdaptation.length,withAdaptation.join(','));
console.log('wrote',out+'.md and',out+'.json');
if(failures.length){console.log('\nFAILED');for(const f of failures)console.log('  '+f);process.exitCode=1}
else console.log('all checks passed');
