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
const api={reviewInsights};if(typeof module!=='undefined')module.exports=api;else root.MoveSightReview=api;
})(typeof window!=='undefined'?window:globalThis);
