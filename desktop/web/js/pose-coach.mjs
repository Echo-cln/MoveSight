import {depthSample} from './depth-features.mjs';
import {DepthWindow} from './depth.mjs';
import {ActivityWindow} from './temporal.mjs';
import {thresholds} from './thresholds.mjs';
import {extra,variants,ratio,extraMeasure,extraIssue,extraTravel} from './profiles.mjs';
import {SparseFlow} from './flow.mjs';
import {compare} from './trend.mjs';
/* MoveSight desktop 0.16.0: exercise-specific 2-D pose cycles.
 * Thresholds are provisional engineering presets, not medical or validated form standards.
 * The selected exercise is the context; this is not open-set exercise classification.
 */
export const supportedExercises = new Set([...Object.keys(extra), ...Object.keys(variants), 'squat', 'pushup', 'lunge', 'bridge', 'deadbug', 'calf', 'curl', 'press', 'row', 'goblet', 'deadlift', 'barbellSquat']);
const S = [{
  s: 11,
  e: 13,
  w: 15,
  h: 23,
  k: 25,
  a: 27,
  heel: 29,
  toe: 31
}, {
  s: 12,
  e: 14,
  w: 16,
  h: 24,
  k: 26,
  a: 28,
  heel: 30,
  toe: 32
}];
const family = e => ['goblet', 'barbellSquat'].includes(e) ? 'squat' : (variants[e]||e);
// Metrics increase during the active portion of each exercise; all thresholds use degrees except calf.
const RULE = {
  ...extra,
  squat: [30, 38, 20, 70, 5],
  pushup: [31, 43, 22, 79, 5],
  lunge: [35, 43, 22, 65, 6],
  bridge: [145, 148, 16, 165, 5],
  deadbug: [24, 32, 18, 55, 6],
  calf: [.065, .09, .045, .14, .025],
  curl: [35, 45, 25, 95, 6],
  press: [130, 142, 22, 157, 5],
  row: [35, 43, 22, 75, 6],
  deadlift: [35, 42, 22, 65, 6]
};
export function isVisible(p, c = .55) {
  return !!p && Number.isFinite(p.x) && Number.isFinite(p.y) && Number.isFinite(p.visibility) && p.visibility >= c && p.x >= 0 && p.x <= 1 && p.y >= 0 && p.y <= 1;
}
const len = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);

function angle(a, b, c) {
  let u = [a[0] - b[0], a[1] - b[1]],
    v = [c[0] - b[0], c[1] - b[1]],
    n = Math.hypot(...u) * Math.hypot(...v);
  return n > 1e-7 ? Math.acos(Math.max(-1, Math.min(1, (u[0] * v[0] + u[1] * v[1]) / n))) * 180 / Math.PI : NaN;
}
const tilt = (s, h) => Math.atan2(Math.abs(s[0] - h[0]), Math.abs(s[1] - h[1])) * 180 / Math.PI;
const lineOffset = (p, a, b) => Math.abs((b[0] - a[0]) * (a[1] - p[1]) - (a[0] - p[0]) * (b[1] - a[1])) / Math.max(len(a, b) ** 2, 1e-7);

function sample(points, at, aspect, c) {
  return [Math.round(at), Math.round(aspect * 1000), Array.from({
    length: 33
  }, (_, i) => isVisible(points?.[i], c) ? String.fromCharCode(256 + Math.round(127 * points[i].x), 256 + Math.round(127 * points[i].y)) : '  ').join('')];
}
export function measure(frame, exercise, side, c = .55, view = "side") {
  const f = family(exercise),
    p = frame.points,
    aspect = frame.aspect;
  if (!Number.isFinite(aspect) || aspect <= 0) return null;
  if(extra[f])return extraMeasure(f,frame,side,c,isVisible,angle,len,tilt,lineOffset);
  const j = S[side],
    o = S[1 - side],
    required = {
      squat: ['s', 'h', 'k', 'a'],
      pushup: ['s', 'e', 'w', 'h', 'a'],
      lunge: ['s', 'h', 'k', 'a'],
      bridge: ['s', 'h', 'k', 'a'],
      deadbug: ['s', 'e', 'w', 'h'],
      calf: ['s', 'h', 'k', 'a', 'heel', 'toe'],
      curl: ['s', 'e', 'w', 'h'],
      press: ['s', 'e', 'w', 'h'],
      row: ['s', 'e', 'w', 'h', 'k'],
      deadlift: ['s', 'h', 'k', 'a']
    } [f];
  if (!required) return null;
  let ids = required.map(k => j[k]);
  if (f === 'lunge') ids.push(o.a);
  if (f === 'deadbug') ids.push(o.h, o.k, o.a);
  if (!ids.every(i => isVisible(p?.[i], c))) return null;
  const pt = i => [p[i].x * aspect, p[i].y],
    q = k => pt(j[k]);
  const s = q('s'),
    h = q('h'),
    L = len(s, h);
  if (L < .055) return null;
  const upright = tilt(s, h),
    k = required.includes('k') ? q('k') : null,
    a = required.includes('a') ? q('a') : null,
    e = required.includes('e') ? q('e') : null,
    w = required.includes('w') ? q('w') : null;
  let knee = k && a ? angle(h, k, a) : NaN;
  let hip = k ? angle(s, h, k) : NaN,
    elbow = e && w ? angle(s, e, w) : NaN;
  if (f === 'squat' && view === 'front') {
    const world = frame.world,
      triplet = [j.h, j.k, j.a].map(i => world?.[i]);
    if (!triplet.every(v => v && [v.x, v.y, v.z].every(Number.isFinite))) return null;
    const [A, B, C] = triplet.map(v => [v.x, v.y, v.z]), u = A.map((v, i) => v - B[i]), w = C.map((v, i) => v - B[i]), den = Math.hypot(...u) * Math.hypot(...w);
    if (den < 1e-6) return null;
    knee = Math.acos(Math.max(-1, Math.min(1, u.reduce((n, v, i) => n + v * w[i], 0) / den))) * 180 / Math.PI;
  }
  // Compare hip and knee in the same coordinate system. Do not score foreshortened 2-D hips against 3-D knees.
  if(f==='squat'&&view==='front'){
    const xyz=i=>[frame.world[i]?.x,frame.world[i]?.y,frame.world[i]?.z];
    const origin=xyz(j.h),u=xyz(j.s).map((x,i)=>x-origin[i]),v=xyz(j.k).map((x,i)=>x-origin[i]);
    const length=Math.hypot(...u)*Math.hypot(...v);
    hip=length>1e-6?Math.acos(Math.max(-1,Math.min(1,u.reduce((sum,x,i)=>sum+x*v[i],0)/length)))*180/Math.PI:NaN;
  }
  const v = {
    confidence: ids.reduce((n, i) => n + p[i].visibility, 0) / ids.length,
    L,
    hipY: h[1],
    shoulderY: s[1],
    tilt: upright,
    hipX: h[0],
    shoulderX: s[0],
    aux: 0
  };
  switch (f) {
    case 'squat':
      if (s[1] >= h[1] || upright > 72) return null;
      Object.assign(v, {
        value: 180 - knee,
        aux: hip,
        foot: a
      });
      break;
    case 'pushup':
      if (!a || Math.abs(s[0] - a[0]) < Math.abs(s[1] - a[1]) * (exercise==='inclinePushUp'?.55:1.15)) return null;
      Object.assign(v, {
        value: 180 - elbow,
        aux: lineOffset(h, s, a),
        raised: h[1] < s[1]+(a[1]-s[1])*(h[0]-s[0])/(a[0]-s[0]),
        foot: a
      });
      break;
    case 'lunge':
      if (s[1] >= h[1] || upright > 65) return null;
      Object.assign(v, {
        value: 180 - knee,
        aux: Math.abs(a[0] - pt(o.a)[0]) / L,
        foot: a
      });
      break;
    case 'bridge':
      if (Math.abs(s[0] - h[0]) < Math.abs(s[1] - h[1]) * .75 || knee > 155 || knee < 35) return null;
      Object.assign(v, {
        value: hip,
        aux: lineOffset(h, s, k),
        foot: a
      });
      break;
    case 'deadbug': {
      if (Math.abs(s[0] - h[0]) < Math.abs(s[1] - h[1]) * 1.2) return null;
      const kh = pt(o.h),
        kk = pt(o.k),
        ka = pt(o.a),
        arm = angle(h, s, w),
        leg = angle(kh, kk, ka);
      Object.assign(v, {
        value: Math.min(arm - 90, leg - 90),
        aux: Math.abs((arm - 90) - (leg - 90)),
        arm,
        leg
      });
      break;
    }
    case 'calf':
      if (s[1] >= h[1] || upright > 40 || knee < 145) return null;
      {
        const heel = q('heel'),
          toe = q('toe');
        Object.assign(v, {
          value: (toe[1] - heel[1]) / L,
          aux: knee,
          foot: toe
        });
      }
      break;
    case 'curl':
      if (s[1] >= h[1] || upright > 48) return null;
      Object.assign(v, {
        value: 180 - elbow,
        aux: angle(h, s, e),
        wrist: w
      });
      break;
    case 'press':
      if (s[1] >= h[1] || upright > 48 || w[1] > s[1] + .12 * L || e[1] > s[1] + .75 * L) return null;
      Object.assign(v, {
        value: elbow,
        aux: (s[1] - w[1]) / L,
        wrist: w
      });
      break;
    case 'row':
      if (s[1] >= h[1] + .15 * L || upright < 22 || upright > 100) return null;
      Object.assign(v, {
        value: 180 - elbow,
        aux: (s[1] - w[1]) / L,
        wrist: w
      });
      break;
    case 'deadlift':
      if (s[1] >= h[1] + .15 * L || upright > 88) return null;
      Object.assign(v, {
        value: 180 - hip,
        aux: knee,
        foot: a
      });
      break;
  }
  return Number.isFinite(v.value) ? v : null;
}

function excursionEvidence(f, b, v) {
  if(extra[f])return extraTravel(f,b,v);
  switch (f) {
    case 'squat':
      return (v.hipY - b.hipY) / b.L >= .12;
    case 'pushup':
      return (v.shoulderY - b.shoulderY) / b.L >= .07;
    case 'lunge':
      return v.aux >= .52 && (v.hipY - b.hipY) / b.L >= .10;
    case 'bridge':
      return (b.hipY - v.hipY) / b.L >= .10;
    case 'deadbug':
      return v.arm >= 115 && v.leg >= 115;
    case 'calf':
      return len(b.foot, v.foot) / b.L <= .13;
    case 'press':
      return v.aux >= .55;
    case 'row':
      return v.wrist[1] < b.wrist[1] - .06 * b.L;
    case 'deadlift':
      return v.tilt - b.tilt >= 15;
    default:
      return true;
  }
}

function formIssue(f, b, v) {
  if(extra[f])return extraIssue(f,b,v);
  switch (f) {
    case 'pushup':
      return v.aux > .095 ? (v.raised?'pushup_high':'pushup_alignment') : null;
    case 'squat':
      return v.tilt>62 && v.tilt-b.tilt>45?'squat_torso':null;
    case 'curl':
      return Math.abs(v.aux - b.aux) > 28 || Math.abs(v.tilt - b.tilt) > 18 ? 'curl_swing' : null;
    case 'press':
      return Math.abs(v.tilt - b.tilt) > 18 ? 'press_lean' : null;
    case 'row':
      return Math.abs(v.tilt - b.tilt) > 20 ? 'row_swing' : null;
    case 'deadbug':
      return Math.abs(v.hipY - b.hipY) / b.L > .20 || Math.abs(v.tilt - b.tilt) > 15 ? 'deadbug_stability' : null;
    case 'bridge':
      return Math.abs(v.shoulderY - b.shoulderY) / b.L > .20 ? 'bridge_stability' : null;
    case 'calf':
      return Math.abs(v.tilt - b.tilt) > 18 ? 'calf_balance' : null;
    case 'lunge':
      return Math.abs(v.tilt - b.tilt) > 30 ? 'lunge_balance' : null;
    case 'deadlift':
      return v.aux < 85 ? 'deadlift_knee' : null;
    default:
      return null;
  }
}
export class PoseCoach {
  constructor(exercise, view, engine, target=10) {
    this.exercise = exercise;
    this.target = target;
    this.flow = new SparseFlow();
    this.holdMs=0;this.holdFrames=[];
    this.f = family(exercise);
    this.view = view;
    this.confidence = engine === 'movenet' ? .30 : .55;
    this.reset();
  }
  reset() {
    this.reviewWindow=new ActivityWindow();
    this.depthWindow=new DepthWindow();
    this.readySamples=[];
    this.side = null;
    this.projection=null;this.readyEnd=null;
    this.lastHold=null;
    this.base = null;
    this.readyAt = null;
    this.last = null;this.lastInput=null;this.confirmedAt=null;
    this.filtered = null;
    this.cycle = null;
  }
  update(frame) {
    const {
      at,
      points,
      aspect
    } = frame, f = this.f, rule = RULE[f];
    if (!rule) return {
      phase: '动作不支持',
      cue: 'framing'
    };
    if (this.lastInput !== null && (at <= this.lastInput || at - this.lastInput > 500)) this.reset();
    this.lastInput=at;
    this.reviewWindow.push(frame);
    // Pick one coordinate space for the entire cycle, including the ready baseline.
    if(!this.projection&&points?.length){
      this.projection=f==='squat'&&frame.world?.length>=29?'front':this.view;
    }
    if(f==='squat' && this.projection==='front'&&!frame.world?.length&&points?.length)return {phase:'兼容模式请改为侧面',cue:'side'};
    const obs=S.map((_,i)=>measure(frame,this.exercise,i,this.confidence,this.projection||this.view));
    let selected = this.side ?? (obs[1]?.confidence > (obs[0]?.confidence ?? -1) ? 1 : 0),
      v = obs[selected];
    // Before departure, alternating lunge/deadbug may select the side actively moving, but never switch mid-rep.
    if (!this.cycle && this.base && ['lunge', 'deadbug','mountainClimber'].includes(f)) {
      let alternate = obs[1 - selected];
      if (alternate && v && alternate.value > v.value + (f === 'lunge' ? 12 : 8)) {
        selected = 1 - selected;
        v = alternate;
        this.filtered = null;
      }
    }
    // A lowered ankle confidence is usable only with an in-frame ankle and strong proximal evidence.
    // A missing ankle never contributes an angle, peak, return or quality vote.
    const j=S[selected], trunkVisible=f==='squat' && at-this.confirmedAt<=1000 && this.base&&this.last!==null&&[j.s,j.h,j.k].every(i=>isVisible(points?.[i],.6));
    if(!v && trunkVisible && this.projection==='front' && at-this.last<=650 && isVisible(points?.[j.a],.4)){
      const candidate=measure(frame,this.exercise,selected,.4,this.projection);
      const other=measure(frame,this.exercise,1-selected,.4,this.projection);
      const corroborated=candidate && other && Math.abs(candidate.value-other.value)<15 &&
        [S[1-selected].k,S[1-selected].h].every(i=>isVisible(points?.[i],.6));
      if(corroborated || (at-this.last<=250&&isVisible(points?.[j.a],.46))){
        v=candidate;
        if(v)v.provisional=true;
      }
    }
    const down=['squat','lunge','pushup','deadlift'].includes(f), up=['bridge','press','curl','calf','row','lateralRaise'].includes(f);
    const roi=f==='pushup'?[11,12]:['press','curl','row','lateralRaise'].includes(f)?[15,16]:[23,24];
    const hint=this.flow.update(frame.video,points,roi,!!v,at,down?1:up?-1:0);
    if (!v) {
      this.lastHold=null;
      if(this.cycle)this.cycle.missing++;
      if(this.cycle && this.last!==null && at-this.last<=250 && hint){
        this.cycle.flowFrames++;
        return {phase:'短时追踪 · '+hint,cue:'moving',low:true,flow:hint};
      }
      const low=!!this.cycle && this.last!==null&&at-this.last<=250&&!!(down||up);
      if(trunkVisible&&at-this.last<=650){
        return {phase:'脚踝暂不可见 · 保留进度',cue:'framing',low};
      }
      if (this.last === null || at - this.last > 350) this.reset();
      return {
        phase: '等待关键点',low,
        cue: points?.length ? 'framing' : 'person'
      };
    }
    if(!v.provisional)this.confirmedAt=at;
    this.last=at;
    this.side = selected;
    if(f==='forearmPlank'){
      if(v.aux>.09||v.issue){
        this.lastHold=null;
        return {phase:'调整支撑姿势，计时暂停',cue:'forearmPlank_control',hold:this.holdMs};
      }
      const dt=this.lastHold!==null?at-this.lastHold:0;
      this.lastHold=at;this.holdStart??=at;
      if(dt>0&&dt<=250)this.holdMs+=dt;
      if(!this.holdFrames.length||at-this.holdFrames.at(-1)[0]>=400)this.holdFrames.push(sample(points,at,aspect,this.confidence));
      if(this.holdMs<this.target*1000||this.done)return {phase:'有效支撑 '+(this.holdMs/1000).toFixed(1)+' 秒',hold:this.holdMs,cue:'moving'};
      this.done=true;
      return {phase:'支撑完成',cue:'complete',rep:{start:this.holdStart,end:at,amplitude:'pass',quality:'pass',seconds:this.target,frames:this.holdFrames,evidence:{metric:'hold_seconds',duration:this.target}}};
    }
    if(f==='squat'){
      v.depth=depthSample(points);
      this.readySamples=this.readySamples.filter(r=>at-r.at<=500);
    }
    const [ready, start, minRange, defaultGoal, margin] = rule;
    const metric=ratio.has(f)?'torso_ratio':f==='squat'&&this.projection==='front'?'world_flexion':'projected_angle';
    const calibrated=thresholds[[this.exercise,metric,this.view].join('/')];
    const goal=Number.isFinite(calibrated)&&calibrated>start?calibrated:defaultGoal;
    const x = this.filtered === null ? v.value : .72 * v.value + .28 * this.filtered;
    this.filtered=x;
    if(f==='squat'&&!this.cycle&&x<=ready&&!v.provisional)
      this.readySamples.push({at,v});
    if (!this.base) {
      if (x > ready) this.readyAt = null;
      else this.readyAt ??= at;
      if (this.readyAt !== null && at - this.readyAt >= 180) this.base = {
        ...v,
        value: x
      };
      return {
        phase: this.base ? '起始姿势就绪' : '等待起始姿势',
        cue: this.base ? 'ready' : 'start'
      };
    }
    if (!this.cycle) {
      const depart = Math.max(start, this.base.value + minRange * .45);
      if(x<depart)this.readyEnd=at;
      if (x < depart) return {
        phase: '起始姿势就绪',
        cue: 'ready'
      };
      this.cycle = {
        start: this.readyEnd??at,
        flowFrames:0,missing:0,confirmed:0,
        // A stale standing pose (e.g. after walking toward the camera) is not a descent.
        top:this.readySamples[0]?.v||this.base,
        depth:this.readySamples.map(r=>r.v.depth),
        jointTravel:0,
        series:[[this.base.value,this.base.aux,f==='squat'&&this.projection==='front'?0:this.base.tilt]],
        worst:0,
        peak: v.provisional?this.base.value:x,
        peakAt: at,
        frames: [],
        good: 0,
        observed: 0,
        bad: {},locations:{},
        returned: null,
        returnEvidence: true,
        side: selected
      };
    }
    let c = this.cycle;
    if (at - c.start > 18000) {
      this.reset();
      return {
        phase: '动作超时，请重新准备',
        cue: 'start'
      };
    }
    if (x > c.peak && !v.provisional) {
      c.peak = x;
      c.peakAt = at;
    }
    c.series.push([x,v.aux,f==='squat'&&this.projection==='front'?0:v.tilt]);
    if(f==='pushup')c.worst=Math.max(c.worst,v.aux);
    c.observed++;
    if(f==='squat'){
      c.depth.push(v.provisional?null:v.depth);
      const top=c.top;
      if((v.hipY-top.hipY)>.12*top.L &&
        (v.shoulderY-top.shoulderY)>.14*top.L && x>start)c.jointTravel++;
    }
    if (excursionEvidence(f, this.base, v)){
      c.good++;if(!v.provisional)c.confirmed++;
    }
    const error = formIssue(f, this.base, v);
    if (error) {
      c.bad[error]=(c.bad[error]||0)+1;
      (c.locations[error]??=[]).push(Math.round(at));
    }
    if (c.frames.length < 150 && (!c.frames.length || at - c.frames.at(-1)[0] >= 100)) c.frames.push(sample(points, at, aspect, this.confidence));
    const upright=f==='squat'&&c.peak>=goal&&x<=ready&&
      v.hipY<=c.top.hipY+.12*c.top.L&&v.shoulderY<=c.top.shoulderY+.12*c.top.L;
    const returned = !v.provisional && (upright||x <= Math.min(ready, this.base.value + (ratio.has(f) ? minRange*.75 : Math.min(13,minRange*.75))));
    if (!returned) {
      c.returned = null;
      return {
        phase: x < c.peak - (ratio.has(f) ? minRange*.6 : Math.min(9,minRange*.65)) ? '返回起始姿势' : '动作进行中',
        cue: error&&c.bad[error]>=4 && c.bad[error]/c.observed>=.3 ? error : 'moving'
      };
    }
    c.returned ??= at;
    if (at - c.returned < 110) return {
      phase: '返回起始姿势',
      cue: 'moving'
    };
    this.cycle = null;
    this.readyEnd=at;
    const range = c.peak - this.base.value;
    this.base = {
      ...v,
      value: x
    };
    this.side = null;
    this.filtered = null;
    if(f==='squat'&&c.jointTravel<2)return {phase:'等待肩髋同步下移',cue:'ready'};
    if(at-c.start>=400 && range>=minRange && (c.good<2||!c.confirmed))return {phase:'检查机位与动作配合',cue:'framing',incomplete:true};
    if (at - c.start < 400 || range < minRange) return {
      phase: '等待下一次',
      cue: 'ready'
    };
    const near=Math.abs(c.peak-goal)<margin;
    const depth = near && (c.observed<6 || !frame.world?.length) ? 'unknown' : c.peak>=goal ? 'pass':'fail';
    const qualityError = Object.entries(c.bad).sort((a, b) => b[1] - a[1]).find(([, n]) => n >= 2 && n / c.observed >= .18)?.[0] || null;
    const trend=compare(c.series,f);
    // A synthetic reference cannot independently invalidate a completed rep. Tag a review event.
    const coordination=trend && trend.channels>=2 && c.observed>=9 && trend.ncc<.55;
    const warning=depth!=='pass'||qualityError?null:!c.missing&&['squat','pushup'].includes(f)&&c.peakAt-c.start<370 ?
      f+'_tempo':coordination?'coordination':null;
    const cue = depth === 'fail' ? this.exercise + '_depth' : qualityError || (depth === 'unknown' ? 'borderline' : 'complete');
    const frames = c.frames.filter((_, i, all) => i === 0 || i === all.length - 1 || i % Math.max(1, Math.ceil(all.length / 20)) === 0);
    frames.push(sample(points, at, aspect, this.confidence));
    return {
      phase: qualityError?'姿势需调整':depth === 'pass' ? '完成一次' : depth === 'unknown' ? '幅度临界' : '幅度不足',
      cue,
      rep: {
        start: c.start,
        end: at,
        warning,
        error: depth === 'fail' ? this.exercise + '_depth' : qualityError,
        amplitude: depth,
        quality: depth === 'fail' || qualityError ? 'fail' : depth === 'unknown' ? 'unknown' : 'pass',
        frames,
        evidence: {
          review:this.exercise==='squat'&&c.missing<=.25*c.observed?this.depthWindow.update(c.depth):null,
          activity:this.reviewWindow.review(this.exercise,{start:c.start,turn:c.peakAt,end:at}),
          metric,calibrated:goal!==defaultGoal,
          issueMs:depth==='fail'?Math.round(c.peakAt):qualityError?c.locations[qualityError][Math.floor(c.bad[qualityError]/2)]:warning?Math.round(c.peakAt):null,
          trend,turnMs:Math.round(c.peakAt),outMs:Math.round(c.peakAt-c.start),backMs:Math.round(at-c.peakAt),
          intervals:Object.fromEntries(Object.entries(c.locations).map(([key,list])=>[key,list.reduce((segments,t)=>{
            if(!segments.length||t-segments.at(-1)[1]>200)segments.push([t,t]);else segments.at(-1)[1]=t;
            return segments;
          },[])])),
          flowFrames:c.flowFrames,missingFrames:c.missing,issues:c.bad,maxOffset:c.worst,warning,
          peak: c.peak,
          range,
          target: goal,
          margin,
          side: c.side,
          validFrames: c.observed
        }
      }
    };
  }
}
