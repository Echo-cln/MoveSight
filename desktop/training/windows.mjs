import {poseVector,summarize} from '../web/js/temporal-features.mjs';
import {createInterface} from 'node:readline';
import {EX,REGIONS} from '../web/js/library.mjs';
import fs from 'node:fs';
const names=['squat','pushup','press','lunge','row','situp','overheadTricepsExtension','curl','lateralRaise','jumpingJack'];
const map=names.map(k=>k==='situp'?['腹直肌','髋屈肌群','腹斜肌']:[...EX[k].primary,...EX[k].secondary]);
fs.writeFileSync(process.argv[2],JSON.stringify({names,map,regions:REGIONS}));
const rl=createInterface({input:process.stdin});
for await (const line of rl){
 const [workout,label,set,frames]=JSON.parse(line);
 const vec=frames.map(row=>poseVector(Array.from({length:12},(_,i)=>row.slice(i*2,i*2+2))));
 for(let i=0;i<=vec.length-20;i+=10){
   const v=vec.slice(i,i+20).filter(Boolean);
   if(v.length>=14)process.stdout.write(JSON.stringify([workout,label,set,summarize(v)])+'\n');
 }
}
