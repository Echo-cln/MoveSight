import {readFileSync} from 'node:fs';
import {EX} from '../web/js/library.mjs';
export function fit(files){
 const cohorts=new Map(),suggestions={},stats={};
 for(const f of files){
   if(f.split!=='calibration'||!f.labelsComplete||!f.participant||!Array.isArray(f.truth))throw Error('仅接受已复核的标定集，禁止导入测试集');
   const used=new Set();
   for(const t of f.truth){
     if(!['pass','fail'].includes(t.range)||!EX[t.exercise]||t.exercise==='forearmPlank')continue;
     const delta=r=>Math.abs(r.end_ms-t.end_ms);
     const r=f.events.filter(r=>r.exercise===t.exercise&&r.set_id===t.set_id&&Number.isFinite(r.peak)&&!used.has(r)).sort((a,b)=>delta(a)-delta(b))[0];
     if(!r||delta(r)>500||!r.metric||!r.view)continue;
     used.add(r);
     const key=[r.exercise,r.metric,r.view].join('/');
     const cohort=cohorts.get(key)||[];
     cohort.push([r.peak,t.range==='pass',f.participant]);cohorts.set(key,cohort);
   }
 }
 for(const [key,rows] of cohorts){
   const p=rows.filter(r=>r[1]),n=rows.filter(r=>!r[1]),participants=new Set(rows.map(r=>r[2])).size;
   stats[key]={positive:p.length,negative:n.length,participants};
   if(p.length<5||n.length<5||participants<2)continue;
   const values=[...new Set(rows.map(r=>r[0]))].sort((a,b)=>a-b);
   let best=.5,chosen;
   for(let i=1;i<values.length;i++){
     const cut=(values[i-1]+values[i])/2;
     const err=.5*(p.filter(([v])=>v<cut).length/p.length+n.filter(([v])=>v>=cut).length/n.length);
     if(err<best){best=err;chosen=cut}
   }
   if(chosen!==undefined){suggestions[key]=+chosen.toFixed(5);stats[key].calibrationError=best}
 }
 return {suggestions,stats};
}
if(process.argv[1]?.endsWith('calibrate.mjs')){
 if(process.argv.length<3)throw Error('请传入已复核的标定集 JSON');
 const result=fit(process.argv.slice(2).map(f=>JSON.parse(readFileSync(f,'utf8').replace(/^\uFEFF/,''))));
 console.log(JSON.stringify(result,null,2));
}
