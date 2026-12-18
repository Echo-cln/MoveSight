// A recording belongs to ONE participant and split. A missing annotation is not a negative.
const average=a=>a.length?a.reduce((s,v)=>s+v,0)/a.length:null;
export function p95(a){
 const x=a.filter(Number.isFinite).sort((a,b)=>a-b);
 return x.length?x[Math.ceil(.95*x.length)-1]:null;
}
function match(x,y,windowMs){
 // Earliest-deadline greedy matching maximizes event matches at fixed tolerance.
 const a=[...x].sort((a,b)=>a-b),b=[...y].sort((a,b)=>a-b);
 let i=0,j=0,n=0;
 while(i<a.length&&j<b.length){
  if(a[i]+windowMs<b[j])i++;
  else if(b[j]+windowMs<a[i])j++;
  else {n++;i++;j++}
 }
 return n;
}
export function evaluate(files,tolerance=500){
 const owners=new Map(),errors={},display=[],voice=[],corrections=[],flow=[];
 let tp=0,fp=0,fn=0,complete=0,unassessed=0,judged=0;
 if(!Number.isFinite(tolerance)||tolerance<0)throw Error('无效时间窗');
 const seen=new Set();
 for(const f of files){
   if(!f.id||seen.has(f.id))throw Error('请勿重复导入同一份训练记录');
   seen.add(f.id);
   if(!f.participant||!['calibration','test'].includes(f.split))throw Error('请填写匿名参与者编号和数据分组');
   if(owners.has(f.participant)&&owners.get(f.participant)!==f.split)throw Error('同一参与者不能同时用于标定和评测');
   owners.set(f.participant,f.split);
   if(f.split!=='test')continue;
   const rows=f.events;
   display.push(...rows.map(r=>r.display_ms));voice.push(...rows.map(r=>r.prompt?.start_ms));
   if(f.labelsComplete){
    complete++;
    if(!Array.isArray(f.truth)||f.truth.some(r=>!r.exercise||!r.set_id||!Number.isFinite(r.end_ms)||!['pass','fail','unclear'].includes(r.quality)))throw Error('请核对人工事件、时间与质量标签');
    const keys=new Set([...rows,...f.truth].filter(r=>r.exercise!=='forearmPlank').map(r=>r.exercise+'/'+r.set_id));
    for(const key of keys){
      const within=r=>r.exercise+'/'+r.set_id===key;
      const actual=f.truth.filter(within).filter(r=>r.quality==='pass').map(r=>r.end_ms);
      const guess=rows.filter(within).filter(r=>r.quality==='pass').map(r=>r.end_ms);
      const n=match(actual,guess,tolerance);
      tp+=n;fp+=guess.length-n;fn+=actual.length-n;
      const available=rows.filter(within);
      for(const truth of f.truth.filter(within).filter(r=>r.quality!=='unclear')){
        const delta=r=>Math.abs(r.end_ms-truth.end_ms);
        available.sort((a,b)=>delta(a)-delta(b));
        if(!available.length||delta(available[0])>tolerance){unassessed++;continue}
        const r=available.shift();
        if(!['pass','fail'].includes(r.quality)){unassessed++;continue}
        judged++;
        const group=errors[r.exercise]??={pass:[],fail:[]};
        group[truth.quality].push(Number(r.quality!==truth.quality));
        if(!r.prompt?.cue||!Number.isFinite(r.prompt.start_ms)||!truth.issues?.includes(r.prompt.cue))continue;
        const next=f.truth.filter(within).filter(t=>t.end_ms>truth.end_ms&&t.quality!=='unclear'&&Array.isArray(t.issues)).sort((a,b)=>a.end_ms-b.end_ms)[0];
        if(next)corrections.push(Number(!next.issues.includes(r.prompt.cue)));
      }
    }
   }
   for(const p of f.lowConfidence||[]){
     if(!['去程','回程','静止'].includes(p.truth))continue;
     flow.push(Number(p.on===p.truth)-Number(p.off===p.truth));
   }
 }
 const balanced=Object.values(errors).filter(g=>g.pass.length&&g.fail.length).map(g=>(average(g.pass)+average(g.fail))/2);
 return {tolerance_ms:tolerance,labeledSessions:complete,tp,fp,fn,f1:2*tp+fp+fn?2*tp/(2*tp+fp+fn):null,
 balancedError:average(balanced),balancedExercises:balanced.length,judged,unassessed,
 decisionP95ms:p95(display),displayN:display.filter(Number.isFinite).length,
 voiceP95ms:p95(voice),voiceN:voice.filter(Number.isFinite).length,
 correctionRate:average(corrections),correctionN:corrections.length,
 flowGainPP:flow.length?average(flow)*100:null,flowN:flow.length};
}
export function exportMetrics(rec){
 // A repeated issue is spoken as its specific tip; evaluation counts it as the issue itself.
 const prompt=p=>p?.cue?{...p,cue:p.cue.replace(/_repeat$/,'')}:p;
 return {id:rec.id,participant:'',split:'test',labelsComplete:false,truth:[],
  events:rec.reps.filter(r=>!r.manual).map(({exercise,set_id,start_ms,end_ms,quality,error_id,warning,display_ms,prompt:p,engine,view,evidence,correction})=>
    ({exercise,set_id,start_ms,end_ms,quality,error_id,warning,display_ms,prompt:prompt(p),engine,view,
      peak:evidence?.peak,metric:evidence?.metric,ncc:evidence?.trend?.ncc,turn_ms:evidence?.turnMs,
      // The raise by the wrist's rise: how far the wrist rose on the way from hanging to level
      // with the shoulder, and whether the return was seen or closed on the last reading.
      wrist_rise:evidence?.wristRise,wrist_angle:evidence?.wristAngle,
      wrist_travel:evidence?.wristTravel,travel_goal:evidence?.travelGoal,return_seen:evidence?.returnSeen,
      // The shoulder extension by the wrist's rise from its hanging level, in torso lengths, and
      // how far sideways of that level the wrist was at the top.
      wrist_back:evidence?.wristBack,back_goal:evidence?.backGoal,reach:evidence?.reach,
      // Added in 0.17: return confirmation, predicted frames, viewing angle, hip drop and the
      // deviation review with the geometry it was scored on (the squat's and the raise's).
      confirm_ms:evidence?.confirmMs,bridged_frames:evidence?.bridgedFrames,view_angle:evidence?.viewAngle,hip_drop:evidence?.hipDrop,
      form:evidence?.form?Object.fromEntries(['valgus','kneeMedial','kneeSpan','sideLean','shoulderTilt','hipTilt','lateralShift','heelRaise','kneeAhead','drop',
        'straight','elbowOut','shoulderUp','earNear','lineUp','armForward','earTilt','noseShift','headSide','swing','reference','viewAngle','review']
        .filter(k=>evidence.form[k]!==undefined).map(k=>[k,evidence.form[k]])):undefined,
      // Added in 0.18: what the shoulder extension's deviation rules read on the repetition.
      ext:evidence?.extension,
      correction})),
  lowConfidence:rec.lowConfidence||[]};
}
