import {REGIONS} from './library.mjs';
// Integration boundary for an independently trained local dual-branch estimator.
// Region names must be explicitly mapped into the product's vocabulary.
export function fuseRegions({video,skeleton,cutoffs}){
 const valid=obj=>obj&&Object.keys(obj).length===REGIONS.length&&REGIONS.every(k=>Number.isFinite(obj[k]));
 if(!valid(video)||!valid(skeleton)||!valid(cutoffs))throw Error('两路输出、阈值与肌群字典不一致');
 const scores=REGIONS.map(region=>{
   const score=(video[region]+skeleton[region])/2;
   return {region,score,present:score>cutoffs[region]};
 });
 return scores.filter(s=>s.present).sort((a,b)=>b.score-a.score);
}
export async function estimateParticipation(model,record,rep,loadSegment){
 if(!model?.predict||!model?.id||!rep.trace?.length||rep.manual||record.source!=='browser')return null;
 const segment=record.recording?.segments?.find(s=>s.start_ms<=rep.start_ms&&s.end_ms>=rep.end_ms);
 if(!segment)return null;
 const blob=await loadSegment(record.id,segment);
 if(!blob?.size)return null;
 const input={video:blob,start:rep.start_ms-segment.start_ms,end:rep.end_ms-segment.start_ms,
  joints:rep.trace.map(([time,aspect,data])=>({time:time-segment.start_ms,aspect:aspect/1000,
    points:Array.from({length:33},(_,i)=>data[2*i]===' '?null:[(data.charCodeAt(2*i)-256)/127,(data.charCodeAt(2*i+1)-256)/127])}))};
 const output=await model.predict(input);
 return {model:model.id,regions:fuseRegions({...output,cutoffs:model.cutoffs})};
}
// No licensed trained weights are bundled. Never substitute library tags for the two predictions.
export const localEstimator=null;
