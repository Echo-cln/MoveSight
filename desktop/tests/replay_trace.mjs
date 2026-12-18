// Per-frame trace of one annotated repetition: why the counter confirmed it, or did not.
// It prints the reading of both legs, the decision signal and the state machine around the
// repetition, so a miss can be attributed to hidden joints, a wrong baseline or a wrong level.
//
// node tests/replay_trace.mjs <file.ndjson> <rep index> [--variant base] [--world auto|z|none]
//                            [--set worldBelow=40] [--before 600] [--after 1400] [--every 1]
import {PoseCoach,coachDefaults,measure,isVisible,DROP_SCALE} from '../web/js/pose-coach.mjs';
import {framesOf,VARIANTS,overrides} from './replay.mjs';

const args=process.argv.slice(2),flags={};
const paths=[];
for(let i=0;i<args.length;i++)if(args[i].startsWith('--'))flags[args[i].slice(2)]=args[i+1]?.startsWith('--')?true:(args[++i]??true);else paths.push(args[i]);
if(paths.length<2)throw Error('用法：node tests/replay_trace.mjs <file.ndjson> <rep index> [--variant base] [--world z]');
const {header,frames}=framesOf(paths[0],flags.world||'auto');
const rep=header.truth[+paths[1]];
const options={...coachDefaults,...VARIANTS[flags.variant||'base'],...overrides(flags.set)};
const exercise=flags.exercise||'squat',view=flags.view||'side';
const coach=new PoseCoach(exercise,view,'mediapipe',10,options);
const before=Number(flags.before||600),after=Number(flags.after||1400),every=Number(flags.every||1);
const show=flags.show?String(flags.show).split(','):[];

console.log(paths[0].split(/[\\/]/).pop(),'rep',paths[1],JSON.stringify(rep));
console.log('options',JSON.stringify(options),'frames',frames.length,'aspect',header.aspect,'world',header.world);
const row=[];
let index=0;
const f3=v=>Number.isFinite(v)?v.toFixed(1).padStart(6):'     .';
for(const frame of frames){
  const state=coach.update(frame),at=frame.at;
  if(at>=rep.first_ms-before&&at<=rep.last_ms+after&&index++%every===0){
    const projection=coach.projection||view;
    const obs=[0,1].map(side=>measure(frame,exercise,side,coach.confidence,projection));
    // By the drop signal the reading shown is the hip's fall from the standing reference, in percent.
    const read=o=>projection==='drop'&&o&&coach.standHip>0?100*(coach.standHip-o.hip)/coach.standHip:o?.value;
    const points=frame.points;
    const hidden=[23,24,25,26,27,28].filter(i=>!isVisible(points?.[i],coach.confidence)).join('');
    const c=coach.cycle;
    const parts=[String(Math.round(at)).padStart(7),(at-rep.first_ms>=0?'+':'')+Math.round(at-rep.first_ms),
      'L'+(obs[0]?f3(read(obs[0])):'     .'),'R'+(obs[1]?f3(read(obs[1])):'     .'),
      'x'+(projection==='drop'&&coach.filtered!==null?f3(coach.filtered/DROP_SCALE):f3(coach.filtered)),'b'+f3(coach.base?.value),'p'+(c?f3(projection==='drop'?c.peak/DROP_SCALE:c.peak):'     .'),
      (c?'C':'-')+(coach.side===null?'-':coach.side),'hid['+hidden+']',
      state.phase+(state.rep?' <<REP '+(state.rep.amplitude||'')+'/'+(state.rep.quality||''):'')+(state.incomplete?' <<INCOMPLETE':'')+(state.low?' low':'')];
    for(const key of show){
      const p=points?.[+key];
      parts.push(key+':'+(p?p.x.toFixed(3)+','+p.y.toFixed(3)+','+p.visibility.toFixed(2)+(p.z!==undefined?','+p.z.toFixed(3):''):'-'));
    }
    row.push(parts.join(' | '));
  }
}
console.log('   at | ms from first_frame | L value | R value | signal x | base | cycle peak | state | hidden hip/knee/ankle | phase');
console.log(row.join('\n'));
