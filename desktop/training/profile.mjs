// Writes the standard profile of every exercise of the library, section by section, and checks
// that whatever claims to be calibrated is really reached by the application as it ships.
//
// node training/profile.mjs [--out training/standard-profiles] [--form training/form-report.json]
//
// Writes <out>.json and <out>.md. Leaves with exit code 1 when a check fails, so a threshold
// entry that nothing reads, or a model whose correction has no rule, is caught before a release.
import {readFileSync,writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {EX,REGIONS} from '../web/js/library.mjs';
import {variants,ratio} from '../web/js/profiles.mjs';
import {templates} from '../web/js/traces.mjs';
import {thresholds} from '../web/js/thresholds.mjs';
import {PoseCoach,RULE,SQUAT_DROP_RULE,DROP_SCALE,releaseOptions} from '../web/js/pose-coach.mjs';
import weights from '../web/js/learned/form-weights.mjs';
import {expandRules} from '../web/js/feedback.mjs';

const args=process.argv.slice(2),flags={};
for(let i=0;i<args.length;i++)if(args[i].startsWith('--'))flags[args[i].slice(2)]=args[++i];
const out=resolve(flags.out||'training/standard-profiles');
const report=flags.form?JSON.parse(readFileSync(flags.form,'utf8')):null;
const family=e=>['goblet','barbellSquat'].includes(e)?'squat':(variants[e]||e);
const VIEWS=['side','front','oblique'];
// The correction each trained model speaks; each has to be a rule of the squat.
const CUE={ERR_KNEES_INSIDE:'squat_knee',ERR_TORSO_TO_SIDE:'squat_side',ERR_LIFTED_HEELS:'squat_heel',ERR_KNEES_FORWARD:'squat_knees_forward',ERR_SHALLOW_SQUAT:'squat_depth'};
const NAMES={ERR_KNEES_INSIDE:'膝内扣',ERR_TORSO_TO_SIDE:'躯干侧偏',ERR_LIFTED_HEELS:'脚跟抬起',ERR_KNEES_FORWARD:'膝盖过脚尖',ERR_SHALLOW_SQUAT:'幅度不足'};
// The metric the shipped configuration reads for an exercise: the squat family by the hip's fall,
// the ratio families by their torso-normalised ratio, everything else by a projected angle.
const metricOf=e=>family(e)==='squat'?'hip_drop':ratio.has(e)?'torso_ratio':'projected_angle';
const METRIC_NAMES={projected_angle:'投影角度',torso_ratio:'躯干归一化比值',hip_drop:'髋部下降量'};
const pct=v=>v===null||v===undefined?'—':(100*v).toFixed(1)+'%';
const mark=(ok,text)=>ok?'✔ '+text:'— '+text;

// The rules of the plain squat, as the application assembles them (app.js keeps its own two).
const appSource=readFileSync(new URL('../web/js/app.js',import.meta.url),'utf8');
const appViews=id=>appSource.match(new RegExp("id: '"+id+"'[\\s\\S]*?views: \\[([^\\]]*)\\]"))[1].match(/front|side|oblique/g);
const table={squat:['squat_depth','squat_knee'].map(id=>({id,views:['front','side','oblique'].filter(v=>appViews(id).includes(v))})),pushup:[],goblet:[],barbellSquat:[]};
expandRules(table);
const squatRules=table.squat.map(r=>r.id);

const rows=[],failures=[];
for(const [id,ex] of Object.entries(EX)){
  const f=family(id),rule=f==='squat'?SQUAT_DROP_RULE:RULE[f],metric=metricOf(id);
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
    deviations:id==='squat'?Object.entries(weights.errors).map(([error,m])=>({error,name:NAMES[error],flag:m.flag,relative:(m.relative||[]).length>0,band:m.band,
      leftOut:m.leftOut?{auc:m.leftOut.auc,recall:m.leftOut.cautious.recall,falseAlarm:m.leftOut.cautious.falseAlarm}:null,
      samples:report?.models[error]?{rows:report.models[error].rows,positives:report.models[error].positives}:null})):null,
    // 拍摄条件： the camera the catalogue recommends and, for the squat, where each rule applies
    cameraConditions:{recommended:ex.camera,note:ex.view.split('\n')[0],rules:f==='squat'?squatRules.map(r=>({id:r,views:table.squat.find(x=>x.id===r).views})):null},
    // 个体适配： read against the person's own earlier repetitions
    adaptation:id==='squat'?{reference:'SessionReference',warmup:weights.warmup,relativeModels:Object.values(weights.errors).filter(m=>m.relative?.length).length}:null});
}
// Every threshold entry must name an exercise, a metric the application reads and a camera position.
for(const key of Object.keys(thresholds)){
  const [id,metric,view]=key.split('/');
  if(!EX[id])failures.push('threshold '+key+' names no exercise of the library');
  else if(metricOf(id)!==metric)failures.push('threshold '+key+' is never read: the application measures '+metricOf(id)+' for '+id);
  else if(!VIEWS.includes(view))failures.push('threshold '+key+' names no camera position');
}
for(const [error,m] of Object.entries(weights.errors)){
  if(!squatRules.includes(CUE[error]))failures.push('model '+error+' corrects through a rule the squat does not have');
  if((m.relative||[]).some(name=>!m.features.includes(name)))failures.push('model '+error+' reads '+m.relative.find(name=>!m.features.includes(name))+' relative, but was not fitted on it');
  if(!m.band||m.band[0]>=m.band[1])failures.push('model '+error+' has no viewing range');
}
for(const row of rows){
  for(const region of [...row.primary,...row.secondary])if(!REGIONS.includes(region))failures.push(row.id+' names a region outside the catalogue: '+region);
  if(row.temporal.trajectory&&templates[row.family].some(point=>point.length!==3))failures.push(row.id+' has a reference trajectory that is not three channels');
}

const withCalibration=rows.filter(r=>r.spatial.calibrated).map(r=>r.id);
const withTrajectory=rows.filter(r=>r.temporal.trajectory).map(r=>r.id);
const withModels=rows.filter(r=>r.deviations?.length).map(r=>r.id);
const withAdaptation=rows.filter(r=>r.adaptation).map(r=>r.id);
const goalText=r=>r.spatial.metric==='hip_drop'?'目标 '+r.spatial.goal+'（髋部下降 '+(100*r.spatial.goal/DROP_SCALE).toFixed(0)+'%）'
  :r.spatial.metric==='torso_ratio'?'目标 '+Number(r.spatial.goal).toFixed(3):'目标 '+Math.round(r.spatial.goal)+'°';
const lines=[];
lines.push('# 标准动作档案','');
lines.push('由 `node training/profile.mjs` 从代码与训练报告生成，请勿手改。“✔”表示该部分有据可查，“—”表示仍是空的或只有工程预设。','');
lines.push('## 总览','');
lines.push('- 空间（幅度规则）：'+rows.length+' 项都有度量与目标；其中 '+withCalibration.length+' 项的目标值来自真人标定（'+(withCalibration.join('、')||'无')+'），其余 '+(rows.length-withCalibration.length)+' 项是 web/js/profiles.mjs 与 pose-coach.mjs 的工程预设。');
lines.push('- 时序（阶段与参考轨迹）：'+rows.length+' 项都有目录阶段；'+withTrajectory.length+' 项有所属家族的参考轨迹（web/js/traces.mjs，'+[...new Set(withTrajectory.map(id=>family(id)))].join('、')+'），为合成序列，不是真人标定。');
lines.push('- 偏差样本（按专业标注训练的偏差模型）：'+(withModels.length?withModels.join('、'):'无')+'。负重深蹲变式沿用深蹲的标定幅度阈值，不使用这些模型。');
lines.push('- 个体适配（对照本人此前动作）：'+(withAdaptation.length?withAdaptation.join('、'):'无')+'。');
lines.push('- 拍摄条件：每项有推荐机位与所需关键点，见逐项登记。','');
lines.push('## 逐项登记','');
lines.push('| 动作 | 类别 | 主练 | 推荐机位 | 空间：度量 / 目标 | 时序：阶段 / 参考轨迹 | 偏差样本 | 个体适配 |');
lines.push('|---|---|---|---|---|---|---|---|');
for(const r of rows){
  lines.push('| '+r.name+' '+r.en+' | '+r.category+' | '+r.primary.join('、')+' | '+({side:'侧面',front:'正面',oblique:'斜侧'}[r.camera])+' | '
    +mark(!!r.spatial.rule,METRIC_NAMES[r.spatial.metric]+'，'+goalText(r)+(r.spatial.calibrated?'，真人标定':'，预设'))
    +' | ✔ '+r.temporal.phases.length+' 步 / '+(r.temporal.trajectory?'✔ 参考轨迹 '+r.temporal.trajectoryPoints+' 点':'—')
    +' | '+(r.deviations?r.deviations.map(m=>m.name+(m.flag?'':'（仅复核）')).join('、'):'—')
    +' | '+(r.adaptation?'✔ '+r.adaptation.warmup+' 次后对照本人基准':'—')+' |');
}
lines.push('');
lines.push('## 深蹲的拍摄条件与纠错规则','');
lines.push('');
lines.push('推荐机位：'+({side:'侧面',front:'正面',oblique:'斜侧'}[EX.squat.camera])+'；所需关键点：'+EX.squat.landmarks.join('、')+'（MediaPipe 编号：肩、髋、膝、踝、脚跟、脚尖）。','');
lines.push('| 规则 | 可纠错的机位 |');
lines.push('|---|---|');
for(const r of table.squat)lines.push('| '+r.id+' | '+r.views.map(v=>({side:'侧面',front:'正面',oblique:'斜侧'}[v])).join('、')+' |');
lines.push('');
lines.push('## 深蹲偏差模型','');
lines.push('');
if(report)lines.push('训练集：'+report.rows+' 次专业标注的深蹲，'+report.people.length+' 人（'+report.people.join('、')+'）；本人基准预热 '+report.warmup+' 次；留出验证的误报上限 '+pct(report.falseAlarmCeiling)+'。','');
lines.push('| 偏差 | 可见角度范围（应用估计） | 特征相对本人 | 样本（正例/总数） | 留出 AUC | 留出召回 | 留出误报 |');
lines.push('|---|---|---|---|---|---|---|');
for(const m of rows.find(r=>r.id==='squat').deviations)lines.push('| '+m.name+' | '+m.band[0]+'–'+m.band[1]+'° | '+(m.relative?'是':'否')+' | '+(m.samples?m.samples.positives+' / '+m.samples.rows:'—')+' | '+(m.leftOut?m.leftOut.auc.toFixed(3):'—')+' | '+pct(m.leftOut?.recall)+' | '+pct(m.leftOut?.falseAlarm)+' |');
lines.push('');
lines.push('“留出”指轮流用其余四人拟合、在本人身上验证。标“仅复核”的模型留出误报过高，只出现在复核里，不进入纠错提示。角度是世界坐标估计值，比真实机位角约小 5–7°。','');
writeFileSync(out+'.json',JSON.stringify({generated:new Date().toISOString(),exercises:rows.length,withCalibration,withTrajectory,withModels,withAdaptation,checks:failures,rows},null,1));
writeFileSync(out+'.md',lines.join('\n')+'\n');
console.log('exercises',rows.length,'| calibrated',withCalibration.length,withCalibration.join(','),'| trajectory',withTrajectory.length,'| models',withModels.length,withModels.join(','),'| adaptation',withAdaptation.length,withAdaptation.join(','));
console.log('wrote',out+'.md and',out+'.json');
if(failures.length){console.log('\nFAILED');for(const f of failures)console.log('  '+f);process.exitCode=1}
else console.log('all checks passed');
