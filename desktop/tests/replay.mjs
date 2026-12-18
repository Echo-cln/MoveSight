// Replays recorded landmark frames through the desktop counter and compares the result with
// human annotations. It measures count recall and precision, the delay between the annotated
// end of a repetition and the system's confirmation, and the depth verdicts. No video is used,
// so this never measures the pose model itself, voice, or display latency.
//
// node tests/replay.mjs <dir | file.ndjson> [--variants base,dynamic] [--exercise squat]
//                      [--view side|front|oblique] [--world auto|z|none] [--json out.json]
//                      [--dump details.json] [--set worldBelow=40,kalman=false]
//                      [--hasWorld] [--filter Petra|Vasil] [--tolerance 2200] [--weights form-weights.mjs]
import {readFileSync,readdirSync,writeFileSync} from 'node:fs';
import {join,resolve} from 'node:path';
import {fileURLToPath,pathToFileURL} from 'node:url';
import {PoseCoach,coachDefaults,releaseOptions} from '../web/js/pose-coach.mjs';

export const VARIANTS={
  base:{},
  release:releaseOptions,
  oneEuro:{metricFilter:'oneEuro'},
  smooth:{smooth:true},
  smoothEuro:{smooth:true,metricFilter:'oneEuro'},
  kalman:{kalman:true},
  dynamic:{returnMode:'dynamic'},
  dynamicFull:{returnMode:'dynamic',incompleteReturn:true},
  autoView:{autoView:true,worldBelow:55},
  rebase:{rebase:true},
  v017:{smooth:true,kalman:true,metricFilter:'oneEuro',returnMode:'dynamic',incompleteReturn:true,autoView:true,worldBelow:55,rebase:true},
  drop:{squatSignal:'drop'},
  dropSmooth:{squatSignal:'drop',smooth:true},
  dropKalman:{squatSignal:'drop',kalman:true},
  dropEuro:{squatSignal:'drop',metricFilter:'oneEuro'},
  dropRebase:{squatSignal:'drop',rebase:true},
  dropRemind:{squatSignal:'drop',incompleteReturn:true},
  dropDynamic:{squatSignal:'drop',returnMode:'dynamic'},
  dropDynamicFull:{squatSignal:'drop',returnMode:'dynamic',incompleteReturn:true,rebase:true},
  dropFull:{squatSignal:'drop',smooth:true,kalman:true,metricFilter:'oneEuro',returnMode:'dynamic',incompleteReturn:true,rebase:true},
  // The lateral raise by the rise of the wrist, where the projected arm angle is the default.
  rise:{armSignal:'rise'},
  riseDynamic:{armSignal:'rise',returnMode:'dynamic'}
};
// The deviation of each exercise that its depth rule judges.
export const DEPTH_ERROR={squat:'ERR_SHALLOW_SQUAT',lateralRaise:'ERR_LOW_ABDUCTION'};
// "worldBelow=40,kalman=false": a number, a boolean or a word, applied to every variant.
export function overrides(text){
  const out={};
  for(const item of String(text||'').split(',').filter(Boolean)){
    const at=item.indexOf('=');
    if(at<0)throw Error('--set 需要 key=value：'+item);
    const key=item.slice(0,at).trim(),raw=item.slice(at+1).trim();
    out[key]=raw==='true'?true:raw==='false'?false:raw!==''&&Number.isFinite(+raw)?+raw:raw;
  }
  return out;
}

// worldMode 'auto' passes the recorded world landmarks through, 'none' ignores them, 'z'
// synthesises them from the normalised-landmark depth when the recording has none. The last is
// an approximation and is never what the application sees from MediaPipe.
export function framesOf(file,worldMode='auto'){
  const lines=readFileSync(file,'utf8').split('\n').filter(Boolean),header=JSON.parse(lines[0]);
  const aspect=header.aspect;
  const frames=lines.slice(1).map(line=>{
    const raw=JSON.parse(line),f={at:raw.at,aspect};
    if(raw.points){
      f.points=raw.points.map(p=>p?{x:p[0],y:p[1],visibility:p[2],z:p[3]}:undefined);
      if(raw.world&&worldMode!=='none')f.world=raw.world.map(p=>p?{x:p[0],y:p[1],z:p[2],visibility:p[3]}:undefined);
      else if(worldMode==='z'){
        // Normalized-landmark depth scaled like x: an isotropic camera-space approximation.
        const hips=[f.points[23],f.points[24]].filter(Boolean);
        if(hips.length===2){
          const c=hips.reduce((s,p)=>[s[0]+p.x/2,s[1]+p.y/2,s[2]+p.z/2],[0,0,0]);
          f.world=f.points.map(p=>p?{x:(p.x-c[0])*aspect,y:p.y-c[1],z:(p.z-c[2])*aspect,visibility:p.visibility}:undefined);
        }
      }
    }
    return f;
  });
  return {header,frames};
}

export function replay(frames,options,{exercise='squat',view='side',engine='mediapipe',edit=null}={}){
  const coach=new PoseCoach(exercise,view,engine,10,{...coachDefaults,...options});
  const found=[],incomplete=[];
  let low=0;
  const states=[];
  for(const f of frames){
    edit?.(f,coach);
    const state=coach.update(f);
    states.push({at:f.at,phase:state.phase,cue:state.cue,low:!!state.low,incomplete:!!state.incomplete,discarded:state.discarded||null});
    if(state.rep)found.push(state.rep);
    else if(state.incomplete)incomplete.push({at:f.at,cue:state.cue});
    if(state.low)low++;
  }
  return {found,incomplete,low,states};
}

// A confirmation belongs to the annotated repetition inside which it falls: it may not start
// before that repetition, nor end after it by more than `tolerance`. Each annotation is used at
// most once. The delay counts from the return to standing that the export located from the hip
// height (return_ms), because the annotated end follows the return by about half a second; it
// counts from the annotated end when no return was located.
// The cycle of the shoulder extension opens when the wrist leaves its hanging level, and the
// wrist often moves first (the grip adjusted, the dumbbell shifted) a second before the
// repetition itself begins: there a counted cycle may begin earlier (START_TOLERANCE).
export const START_TOLERANCE={shoulderExtension:1500};
export function match(truth,found,tolerance=2200,start=600){
  const used=new Set(),pairs=[];
  for(const rep of found){
    let best=null;
    truth.forEach((t,i)=>{
      if(used.has(i))return;
      const delay=rep.end-(t.return_ms??t.last_ms);
      if(rep.end<t.first_ms-350||rep.end>t.last_ms+tolerance||rep.start<t.first_ms-start)return;
      if(!best||Math.abs(delay)<Math.abs(best.delay))best={i,delay};
    });
    if(best){used.add(best.i);pairs.push({truth:truth[best.i],rep,delay:best.delay})}
  }
  return {pairs,used};
}

function confusion(pairs,label,predicted){
  let tp=0,fp=0,fn=0,tn=0;
  for(const {truth,rep} of pairs){
    const actual=label(truth),guess=predicted(rep);
    if(actual&&guess)tp++;else if(!actual&&guess)fp++;else if(actual&&!guess)fn++;else tn++;
  }
  return {tp,fp,fn,tn};
}

const percentile=(a,q)=>{const x=[...a].sort((m,n)=>m-n);return x.length?x[Math.min(x.length-1,Math.ceil(q*x.length)-1)]:null};
const median=a=>{const x=[...a].sort((m,n)=>m-n);return x.length?(x[(x.length-1)>>1]+x[x.length>>1])/2:null};
// Viewing-angle bands in degrees from frontal: the tolerance of each rule depends on them.
export const BANDS=[[80,'80-91'],[70,'70-80'],[45,'45-70'],[20,'20-45'],[0,'0-20']];
const bandOf=(map,angle)=>{const key=BANDS.find(([low])=>Math.abs(angle)>=low)[1];let b=map.get(key);if(!b)map.set(key,b={n:0,matched:0,delays:[]});return b};

async function main(){
  const args=process.argv.slice(2),flags={};
  const paths=[];
  for(let i=0;i<args.length;i++)if(args[i].startsWith('--'))flags[args[i].slice(2)]=args[i+1]?.startsWith('--')?true:(args[++i]??true);else paths.push(args[i]);
  if(!paths.length)throw Error('请传入导出的 ndjson 文件或所在目录');
  const names=(flags.variants||'base').split(','),extra=overrides(flags.set);
  // --weights: deviation models other than the shipped ones, e.g. fitted without the person recorded.
  if(flags.weights)extra.formWeights=(await import(pathToFileURL(resolve(flags.weights)).href)).default;
  for(const n of names)if(!VARIANTS[n])throw Error('未知配置 '+n);
  const exercise=flags.exercise||'squat',view=flags.view||'side',worldMode=flags.world||'auto';
  const tolerance=Number(flags.tolerance||2200);
  const files=paths[0].endsWith('.ndjson')?paths:readdirSync(paths[0]).filter(n=>n.endsWith('.ndjson')).map(n=>join(paths[0],n));
  // Every detection with its annotations, for offline analysis (training/replay_analysis.py).
  const dump=[];
  const results=[];
  let loaded=files.map(file=>framesOf(file,worldMode));
  // --hasWorld: only the recordings that carry true world landmarks, for a faithful 0.16 baseline.
  if(flags.hasWorld)loaded=loaded.filter(({header})=>header.world==='world_landmarks');
  if(flags.filter)loaded=loaded.filter(({header})=>new RegExp(flags.filter).test(header.person+'_cam'+header.camera));
  if(!loaded.length)throw Error('没有符合条件的录像');
  for(const name of names){
    const options={...coachDefaults,...VARIANTS[name],...extra},tally={truth:0,found:0,matched:0,incomplete:0,low:0},delays=[],depth={tp:0,fp:0,fn:0,tn:0},any={tp:0,fp:0,fn:0,tn:0};
    const bands=new Map();
    const add=(target,c)=>{for(const k in target)target[k]+=c[k]};
    for(const {header,frames} of loaded){
      const {found,incomplete,low,states}=replay(frames,options,{exercise,view}),{pairs}=match(header.truth,found,tolerance,START_TOLERANCE[exercise]);
      tally.truth+=header.truth.length;tally.found+=found.length;tally.matched+=pairs.length;tally.incomplete+=incomplete.length;tally.low+=low;
      if(flags.dump)dump.push({variant:name,header,found:found.map(r=>({start:r.start,end:r.end,amplitude:r.amplitude,quality:r.quality,error:r.error||null,warning:r.warning||null,peak:r.evidence.peak,range:r.evidence.range,validFrames:r.evidence.validFrames,missing:r.evidence.missingFrames,bridged:r.evidence.bridgedFrames,confirmMs:r.evidence.confirmMs,viewAngle:r.evidence.viewAngle,hipDrop:r.evidence.hipDrop,issues:r.evidence.issues,form:r.evidence.form})),pairs:pairs.map(p=>[header.truth.indexOf(p.truth),found.indexOf(p.rep)]),incomplete,discarded:states.filter(s=>s.discarded).map(s=>s.discarded)});
      add(depth,confusion(pairs,t=>t.errors.includes(DEPTH_ERROR[exercise]||''),r=>r.error===exercise+'_depth'));
      add(any,confusion(pairs,t=>!t.correct,r=>r.quality!=='pass'));
      for(const t of header.truth)bandOf(bands,t.view_angle).n++;
      for(const {truth,delay} of pairs){delays.push(delay);const b=bandOf(bands,truth.view_angle);b.matched++;b.delays.push(delay)}
    }
    const fp=tally.found-tally.matched,fn=tally.truth-tally.matched;
    results.push({variant:name,options,...tally,fp,fn,recall:tally.truth?tally.matched/tally.truth:null,
      precision:tally.found?tally.matched/tally.found:null,f1:2*tally.matched/(2*tally.matched+fp+fn)||null,
      delayMedianMs:median(delays),delayP90Ms:percentile(delays,.9),delayP95Ms:percentile(delays,.95),
      early:delays.filter(d=>d<0).length,late:delays.filter(d=>d>1000).length,
      depth,depthRecall:depth.tp+depth.fn?depth.tp/(depth.tp+depth.fn):null,depthFalseAlarm:depth.tn+depth.fp?depth.fp/(depth.tn+depth.fp):null,
      anyErrorRecall:any.tp+any.fn?any.tp/(any.tp+any.fn):null,correctPassRate:any.tn+any.fp?any.tn/(any.tn+any.fp):null,
      bands:Object.fromEntries(bands)});
  }
  const pad=(v,w=8)=>String(v??'-').padStart(w);
  console.log('files',loaded.length,'exercise',exercise,'view',view,'world',worldMode,Object.keys(extra).length?JSON.stringify(extra):'');
  console.log('延迟 = 确认时刻 − 回正时刻（髋高回到站立高度 95%）');
  console.log(pad('配置',12),pad('检出/标注',12),pad('误计',6),pad('漏计',6),pad('召回',8),pad('F1',8),pad('延迟中位',10),pad('P90',8),pad('P95',8),pad('过早',6),pad('未复位',8),pad('浅蹲召回',10),pad('浅蹲误报',10));
  for(const r of results)console.log(pad(r.variant,12),pad(r.matched+'/'+r.truth,12),pad(r.fp,6),pad(r.fn,6),pad(r.recall?.toFixed(3),8),pad(r.f1?.toFixed(3),8),pad(Math.round(r.delayMedianMs),10),pad(r.delayP90Ms,8),pad(r.delayP95Ms,8),pad(r.early,6),pad(r.incomplete,8),pad(r.depthRecall?.toFixed(2),10),pad(r.depthFalseAlarm?.toFixed(2),10));
  if(flags.json)writeFileSync(flags.json,JSON.stringify({exercise,view,worldMode,tolerance,files:loaded.map(({header})=>header.person+'_cam'+header.camera),results},null,1));
  if(flags.dump)writeFileSync(flags.dump,JSON.stringify(dump));
}

if(process.argv[1]&&resolve(process.argv[1])===fileURLToPath(import.meta.url))main();