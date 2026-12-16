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
 const items=[(e.metric==='world_flexion'?'膝屈曲峰值':deg?'角度特征峰值':'归一化特征峰值')+' '+fmt(e.peak)+' / 目标 '+fmt(e.target)];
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
 section.innerHTML=`<div class="panel-title"><h2>肌群训练报告</h2><span>${title}</span></div>
 <div class="vision-grid">${regions(primary,secondary)}<div>
 <p><b class="vision-main">主练</b>　${[...primary].join('、')||'—'}</p>
 <p><b class="vision-assist">协同</b>　${[...secondary].join('、')||'—'}</p>
 <p class="small-print">按动作库的 20 类区域标签标示预期参与部位，无法测量个人肌肉发力。${rows.length?'':'本次暂无动作记录，显示计划部位。'}</p>
 ${predicted.size?'<p>双分支估计的可能参与部位 · '+[...predicted].join('、')+'</p>'+regions(predicted,new Set()):''}
 <div class="vision-targets"></div></div></div>
 ${modelDetails}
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
