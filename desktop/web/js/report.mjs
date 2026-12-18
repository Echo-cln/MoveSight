import {exportMetrics,p95} from './evaluate.mjs';
import {EX,REGIONS} from './library.mjs';
const safe=value=>String(value).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
const counted=(r,c)=>!c.quality_count||(r.credited??(r.manual||r.quality==='pass'));
export const credited=(rows,c)=>rows.reduce((n,r)=>n+(counted(r,c)?(r.seconds||1):0),0);
export function quantity(rows,c){
 const eligible=rows.filter(r=>counted(r,c)), timed=eligible.filter(r=>r.exercise==='forearmPlank');
 const sec=timed.reduce((n,r)=>n+(r.seconds||1),0);
 return [eligible.length>timed.length||!timed.length&&c.exercise!=='forearmPlank'?(eligible.length-timed.length)+' 次':'',
 sec||c.exercise==='forearmPlank'?sec+' 秒':''].filter(Boolean).join(' · ');
}
function monday(day){
 const [y,m,d]=day.split(/[/-]/).map(Number),t=new Date(y,m-1,d,12);
 t.setDate(t.getDate()-(t.getDay()+6)%7);
 return [t.getFullYear(),t.getMonth()+1,t.getDate()].join('-');
}
export function weekly(records,date){
 const counts=Object.fromEntries(REGIONS.map(x=>[x,{primary:0,secondary:0}]));
 const seen=new Set();
 for(const r of records){
   if(seen.has(r.id)||!['browser','self'].includes(r.source)||!r.date||monday(r.date)!==monday(date))continue;
   seen.add(r.id);
   for(const [id,status] of Object.entries(r.groupOutcomes||{})){
     if(status!=='completed')continue;
     const k=r.plan?.[+id.split('-')[1]]?.exercise;
     if(!EX[k])continue;
     for(const role of ['primary','secondary'])for(const x of EX[k][role])counts[x][role]++;
   }
 }
 return counts;
}
export function evidenceText(e){
 if(e.metric==='hold_seconds')return '<p>有效支撑 '+Number(e.duration)+' 秒 · 失稳及丢点已扣除</p>';
 if(!Number.isFinite(e.peak))return '';
 const deg=e.metric?.includes('ratio')?'':'°',fmt=x=>Number(x).toFixed(deg?1:2)+deg;
 const n=Math.max(0,...Object.values(e.issues||{}));
 const items=[e.metric==='hip_drop'
   ?'髋部下降 '+(100*(Number.isFinite(e.hipDrop)?e.hipDrop:e.peak/350)).toFixed(1)+'% · 峰值 '+Number(e.peak).toFixed(0)+' / 目标 '+Number(e.target)
   :e.metric==='wrist_rise'
   ?'腕部抬起约 '+Math.round(Number(e.wristAngle))+'°（垂臂 0°、与肩齐平 90°）· 行程 '+Number(e.wristTravel).toFixed(0)+'% / 目标 '+Number(e.travelGoal)+'%'
   :e.metric==='wrist_back'
   ?'腕部抬升约 '+Number(e.wristBack).toFixed(2)+' 躯干长（垂臂 0、与肩齐平约 1）· 计次门槛 '+Number(e.backGoal).toFixed(2)+' 躯干长'
   :(e.metric==='world_flexion'?'膝屈曲峰值':deg?'角度特征峰值':'归一化特征峰值')+' '+fmt(e.peak)+' / 目标 '+fmt(e.target)];
 // What the deviation rules of the shoulder extension read on the repetition.
 const g=e.extension;
 if(g){
   const read=(label,value,unit)=>Number.isFinite(value)?label+' '+Number(value).toFixed(2)+unit:null;
   items.push([read('手臂伸直度',g.straight,'（1 为伸直）'),read('肩前移',g.lean,' 躯干长'),read('两肩分开',g.width,' 躯干长'),
     read('头肩靠近',g.near,' 大腿长'),read('腕部侧移',g.travel===null?null:Math.abs(g.travel),' 躯干长'),
     read('肩线相对髋线转动',g.turn===null?null:Math.abs(g.turn),' 度')].filter(Boolean).join(' · '));
 }
 if(e.trend)items.push(safe(e.trend.template)+' · '+Number(e.trend.channels)+' 通道 · DTW 距离 '+Number(e.trend.distance).toFixed(3)+' · NCC '+Number(e.trend.ncc).toFixed(2));
 if(e.outMs!=null)items.push('去程 '+(e.outMs/1000).toFixed(2)+' 秒 · 回程 '+(e.backMs/1000).toFixed(2)+' 秒');
 if(e.validFrames)items.push('偏差帧数 '+n+' / '+Number(e.validFrames)+' 帧 · 光流辅助 '+Number(e.flowFrames||0)+' 帧');
 if(e.maxOffset)items.push('髋部最大偏移占肩踝距离 '+(e.maxOffset*100).toFixed(1)+'%');
 if(e.warning)items.push(e.warning==='coordination'?'关节协同需复看 · 趋势相关低于 0.55':'节奏提醒 · 放慢下降，控制回程');
 const check=e.activity;
 if(check){
  const tags=(check.labels||[]).filter(x=>REGIONS.includes(x));
  items.push(check.aligned?'时序复核与所选动作一致'+(tags.length?' · 参考肌群 '+tags.join('、'):''):'时序复核未确认所选动作，保留原计数');
 }
 const review=e.review;
 if(review?.verdict==='review')items.push('本次下蹲比近期动作浅，建议回放比较。此提示不扣次数。');
 if(review?.verdict==='clear')items.push('与此前 '+Number(review.previous)+' 次相比，未检出明显幅度下降');
 if(review?.verdict==='calibrating')items.push('正在建立本组幅度基线 · 已收集 '+(Number(review.previous)+1)+' / 3 次');
 const names={ERR_KNEES_INSIDE:'膝内扣',ERR_TORSO_TO_SIDE:'躯干侧偏',ERR_LIFTED_HEELS:'脚跟抬起',ERR_KNEES_FORWARD:'膝盖过脚尖',ERR_SHALLOW_SQUAT:'幅度不足',ERR_BENT_ARM:'手臂弯曲',ERR_ELEVATED_SHOULDER:'耸肩',ERR_HEAD_TO_SIDE:'头向一侧偏',ERR_ARM_FORWARD:'手臂前摆',ERR_LOW_ABDUCTION:'幅度不足',ERR_TORSO_FORWARD:'躯干前倾',ERR_TORSO_ROTATION:'躯干转动',ERR_ARM_TO_SIDE:'手臂向体侧甩开'};
 const verdicts={likely:'可能',possible:'存疑',clear:'未见'};
 const form=e.form?.review?.checks||[];
 const state=c=>c.status==='scored'?names[c.error]+verdicts[c.verdict]+'（'+c.score+'）':c.status==='warming'?'本人基准建立中':c.status==='view'
   ?names[c.error]+'该机位不可见':c.status==='uncheckedView'?names[c.error]+'机位未确认':c.status==='unseen'?'关节不可见':names[c.error]+'暂无已训练模型';
 // The deviations of each reviewed exercise that become a correction when their model says "可能".
 const REVIEWED={squat:{errors:['ERR_KNEES_INSIDE','ERR_TORSO_TO_SIDE','ERR_LIFTED_HEELS','ERR_KNEES_FORWARD','ERR_SHALLOW_SQUAT'],title:'深蹲偏差复核',corrections:'膝内扣、躯干侧偏、脚跟抬起与幅度不足'},
   lateralRaise:{errors:['ERR_BENT_ARM','ERR_ELEVATED_SHOULDER','ERR_HEAD_TO_SIDE','ERR_ARM_FORWARD','ERR_LOW_ABDUCTION'],title:'抬臂偏差复核',corrections:'手臂弯曲、耸肩、头向一侧偏与幅度不足'}};
 const reviewed=Object.values(REVIEWED).find(t=>t.errors.includes(form[0]?.error));
 if(form.length)items.push((reviewed?.title||'偏差复核')+' · '+[...new Set(form.map(state))].join('，')+(e.form.reference?' · 对照本人此前 '+Number(e.form.reference)+' 次':'')
   +(e.form.viewAngle!=null?' · 机位约 '+Math.abs(e.form.viewAngle).toFixed(0)+'°':'')+'。标"可能"的'+reviewed?.corrections+'计为本次纠错。');
 if(Number.isFinite(e.confirmMs))items.push('复位确认用时 '+e.confirmMs+' ms'+(e.bridgedFrames?' · 短时丢点由预测桥接 '+e.bridgedFrames+' 帧':''));
 const periods=Object.values(e.intervals||{}).flat();
 if(periods.length)items.push('偏差时段 '+periods.slice(0,3).map(([a,b])=>(a/1000).toFixed(1)+'–'+(b/1000).toFixed(1)+' 秒').join('、'));
 return '<div class="vision-evidence">'+items.map(x=>'<div>'+x+'</div>').join('')+'</div>';
}
// Conceptual location guide. Not a measured activation heatmap.
function regions(primary,secondary){
 const marks=[[0,61,17,10,0],[22,53,9,10,0],[25,72,6,12,1],[25,72,6,12,0],[31,96,5,14,0],[12,77,7,16,1],[0,56,16,11,1],[5,95,4,18,1],[0,91,8,17,0],[13,97,4,12,0],[10,119,10,10,1],[19,118,5,11,0],[13,145,8,21,0],[13,145,8,21,1],[4,137,4,13,0],[13,185,6,16,1],[9,116,7,7,0],[0,91,17,17,0],[19,54,6,6,1],[16,77,5,8,0]];
 const body=`<circle cx="0" cy="24" r="13"/><path d="M-7 34L-8 40 -24 45 -31 57 -33 77 -40 110 -33 114 -26 94 -19 71 -16 99 -22 121 -22 151 -19 168 -21 181 -15 206 -20 214 -7 214 -4 173 -1 133 1 133 5 173 7 214 20 214 15 206 21 181 19 168 22 151 22 121 16 99 19 71 26 94 33 114 40 110 33 77 31 57 24 45 8 40 7 34Z"/>`;
 return '<svg class="vision-map" viewBox="0 0 206 242" role="img" aria-label="按动作库标注的参考肌群位置">'+[0,1].map(back=>{
   const draw=marks.map(([x,y,a,b,z],i)=>({x,y,a,b,z,k:REGIONS[i]})).filter(d=>d.z===back&&(primary.has(d.k)||secondary.has(d.k))).sort((a,b)=>Number(primary.has(a.k))-Number(primary.has(b.k)));
   return `<g transform="translate(${back?152:53} 0)" fill="#454e48">${body}${draw.map(({x,y,a,b,k})=>(x?[x,-x]:[0]).map(cx=>`<ellipse cx="${cx}" cy="${y}" rx="${a}" ry="${b}" opacity=".9" fill="${primary.has(k)?'#bdff3a':'#60cbc3'}"><title>${k}</title></ellipse>`).join('')).join('')}<text x="0" y="235" font-size="11" fill="currentColor" text-anchor="middle">${back?'背面':'正面'}</text></g>`;
 }).join('')+'</svg>';
}
// Cross-repetition and cross-day figures, computed only from what the application stored.
// A missing week or a small sample is reported as such; nothing is extrapolated or predicted.
const UNILATERAL=new Set(['lunge','deadbug','mountainClimber','singleCalf','curl','hammerCurl','lowCableCurl','row','lateralRaise','shoulderExtension','wristCurl','wristExtension']);
const judged=r=>!r.manual&&['pass','fail'].includes(r.quality);
const share=(list,keep)=>list.length?list.filter(keep).length/list.length:null;
const shift=(day,days)=>{const [y,m,d]=day.split(/[/-]/).map(Number),t=new Date(y,m-1,d+days,12);return [t.getFullYear(),t.getMonth()+1,t.getDate()].join('-')};
const repsOf=records=>records.flatMap(record=>(record.reps||[]).map(rep=>({rep,record})));
function weekFigures(records){
 const all=repsOf(records),auto=all.filter(x=>judged(x.rep));
 const sides=[0,1].map(side=>auto.filter(x=>x.rep.exercise&&UNILATERAL.has(x.rep.exercise)&&x.rep.evidence?.side===side));
 const mean=list=>{const peaks=list.map(x=>x.rep.evidence?.peak).filter(Number.isFinite);return peaks.length>=3?peaks.reduce((a,b)=>a+b,0)/peaks.length:null};
 const left=mean(sides[0]),right=mean(sides[1]);
 return {
  valid:all.filter(x=>counted(x.rep,x.record)).length,
  form:share(auto,x=>x.rep.quality==='pass'),judged:auto.length,
  shallow:auto.filter(x=>x.rep.quality==='fail'&&/_depth$/.test(x.rep.error_id||'')).length,
  // Distance between the two sides' mean feature peak, relative to their average.
  sideGap:left!==null&&right!==null&&left+right>0?Math.abs(left-right)/((left+right)/2):null,
  auto
 };
}
export function qualityReport(saved,rec,rows){
 const seen=new Set(),real=[];
 for(const record of saved||[])if(['browser','self'].includes(record.source)&&record.date&&!seen.has(record.id)){seen.add(record.id);real.push(record)}
 const thisMonday=monday(rec.date),lastMonday=monday(shift(rec.date,-7));
 const now=weekFigures(real.filter(r=>monday(r.date)===thisMonday)),before=weekFigures(real.filter(r=>monday(r.date)===lastMonday));
 const exercises=[...new Set(rows.map(r=>r.exercise||rec.exercise))];
 const ranking=new Map();
 for(const {rep} of now.auto){
  if(rep.quality!=='fail'&&!rep.warning)continue;
  const key=(rep.error_id||rep.warning)+'/'+rep.exercise;
  let entry=ranking.get(key);
  if(!entry)ranking.set(key,entry={id:rep.error_id||rep.warning,exercise:rep.exercise,name:rep.reason||rep.warning||rep.error_id,guidance:rep.guidance||EX[rep.exercise]?.cue||'',count:0});
  entry.count++;
 }
 const days=new Map(),declines=[];
 for(const record of real.filter(r=>monday(r.date)===thisMonday)){
  for(const exercise of exercises){
   const list=(record.reps||[]).filter(r=>r.exercise===exercise&&judged(r));
   if(!list.length)continue;
   let day=days.get(exercise);
   if(!day)days.set(exercise,day=new Map());
   let slot=day.get(record.date);
   if(!slot)day.set(record.date,slot={pass:0,n:0});
   slot.pass+=list.filter(r=>r.quality==='pass').length;slot.n+=list.length;
   // A set of at least six judged repetitions: compare its first and its second half.
   if(list.length>=6)declines.push(share(list.slice(0,list.length>>1),r=>r.quality==='pass')-share(list.slice(list.length>>1),r=>r.quality==='pass'));
  }
 }
 const top=[...ranking.values()].sort((a,b)=>b.count-a.count);
 // What came after each correction: the next judged repetition of the same training record.
 const after=new Map();
 for(const record of real.filter(r=>monday(r.date)===thisMonday)){
  const list=(record.reps||[]).filter(r=>!r.manual);
  list.slice(0,-1).forEach((rep,i)=>{
   if(!rep.error_id)return;
   const key=rep.error_id+'/'+rep.exercise;
   const entry=after.get(key)??after.set(key,{id:rep.error_id,exercise:rep.exercise,name:rep.reason||rep.error_id,guidance:rep.guidance||EX[rep.exercise]?.cue||'',prompted:0,corrected:0}).get(key);
   entry.prompted++;entry.corrected+=list[i+1].error_id!==rep.error_id;
  });
 }
 const followUps=[...after.values()].sort((a,b)=>b.prompted-a.prompted);
 const stubborn=followUps.find(x=>x.prompted>=3&&x.corrected<x.prompted/2);
 const trend=exercises.map(exercise=>({exercise,days:[...(days.get(exercise)||[])].sort((a,b)=>a[0]<b[0]?-1:1).map(([date,s])=>({date,form:s.n?s.pass/s.n:null,n:s.n}))}));
 const decline=declines.length?declines.reduce((a,b)=>a+b,0)/declines.length:null;
 const suggestions=[];
 if(top[0])suggestions.push('下次训练先解决「'+top[0].name+'」：'+top[0].guidance+(top[0].count>=3?' 本周已出现 '+top[0].count+' 次，建议先用轻负荷做 1–2 组专门纠正。':''));
 if(stubborn)suggestions.splice(top[0]?1:0,0,'「'+stubborn.name+'」提示后纠正率 '+Math.round(100*stubborn.corrected/stubborn.prompted)+'%（'+stubborn.prompted+' 次提示）：'+stubborn.guidance+' 建议先减轻负荷，放慢速度做 1–2 组。');
 if(decline!==null&&decline>=.15)suggestions.push('各组后半段的规范率平均比前半段低 '+Math.round(decline*100)+' 个百分点，建议缩短每组次数或延长组间休息。');
 if(now.sideGap!==null&&now.sideGap>=.1)suggestions.push('左右两侧的动作幅度平均相差 '+(now.sideGap*100).toFixed(1)+'%，建议给较弱的一侧单独加一组。');
 if(!suggestions.length&&now.judged>=8)suggestions.push('本周未记录到重复出现的偏差，可按计划逐步增加重量或次数。');
 if(!suggestions.length)suggestions.push('已判定的动作还少，暂不足以给出个性化建议。');
 return {now,before,top,followUps,trend,decline,suggestions,
  clips:rows.filter(r=>r.quality==='fail'||r.warning).slice(0,5).map(r=>({index:r.completed_index,globalIndex:r.globalIndex,exercise:r.exercise,reason:r.reason||r.warning,start:r.start_ms}))};
}
const percent=v=>v===null||v===undefined?'—':(v*100).toFixed(1)+'%';
const change=(a,b,unit)=>a===null||b===null?'—':b===a?'持平':(b>a?'↑ ':'↓ ')+(unit==='pp'?(Math.abs(b-a)*100).toFixed(1)+' 个百分点':Math.abs(b-a)/Math.abs(a||1)*100).toFixed(1)+(unit==='pp'?'':'%');
export function mountReport(root,rec,rows,saved,selected){
 const plan=rec.plan||[{exercise:rec.exercise}];
 const ids=new Set(rows.map(r=>r.exercise||rec.exercise));
 if(!ids.size)for(const [i,p] of plan.entries())if(selected===null||selected===i)ids.add(p.exercise);
 const primary=new Set([...ids].flatMap(id=>EX[id]?.primary||[]));
 const secondary=new Set([...ids].flatMap(id=>EX[id]?.secondary||[]).filter(k=>!primary.has(k)));
 const predicted=new Set(rows.flatMap(r=>r.participation?.regions?.map(x=>x.region)||[]).filter(x=>REGIONS.includes(x)));
 const simulated=!['browser','self'].includes(rec.source);
 const totals=weekly(saved,rec.date);
 const key='movesight-weekly-goals-v1';
 let goals={};try{goals=JSON.parse(localStorage.getItem(key)||'{}')||{}}catch{}
 const issues=rows.filter(x=>x.warning||x.quality==='fail');
 const reviews=rows.filter(r=>r.evidence?.review?.verdict==='review');
 const assessed=rows.filter(r=>r.evidence?.activity);
 const matched=assessed.filter(r=>r.evidence.activity.aligned);
 const c=issues[0]||reviews[0]||rows.find(r=>r.evidence);
 const modelDetails=!simulated&&(assessed.length||reviews.length)?
   '<div class="vision-model"><b>动作复核</b><span>'+
    (assessed.length?'时序模型复核 '+assessed.length+' 次，其中 '+matched.length+' 次与所选动作一致。':'')+
    (reviews.length?'有 '+reviews.length+' 次下蹲幅度相对近期减小。':'')+
    '复核仅供回看，不改变计数。</span></div>':'';
 const week=monday(rec.date);
 const title=simulated?'示例报告 · 不计入周目标':'训练周 · '+week+' 起';
 const target=(k)=>{
   const n=totals[k].primary,goal=Number(goals[k])||0;
   if(!Object.values(EX).some(x=>x.primary.includes(k)))return `<div class="vision-goal"><b>${k}</b><span>协同 ${totals[k].secondary} 组</span><small>仅统计协同</small></div>`;
   return `<div class="vision-goal"><b>${k}</b><span>主练 ${n} 组 · 协同 ${totals[k].secondary} 组</span><label>目标 <input type="number" min="0" max="99" aria-label="${k}每周主练组数" data-muscle="${k}" value="${goal||''}" placeholder="—"> 组</label><small>${goal?n>=goal?'已完成':'还差 '+(goal-n)+' 组':'自设目标'}</small></div>`;
 };
 const section=document.createElement('section');section.className='panel mt vision-report';
 const quality=qualityReport(saved,rec,rows),q=quality.now,p=quality.before;
 const count=(a,b)=>a===null||b===null?'—':b===a?'持平':(b>a?'↑ ':'↓ ')+Math.abs(b-a).toFixed(0);
 const figure=(name,a,b,delta)=>`<tr><td>${name}</td><td>${a}</td><td>${b}</td><td>${delta}</td></tr>`;
 const declineNote=quality.decline===null?'':'<p class="small-print">每组达到 6 次以上时，比较前半段与后半段：平均'+(quality.decline>=0?'低':'高')+' '+Math.abs(quality.decline*100).toFixed(0)+' 个百分点。</p>';
 const qualityPanel=`<section class="vision-quality">
 <h3>训练质量分析</h3>
 <table class="records vision-quality-table"><thead><tr><th>分析维度</th><th>本周</th><th>上周</th><th>变化</th></tr></thead><tbody>
 ${figure('动作规范率',percent(q.form)+(q.judged?'（'+q.judged+' 次）':''),percent(p.form)+(p.judged?'（'+p.judged+' 次）':''),change(p.form,q.form,'pp'))}
 ${figure('有效训练次数',q.valid,p.valid,count(p.valid,q.valid)==='—'?'—':change(p.valid,q.valid))}
 ${figure('幅度不足次数',q.shallow,p.shallow,count(p.shallow,q.shallow)==='—'?'—':change(p.shallow,q.shallow))}
 ${figure('左右动作差异',percent(q.sideGap),percent(p.sideGap),change(p.sideGap,q.sideGap,'pp'))}
 </tbody></table>
 <div class="vision-quality-grid"><div><b>重复出现的偏差</b>${
   quality.top.length?'<ol>'+quality.top.slice(0,5).map(x=>'<li>'+safe(x.name)+' · '+safe(EX[x.exercise]?.name||x.exercise)+' <span class="muted">'+x.count+' 次</span><br><small>'+safe(x.guidance)+'</small></li>').join('')+'</ol>':'<p class="muted">本周没有记录到未通过的动作。</p>'}</div>
 <div><b>提示后纠正</b>${
   quality.followUps.length?quality.followUps.slice(0,5).map(x=>'<p>'+safe(x.name)+' · '+safe(EX[x.exercise]?.name||x.exercise)+'<br>'+x.corrected+' / '+x.prompted+' 次下一次未再出现 <span class="muted">（'+percent(x.prompted?x.corrected/x.prompted:null)+'）</span></p>').join(''):'<p class="muted">本周还没有带下一次动作的纠错提示。</p>'}
 <p class="small-print">一次纠错提示后，下一次自动判定的动作没有再出现同一偏差，记为纠正。</p></div>
 <div><b>规范率按天变化</b>${
   quality.trend.some(t=>t.days.length)?quality.trend.filter(t=>t.days.length).map(t=>'<p>'+safe(EX[t.exercise]?.name||t.exercise)+'<br>'+t.days.map(d=>safe(d.date.slice(5))+' '+percent(d.form)+' <span class="muted">（'+d.n+' 次）</span>').join(' · ')+'</p>').join(''):'<p class="muted">本周还没有自动判定的记录。</p>'}
 ${declineNote}</div>
 <div><b>下一次训练建议</b><ul>${quality.suggestions.map(x=>'<li>'+safe(x)+'</li>').join('')}</ul></div></div>
 ${quality.clips.length?'<div><b>问题片段</b>'+quality.clips.map(c=>`<div class="list-row"><div><b>第 ${c.index} 次 · ${safe(EX[c.exercise]?.name||c.exercise)} · ${safe(c.reason)}</b><p>${duration(c.start/1000)}</p></div><button class="text-link" data-replay="${c.globalIndex}">回放 ↗</button></div>`).join('')+'</div>':''}
 <p class="small-print">规范率 = 通过 ÷（通过 + 未通过），只统计自动判定的动作，手动记录计入有效次数。左右差异按有左右之分的动作的特征峰值计算，一侧不足 3 次时不显示。以上数字全部来自本机保存的训练记录，不做预测。</p></section>`;
 section.innerHTML=`<div class="panel-title"><h2>肌群训练报告</h2><span>${title}</span></div>
 <div class="vision-grid">${regions(primary,secondary)}<div>
 <p><b class="vision-main">主练</b>　${[...primary].join('、')||'—'}</p>
 <p><b class="vision-assist">协同</b>　${[...secondary].join('、')||'—'}</p>
 <p class="small-print">按动作库的 20 类区域标签标示预期参与部位，无法测量个人肌肉发力。${rows.length?'':'本次暂无动作记录，显示计划部位。'}</p>
 ${predicted.size?'<p>双分支估计的可能参与部位 · '+[...predicted].join('、')+'</p>'+regions(predicted,new Set()):''}
 <div class="vision-targets"></div></div></div>
 ${modelDetails}
 ${qualityPanel}
 <p class="small-print">${simulated?'此处展示示例动作，开始真实训练后可设定每周主练组数。':'每周一重置统计，主练和协同分别累计。只统计本机已完成组，包含手动记录，不含模拟、跳过或未完成组。'}</p>
 ${c?`<div class="vision-focus"><div><b>${issues.length?'建议复盘':'本次动作'} · 第 ${Number(c.completed_index)} 次　${EX[c.exercise||rec.exercise].name}</b>${c.guidance?'<p>'+safe(c.warning==='coordination'?'协同复看':c.warning?'节奏偏快':c.reason)+' · '+safe(c.guidance)+'</p>':''}${c.evidence?evidenceText(c.evidence):''}</div><button class="btn outline" data-replay="${c.globalIndex}">逐次回放 ↗</button></div>`:''}`;
 const update=()=>{
   if(simulated)return;
   const list=[...new Set([...primary,...secondary,...REGIONS.filter(k=>goals[k]>0)])];
   const gaps=list.filter(k=>goals[k]>totals[k].primary);
   const next=gaps.sort((a,b)=>(goals[b]-totals[b].primary)-(goals[a]-totals[a].primary))[0];
   const options=next?Object.values(EX).filter(x=>x.primary.includes(next)).slice(0,2).map(x=>x.name):[];
   let advice='';
   if(next)advice='<p>周目标进度 · '+next+'还差 '+(goals[next]-totals[next].primary)+' 组。'+(options.length?'计划动作可选'+options.join('、')+'。':'当前库中该部位仅标为协同，请单独查看协同组数。')+'</p>';
   section.querySelector('.vision-targets').innerHTML=list.map(target).join('')+advice;
 };
 update();
 section.onchange=e=>{
   const k=e.target.dataset.muscle;
   if(!REGIONS.includes(k))return;
   goals[k]=Math.max(0,Math.min(99,Math.floor(+e.target.value||0)));
   localStorage.setItem(key,JSON.stringify(goals));update();
 };
 if(rec.source==='browser'){
   const test=exportMetrics(rec);
   const screen=test.events.map(e=>e.display_ms).filter(Number.isFinite), sound=test.events.map(e=>e.prompt?.start_ms).filter(Number.isFinite);
   const stats=arr=>arr.length?p95(arr)+' ms（'+arr.length+' 次）':'暂无样本';
   section.insertAdjacentHTML('beforeend',`<details class="vision-measure"><summary>本次自动检测 · 评测记录</summary><p>判定显示 P95　${stats(screen)}　　纠错语音 P95　${stats(sound)}</p>
   <p class="small-print">显示延迟从判定帧开始推理计至渲染回调，语音从请求计至播放器开始播放。两项均为软件测量。有效计数、误判率、纠正率和光流增益需要人工标注。</p>
   <button class="btn outline" data-eval>导出评测数据</button> <span class="small-print">包含动作、时间、提示和阶段，不包含视频与骨架。</span></details>`);
   const btn=section.querySelector('[data-eval]');
   btn.onclick=()=>{
     const a=document.createElement('a');
     a.href=URL.createObjectURL(new Blob([JSON.stringify(test,null,2)],{type:'application/json'}));
     a.download='MoveSight-eval-'+rec.id+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),30000);
   };
 }
 root.querySelector('.result-board')?.after(section);
}
