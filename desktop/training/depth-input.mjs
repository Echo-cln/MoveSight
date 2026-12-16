import {createInterface} from 'node:readline';
import {depthSample,depthVector,relativeDepth} from '../web/js/depth-features.mjs';
let prev=null,history=[];
for await(const s of createInterface({input:process.stdin})){
 const [pid,cam,id,label,frames]=JSON.parse(s);
 const samples=frames.map(row=>{
  const points=[];
  [11,12,23,24,25,26,27,28].forEach((j,i)=>{
   const [x,y,z,visibility]=row[i];
   points[j]={x,y,visibility};
  });
  return depthSample(points);
 });
 if(prev!==pid*10+cam){prev=pid*10+cam;history=[]}
 const vec=depthVector(samples);
 console.log(JSON.stringify([pid,cam,id,label,relativeDepth(vec,history)]));
 if(vec){history.push(vec);if(history.length>10)history.shift()}
}
