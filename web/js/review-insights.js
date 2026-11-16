(function(root){
function reviewInsights(record){
 const groups=new Map();
 for(const rep of record.reps||[]){
  for(const c of rep.checks||[]){
   const k=rep.exercise+'|'+c.check_id;
   const row=groups.get(k)||{exercise:rep.exercise,check_id:c.check_id,pass:0,fail:0,unknown:0,transitions:[]};
   row[['pass','fail'].includes(c.verdict)?c.verdict:'unknown']++;
   groups.set(k,row);
  }
 }
 const ordered=(record.attempts||[]).filter(a=>a.status==='completed').sort((a,b)=>a.start_ms-b.start_ms);
 for(let i=0;i+1<ordered.length;i++){
  const a=ordered[i],b=ordered[i+1];
  if(a.meta.set_id!==b.meta.set_id||a.meta.context_rev!==b.meta.context_rev||a.exercise_id!==b.exercise_id)continue;
  if(a.end_ms>b.start_ms||b.attempt_index!==a.attempt_index+1)continue;
  const qa=a.quality_event,qb=b.quality_event;if(!qa||!qb||qa.stage!=='final'||qb.stage!=='final')continue;
  for(const c of qa.checks||[]){
   const next=qb.checks?.find(x=>x.check_id===c.check_id);if(c.verdict!=='fail'||!next||!['pass','fail'].includes(next.verdict))continue;
   const row=groups.get(a.exercise_id+'|'+c.check_id);if(!row)continue;
   const feedback=(record.feedback_events||[]).filter(e=>e.rep_id===a.rep_id&&e.source_event_ids?.includes(qa.meta.event_id)&&e.dedupe_key===a.meta.set_id+':'+c.check_id);
   const receipts=feedback.flatMap(e=>(record.feedback_acks||[]).filter(k=>k.feedback_id===e.feedback_id&&['displayed','completed'].includes(k.status)));const delivered=receipts.length>0;
   const before=Number.isSafeInteger(b.start_emitted_mono_ns)&&receipts.some(k=>Number.isSafeInteger(k.delivered_mono_ns)&&k.delivered_mono_ns<=b.start_emitted_mono_ns);
   row.transitions.push({before:a.rep_id,after:b.rep_id,verdict:next.verdict,feedbackRequested:feedback.length>0,deliveryRecorded:delivered,deliveryBeforeNext:before});
  }
 }
 return [...groups.values()].sort((a,b)=>b.fail-a.fail||a.check_id.localeCompare(b.check_id));
}
// Cross-session comparison deliberately uses exact recorded rule/motion settings,
// input kind, confirmed side and assessment profile. Unknown remains in coverage.
function canonical(value){
 if(Array.isArray(value))return '['+value.map(canonical).join(',')+']';
 if(value&&typeof value==='object')return '{'+Object.keys(value).sort().map(k=>JSON.stringify(k)+':'+canonical(value[k])).join(',')+'}';
 return JSON.stringify(value);
}
function compareScope(record){
 const c=record.configuration?.coaching,m=record.configuration?.motion;
 if(record.source!=='live'||record.synthetic||!['completed','stopped','ended'].includes(record.status)||!c?.rules||!c?.engine||!c?.config_version||!m||!['camera','video'].includes(record.input_kind))return null;
 return canonical({rules:c.rules,engine:c.engine,version:c.config_version,motion:m,input:record.input_kind});
}
function attemptChecks(record,planIndex=null){
 const groups=new Map();
 for(const a of record.attempts||[]){
  const match=/^set-(\d+)-\d+$/.exec(a.meta?.set_id||'');
  if(!match||a.status!=='completed'||a.quality_event?.stage!=='final')continue;
  const index=Number(match[1]),plan=record.plan?.[index],q=a.quality_event;
  if((planIndex!==null&&index!==planIndex)||!plan||plan.exercise!==a.exercise_id||!['left_side','right_side'].includes(plan.view)||!q.assessment_profile_id)continue;
  for(const check of q.checks||[]){
   if(!['pass','fail','unknown'].includes(check.verdict))continue;
   const key=canonical([a.exercise_id,check.check_id,plan.view,q.assessment_profile_id]);
   const row=groups.get(key)||{exercise:a.exercise_id,check_id:check.check_id,view:plan.view,profile:q.assessment_profile_id,pass:0,fail:0,unknown:0,representative:null};
   row[check.verdict]++;
   if(check.verdict==='fail'){
    const rank={high:3,medium:2,low:1}[check.severity]||0;
    if(!row.representative||rank>row.representative.rank||rank===row.representative.rank&&a.start_ms<row.representative.start_ms)
     row.representative={rep_id:a.rep_id,start_ms:a.start_ms,end_ms:a.end_ms,rank};
   }
   groups.set(key,row);
  }
 }
 return groups;
}
function historyTrends(record,records,planIndex=null){
 const scope=compareScope(record);if(!scope)return [];
 const current=attemptChecks(record,planIndex);
 const when=Date.parse(record.created_at);if(!Number.isFinite(when))return [];
 const seen=new Set([record.id]);const history=[];
 for(const prior of [...(records||[])].sort((a,b)=>Date.parse(b.created_at)-Date.parse(a.created_at))){
  const time=Date.parse(prior.created_at);
  if(!prior.id||seen.has(prior.id)||!Number.isFinite(time)||time>=when||compareScope(prior)!==scope)continue;
  seen.add(prior.id);history.push({record:prior,checks:attemptChecks(prior)});
 }
 const entry=(r,c)=>({id:r.id,date:r.date,created_at:r.created_at,pass:c.pass,fail:c.fail,unknown:c.unknown});
 return [...current].map(([key,row])=>({...row,sessions:[...history.filter(h=>h.checks.has(key)).slice(0,4).reverse().map(h=>entry(h.record,h.checks.get(key))),entry(record,row)]}))
  .sort((a,b)=>b.fail-a.fail||a.check_id.localeCompare(b.check_id)||a.view.localeCompare(b.view));
}
const api={reviewInsights,historyTrends};if(typeof module!=='undefined')module.exports=api;else root.MoveSightReview=api;
})(typeof window!=='undefined'?window:globalThis);
