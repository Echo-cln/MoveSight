// Compare shipped weights, the renderer, and the precomputed split metrics.
import {inferVector} from '../web/js/temporal.mjs';
import {depthScore} from '../web/js/depth.mjs';
import weights from '../web/js/learned/depth-weights.mjs';
import {createReadStream,readFileSync} from 'node:fs';
import {createInterface} from 'node:readline';
import {join} from 'node:path';
import assert from 'node:assert/strict';
const path=n=>join(process.argv[2],n);
const read=n=>JSON.parse(readFileSync(path(n),'utf8'));
const lines=n=>createInterface({input:createReadStream(path(n))});
const activity=read('activity-summary.json'),depth=read('depth-summary.json');
const groups=Object.keys(activity.splits);
const counts=Object.fromEntries(groups.map(k=>[k,Array.from({length:10},()=>Array(10).fill(0))]));
const predictions=[],labels=[];
for(const file of ['vectors.jsonl','transfer.jsonl']){
 for await(const s of lines(file)){
  const [subject,y,,vec]=JSON.parse(s);
  const part=groups.filter(k=>activity.splits[k].includes(subject));
  assert.equal(part.length,1);
  const p=activity.labels.indexOf(inferVector(vec).family);
  assert.ok(p>=0);
  counts[part[0]][y][p]++;
  if(part[0]==='unseen'){predictions.push(p);labels.push(y)}
 }
}
for(const k of groups){
 if(k==='squatTransfer')assert.deepEqual(counts[k][0],activity[k].predicted);
 else assert.deepEqual(counts[k],activity[k].confusion);
}
let seed=42;
for(let i=labels.length-1;i>0;i--){
 seed=(Math.imul(seed,1664525)+1013904223)>>>0;
 const j=seed%(i+1);
 [labels[i],labels[j]]=[labels[j],labels[i]];
}
console.log('All window predictions agree with exported matrices. Shuffled label control:',
 predictions.filter((p,i)=>p===labels[i]).length,'/',labels.length);
const table={1:[0,0,0,0],3:[0,0,0,0]};
for await(const s of lines('depth.jsonl')){
 const [subject,cam,,y,v]=JSON.parse(s);
 if(subject<2||!v)continue;
 const p=depthScore(v)>=weights.threshold;
 table[cam][p?(y?0:1):(y?2:3)]++;
}
for(const cam of [1,3]){
 const {tp,fp,fn,tn}=depth['cam'+cam];
 assert.deepEqual(table[cam],[tp,fp,fn,tn]);
}
console.log('Depth predictions match both held-out cameras',table);
