import {depthSample} from './depth-features.mjs';
import {DepthWindow} from './depth.mjs';
import {ActivityWindow} from './temporal.mjs';
import {thresholds} from './thresholds.mjs';
import {extra,variants,ratio,extraMeasure,extraIssue,extraTravel} from './profiles.mjs';
import {SparseFlow} from './flow.mjs';
import {compare} from './trend.mjs';
import {LandmarkSmoother,LandmarkTracks,OneEuroVector} from './smoothing.mjs';
import {viewAngle} from './view.mjs';
import {squatFrame,squatSummary} from './squat-form.mjs';
import {formReview,formWarmup} from './form-review.mjs';
import {SessionReference} from './form-calibration.mjs';
/* MoveSight desktop 0.17.0: exercise-specific 2-D pose cycles.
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
export const RULE = {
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
const quantile = (a, q) => {
  const s = [...a].sort((m, n) => m - n);
  return s.length ? s[Math.min(s.length - 1, Math.ceil(q * s.length) - 1)] : null;
};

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
        foot: a,
        // Height of the hip above the ankle, in frame heights. It falls in a squat from every
        // horizontal viewing direction, unlike the projected knee angle.
        hip: a[1] - h[1]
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

function excursionEvidence(f, b, v, x, minRange) {
  if(extra[f])return extraTravel(f,b,v);
  switch (f) {
    case 'squat':
      // By the drop signal the fall of the hip is the excursion itself.
      return Number.isFinite(x) ? x >= minRange : (v.hipY - b.hipY) / b.L >= .12;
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
// Each 0.17 technique is opt-in, so one recording can be replayed with and without it.
//   smooth           One Euro filter on landmarks before any angle is taken
//   kalman           short predicted readings while a joint is briefly hidden
//   metricFilter     'ema' keeps the 0.16 fixed filter, 'oneEuro' adapts to speed, 'none' is raw
//   returnMode       'dynamic' confirms a return on predicted arrival and a frame-rate based dwell
//   incompleteReturn a cycle that stops short of the top for a while ends as incomplete
//   autoView         read the squat knee from world coordinates only below worldBelow degrees
//   rebase           adopt a moved ready pose as the new baseline between cycles
//   formReview       keep per-frame squat deviation geometry and score it when a repetition ends
//   squatSignal      'knee' drives the squat by the knee angle, 'drop' by the hip's fall. The
//                    knee angle needs the side of the leg; from the front it depends on depth
//                    estimates. The hip's height above the ankle reads the same from anywhere.
export const coachDefaults = {smooth:false, kalman:false, metricFilter:'ema', returnMode:'fixed', incompleteReturn:false, autoView:false, rebase:false, worldBelow:90, formReview:false, squatSignal:'knee'};
// What the 0.17 application ships with, chosen by replaying 15 annotated recordings (5 people,
// 3 cameras, 1662 squats) with each technique on and off (tests/replay.mjs); see
// docs/优化记录_V0.17.md for the measurements.
//   squatSignal 'drop'     counts 99.5% of the annotated squats at every viewing angle from 0 to
//                          90 degrees, where the knee angle found 87% and 72% from the front
//   returnMode 'dynamic'   confirms 100 ms sooner at 30 frames per second, 133 at 15, 200 at 10
//   kalman                 only acts when a joint is briefly hidden; the recordings have no gaps
//   Off: landmark smoothing (adds about 130 ms and loses repetitions), the One Euro metric
//       filter, rebase (loses repetitions)
export const releaseOptions = {...coachDefaults, kalman:true, returnMode:'dynamic', incompleteReturn:true, formReview:true, squatSignal:'drop'};
// A hip drop of 20% reads as the rule's 70 degrees: the drop of a leg flexed 70 degrees with
// the thigh at 45 and the shin at 25 degrees to vertical. Near the top the scale stays coarse
// on purpose: a degree of flexion moves the hip by a fraction of a percent, below the jitter.
export const DROP_SCALE = 350;
// Squat by the drop signal: a repetition starts at an 8.6% fall of the hip, so that even the
// clearly too shallow squats of the training data are counted and then marked as too shallow,
// while a shift of weight or a step does not start one.
export const SQUAT_DROP_RULE = [26, 30, 16, 70, 5];
const METRIC_SMOOTHING = {minCutoff:.9, beta:.012, dCutoff:1};
export class PoseCoach {
  constructor(exercise, view, engine, target=10, options={}) {
    this.exercise = exercise;
    this.target = target;
    this.flow = new SparseFlow();
    this.holdMs=0;this.holdFrames=[];
    this.f = family(exercise);
    this.view = view;
    this.confidence = engine === 'movenet' ? .30 : .55;
    this.options = {...coachDefaults, ...options};
    this.smoother = this.options.smooth ? new LandmarkSmoother() : null;
    this.tracks = this.options.kalman ? new LandmarkTracks() : null;
    // Lives for the whole session: a gap in tracking must not cost the person their reference.
    this.formReference = new SessionReference(formWarmup(this.options.formWeights));
    this.metricFilter = new OneEuroVector(1, METRIC_SMOOTHING);
    this.velocity = 0;
    this.period = null;
    this.viewEstimate = null;
    this.reset();
  }
  clearSignal() {
    this.filtered = null;
    this.metricFilter.reset();
    this.previous = null;
    this.velocity = 0;
  }
  // Drop the baseline, the cycle and the decision signal together, because the coordinate choice changed.
  startOver(projection) {
    this.projection=projection;
    this.base=null;this.readySamples=[];this.readyAt=null;this.cycle=null;this.readyEnd=null;this.side=null;this.standHip=null;this.standLevels=[null,null];this.hipWindow=[[],[]];this.flat=null;
    this.clearSignal();
  }
  reset() {
    this.reviewWindow=new ActivityWindow();
    this.depthWindow=new DepthWindow();
    this.readySamples=[];
    this.side = null;
    this.projection=null;this.readyEnd=null;this.standHip=null;this.standLevels=[null,null];this.hipWindow=[[],[]];this.flat=null;
    this.lastHold=null;
    this.base = null;
    this.readyAt = null;
    this.last = null;this.lastInput=null;this.confirmedAt=null;
    this.filtered = null;
    this.cycle = null;
    this.previous = null;
    this.arrival = Infinity;
    this.driftAt = null;
    this.formRows = [];
    this.standForm = null;
    this.metricFilter.reset();
  }
  // Deviation geometry of the squat that just ended, scored against the person's own earlier
  // repetitions and inside the viewing range where each deviation can be seen. The score is a
  // review note: only a "likely" deviation of a model marked to flag becomes a correction.
  // `from` is the first buffer row that belongs to the repetition, `drop` the hip's fall.
  formEvidence(from = 0, drop = null) {
    const summary = squatSummary(this.formRows.slice(from), this.standForm);
    if(drop!==null)summary.drop=drop;
    const angle = this.viewEstimate?.confidence >= .5 ? +this.viewEstimate.angle.toFixed(1) : null;
    const relative = this.formReference.relative(summary);
    return {...summary, viewAngle: angle, reference: relative?.repetitions||0,
      review: formReview(summary, angle, relative, this.options.formWeights)};
  }
  update(frame) {
    const {
      at,
      points,
      aspect
    } = frame, f = this.f;
    if (!RULE[f]) return {
      phase: '动作不支持',
      cue: 'framing'
    };
    if (this.lastInput !== null && (at <= this.lastInput || at - this.lastInput > 500)) this.reset();
    this.lastInput=at;
    this.reviewWindow.push(frame);
    this.tracks?.update(frame);
    const drop=f==='squat'&&this.options.squatSignal==='drop';
    // Pick one coordinate space for the entire cycle, including the ready baseline. 'drop' reads
    // the image plane only, so it never waits for world landmarks.
    if(!this.projection&&points?.length){
      this.projection=drop?'drop':f==='squat'&&frame.world?.length>=29?'front':this.view;
    }
    const rule=this.projection==='drop'?SQUAT_DROP_RULE:RULE[f];
    if(f==='squat' && this.projection==='front'&&!frame.world?.length&&points?.length){
      if(!this.options.autoView)return {phase:'兼容模式请改为侧面',cue:'side'};
      this.startOver(this.view);
    }
    // Between cycles, read the body's yaw: it tells which rules can see anything at all,
    // decides whether the knee can be taken in the image plane, and restarts the baseline
    // whenever that decision changes. A frame may state its viewing angle instead.
    if(f==='squat'&&points?.length&&!this.cycle){
      const estimate=Number.isFinite(frame.viewAngle)?{angle:frame.viewAngle,confidence:1,basis:'given'}:viewAngle(points,frame.world);
      if(estimate.confidence>=.4)this.viewEstimate=estimate;
    }
    if(!drop&&this.options.autoView&&f==='squat'&&this.viewEstimate?.confidence>=.5&&!this.cycle){
      const wanted=Math.abs(this.viewEstimate.angle)<this.options.worldBelow&&frame.world?.length>=29?'front':this.view;
      if(this.projection&&wanted!==this.projection)this.startOver(wanted);
    }
    const source=this.smoother?this.smoother.smooth(frame):frame;
    const obs=S.map((_,i)=>measure(source,this.exercise,i,this.confidence,this.projection||this.view));
    let predicted=false;
    let selected = this.side ?? (obs[1]?.confidence > (obs[0]?.confidence ?? -1) ? 1 : 0),
      v = obs[selected];
    // Before departure, alternating lunge/deadbug may select the side actively moving, but never switch mid-rep.
    if (!this.cycle && this.base && ['lunge', 'deadbug','mountainClimber'].includes(f)) {
      let alternate = obs[1 - selected];
      if (alternate && v && alternate.value > v.value + (f === 'lunge' ? 12 : 8)) {
        selected = 1 - selected;
        v = alternate;
        this.clearSignal();
      }
    }
    // A lowered ankle confidence is usable only with an in-frame ankle and strong proximal evidence.
    // A missing ankle never contributes an angle, peak, return or quality vote.
    const j=S[selected], trunkVisible=f==='squat' && at-this.confirmedAt<=1000 && this.base&&this.last!==null&&[j.s,j.h,j.k].every(i=>isVisible(points?.[i],.6));
    if(!v && trunkVisible && (this.projection==='front'||this.projection==='drop') && at-this.last<=650 && isVisible(points?.[j.a],.4)){
      const candidate=measure(frame,this.exercise,selected,.4,this.projection);
      const other=measure(frame,this.exercise,1-selected,.4,this.projection);
      // By the drop signal both legs share the fall of the hip; by the knee angle they agree on it.
      const agrees=candidate&&other&&(drop?Math.abs(candidate.hip-other.hip)<.1*candidate.hip:Math.abs(candidate.value-other.value)<15);
      const corroborated=candidate && other && agrees &&
        [S[1-selected].k,S[1-selected].h].every(i=>isVisible(points?.[i],.6));
      if(corroborated || (at-this.last<=250&&isVisible(points?.[j.a],.46))){
        v=candidate;
        if(v)v.provisional=true;
      }
    }
    // Joints hidden for a moment keep a running cycle alive on a predicted reading.
    // It is provisional like a lowered-ankle reading: no peak, no return, no confirmed evidence.
    if(!v&&this.tracks&&this.cycle&&this.last!==null&&at-this.last<=280){
      const bridge=this.tracks.fill(source,this.confidence);
      const candidate=bridge&&measure(bridge,this.exercise,selected,this.confidence,this.projection);
      if(candidate){v=candidate;v.provisional=true;predicted=true}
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
    const metric=ratio.has(f)?'torso_ratio':this.projection==='drop'?'hip_drop':f==='squat'&&this.projection==='front'?'world_flexion':'projected_angle';
    const calibrated=thresholds[[this.exercise,metric,this.view].join('/')];
    const goal=Number.isFinite(calibrated)&&calibrated>start?calibrated:defaultGoal;
    // The drop signal measures each leg against its own standing level: the hip height that was
    // exceeded during a tenth of the last three seconds. A squat lasts well under three seconds
    // from top to top, so that level is the top of the movement at any pace short of a
    // three-second descent, and it never sinks from one confirmation to the next.
    const useDrop=drop&&v.hip>0;
    if(useDrop){
      const windows=[0,1].map(side=>{
        const o=side===selected?v:obs[side],w=this.hipWindow[side]=this.hipWindow[side].filter(s=>at-s.at<=3000);
        if(o&&o.hip>0&&!(side===selected&&v.provisional))w.push({at,hip:o.hip});
        return w;
      });
      // A pose held level for 700 ms within 13% of the standing level is the standing pose from
      // then on, so a wider stance or another distance to the camera is absorbed at once instead
      // of three seconds later. The same hold ends a repetition that stopped just short of the
      // top, and marks it; a longer stop further down is left to the return reminder.
      if(!v.provisional){
        if(!this.flat||this.flat.side!==selected||v.hip<this.flat.low*.97||v.hip>this.flat.high*1.03)
          this.flat={side:selected,since:at,low:v.hip,high:v.hip,samples:[]};
        const f=this.flat,since=at-f.since;
        f.samples.push({at,hip:v.hip});f.low=Math.min(f.low,v.hip);f.high=Math.max(f.high,v.hip);
        if(since>=700&&v.hip>=(this.standLevels[selected]??v.hip)*.87){
          windows[selected].splice(0,windows[selected].length,...f.samples);
          if(this.cycle)this.cycle.pausedReturn=true;
        }
      } else this.flat=null;
      this.standLevels=[0,1].map(side=>{
        const w=windows[side],level=w.length>=3&&at-w[0].at>=400?quantile(w.map(s=>s.hip),.9):null;
        return level??this.standLevels[side]??null;
      });
      this.standHip=this.standLevels[selected]??v.hip;
    }
    if(!(useDrop&&this.standHip>0))this.standHip=useDrop?v.hip:this.standHip;
    const raw=useDrop?DROP_SCALE*Math.max(-.2,(this.standHip-v.hip)/this.standHip):v.value;
    let x;
    if(this.options.metricFilter==='none')x=raw;
    else if(this.options.metricFilter==='oneEuro'){
      const s=this.metricFilter.filter([raw],at);
      x=s?s[0]:raw;
    } else x=this.filtered===null?raw:.72*raw+.28*this.filtered;
    this.filtered=x;
    // Speed of the decision signal and the frame period, used only by the dynamic return.
    if(this.previous&&at>this.previous.at&&at-this.previous.at<=400){
      const dt=(at-this.previous.at)/1000,
        speed=(x-this.previous.x)/dt;
      this.velocity=this.previous.speed===null?speed:.6*this.previous.speed+.4*speed;
      this.period=this.period===null?dt*1000:.8*this.period+.2*dt*1000;
    }
    this.previous={x,at,speed:this.velocity};
    if(f==='squat'&&!this.cycle&&x<=ready&&!v.provisional)
      this.readySamples.push({at,v});
    // Deviation geometry for the review: one row per observed squat frame.
    if(f==='squat'&&this.options.formReview&&!v.provisional&&points?.length){
      const row=squatFrame(points,aspect,this.standForm);
      if(row){
        this.formRows.push(row);
        if(!this.cycle){
          if(this.base&&x<=ready)this.standForm=row;
          if(this.formRows.length>4)this.formRows.splice(0,this.formRows.length-4);
        } else if(this.formRows.length>600)this.formRows.shift();
      }
    }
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
      // Between cycles the person may step or turn. A ready pose that keeps another distance,
      // tilt or place for a moment becomes the new baseline instead of a false departure.
      const moved=Math.abs(Math.log(v.L/this.base.L))>.14||Math.abs(v.tilt-this.base.tilt)>15||Math.abs(v.hipX-this.base.hipX)>.3*v.L;
      this.driftAt=moved&&x<depart?this.driftAt??at:null;
      if(this.options.rebase&&this.driftAt!==null&&at-this.driftAt>=400){
        this.base={...v,value:useDrop?0:x};this.readySamples=[];this.driftAt=null;this.clearSignal();
        // Another distance to the camera rescales every hip height seen so far.
        if(useDrop){this.standHip=v.hip;this.standLevels=[null,null];this.hipWindow=[[],[]];this.flat=null;}
      }
      if(x<depart)this.readyEnd=at;
      if (x < depart) return {
        phase: '起始姿势就绪',
        cue: 'ready'
      };
      this.cycle = {
        start: this.readyEnd??at,
        flowFrames:0,missing:0,confirmed:0,
        // A stale standing pose (e.g. after walking toward the camera) is not a descent. By the
        // drop signal the top is the tallest of the near-standing samples, not the oldest: a slow
        // squat may have begun before it left the ready band.
        top:useDrop&&this.readySamples.length?this.readySamples.reduce((a,r)=>r.v.hip>a.v.hip?r:a).v:(this.readySamples[0]?.v||this.base),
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
        stillSince: null,
        turnAt: null,
        reminded: false,
        pausedReturn: false,
        bridged: 0,
        formFrom: Math.max(0,this.formRows.length-2),
        side: selected
      };
    }
    let c = this.cycle;
    if(predicted)c.bridged++;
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
      const top=c.top,hipDown=v.hipY-top.hipY,shoulderDown=v.shoulderY-top.shoulderY;
      // Both the hip and the shoulder go down and come back: a step or a kick moves the hip alone.
      // By the drop signal the hip's fall is already known to be a squat's, so the shoulder only
      // has to follow it; absolute torso fractions would drop the shallowest repetitions.
      c.jointTravel+=useDrop?x>start&&shoulderDown>.5*hipDown:hipDown>.12*top.L&&shoulderDown>.14*top.L&&x>start;
    }
    if (excursionEvidence(f, this.base, v, this.projection==='drop'?x:undefined, minRange)){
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
    const roomMax=ratio.has(f) ? minRange*.75 : Math.min(13,minRange*.75);
    const band=Math.min(Math.max(ready-this.base.value,roomMax*.5),roomMax);
    // The last degrees of a return are the slowest, so a deep cycle earns a little more room before the top.
    const room=this.options.returnMode==='dynamic'&&!ratio.has(f)?Math.min(band*.5,Math.max(0,c.peak-goal)*.2):0;
    const level=this.base.value+band+room;
    const returned = !v.provisional && (upright||x <= level);
    if (!returned) {
      c.returned = null;
      // Standing still short of the top for a while gets one reminder. The cycle stays open,
      // so someone who pauses and then finishes still gets the repetition. A pause on the way
      // up counts from the moment the movement came to rest; a pause low down waits 1.3 s, so
      // that a brief hold at the bottom stays unremarked.
      const calm=Math.abs(this.velocity)<(band+room)/.8;
      if(this.options.incompleteReturn&&c.turnAt===null&&calm&&x>this.base.value+minRange)c.turnAt=at;
      const still=this.options.incompleteReturn&&calm&&x>level+band*.5&&(x<.5*c.peak||at-(c.turnAt??c.peakAt)>=1300);
      c.stillSince=still?c.stillSince??at:null;
      if(c.stillSince!==null&&at-c.stillSince>=700&&!c.reminded){
        c.reminded=true;
        return {phase:'请回到起始姿势后再继续',cue:f+'_return',incomplete:true};
      }
      // Time the signal needs to reach the level at its present speed. The next sample may confirm on it.
      this.arrival=this.velocity<-(band+room)/.5?(x-level)/-this.velocity*1000:Infinity;
      return {
        phase: x < c.peak - (ratio.has(f) ? minRange*.6 : Math.min(9,minRange*.65)) ? '返回起始姿势' : '动作进行中',
        cue: error&&c.bad[error]>=4 && c.bad[error]/c.observed>=.3 ? error : 'moving'
      };
    }
    if(c.returned===null)c.returned=at;
    // Hold a second sample, or confirm at once when the previous sample's motion already
    // predicted arrival. The hold follows the frame period instead of a fixed 110 ms.
    const dwell=this.options.returnMode==='dynamic'?Math.min(110,Math.max(45,.9*(this.period||110))):110;
    const expected=this.options.returnMode==='dynamic'&&c.returned===at&&this.arrival<=1.6*(this.period||110);
    if(at-c.returned<dwell&&!expected) return {
      phase: '返回起始姿势',
      cue: 'moving'
    };
    this.arrival=Infinity;
    this.cycle = null;
    this.readyEnd=at;
    const range = c.peak - this.base.value;
    // A confirmation is not a standing pose: by the drop signal the baseline stays the standing
    // reference itself, so the return level of the next repetition is the same as of this one.
    this.base = {
      ...v,
      value: useDrop?0:x
    };
    this.side = null;
    this.clearSignal();
    // A finished cycle that is not counted says why, for the replay evaluation.
    const discarded={start:c.start,end:at,peak:c.peak,range,good:c.good,confirmed:c.confirmed,jointTravel:c.jointTravel,missing:c.missing,observed:c.observed};
    if(f==='squat'&&c.jointTravel<2)return {phase:'等待肩髋同步下移',cue:'ready',discarded:{...discarded,why:'travel'}};
    if(at-c.start>=400 && range>=minRange && (c.good<2||!c.confirmed))return {phase:'检查机位与动作配合',cue:'framing',incomplete:true,discarded:{...discarded,why:'unconfirmed'}};
    if (at - c.start < 400 || range < minRange) return {
      phase: '等待下一次',
      cue: 'ready',
      discarded:{...discarded,why:at-c.start<400?'short':'range'}
    };
    const near=Math.abs(c.peak-goal)<margin;
    // The geometry of the squat, read against the person's own earlier repetitions. The models
    // were fitted on the plain squat; the loaded variants keep the fixed rules.
    const form=this.exercise==='squat'&&this.options.formReview?this.formEvidence(c.formFrom,this.projection==='drop'?+(c.peak/DROP_SCALE).toFixed(4):null):undefined;
    if(form)this.formReference.observe(form);
    // Only a deviation whose viewing range is confirmed can become a correction; without a view
    // estimate the score stays in the review.
    const scored=(form?.review?.checks||[]).filter(c=>c.status==='scored');
    const shallow=scored.find(c=>c.error==='ERR_SHALLOW_SQUAT');
    // Depth by the person's own habit once their reference exists, by the fixed rule before it.
    const depth = shallow ? (shallow.verdict==='likely'?'fail':'pass')
      : near && (c.observed<6 || (this.projection!=='drop'&&!frame.world?.length)) ? 'unknown' : c.peak>=goal ? 'pass':'fail';
    const ruleError = Object.entries(c.bad).sort((a, b) => b[1] - a[1]).find(([, n]) => n >= 2 && n / c.observed >= .18)?.[0] || null;
    // A trained deviation is a correction only when its model says "likely" and transfers well
    // enough to accuse; the rest stay in the review. The rules of the image win over it.
    const likely=depth!=='fail'&&!ruleError&&scored.filter(c=>c.flag&&c.verdict==='likely'&&c.error!=='ERR_SHALLOW_SQUAT').sort((a,b)=>b.score-a.score)[0];
    const qualityError = ruleError || likely?.cue || null;
    // The reference trajectories are knee angles; they say nothing about a hip drop.
    const trend=this.projection==='drop'?null:compare(c.series,f);
    // A synthetic reference cannot independently invalidate a completed rep. Tag a review event.
    const coordination=trend && trend.channels>=2 && c.observed>=9 && trend.ncc<.55;
    const warning=c.pausedReturn?'squat_return':depth!=='pass'||qualityError?null:!c.missing&&['squat','pushup'].includes(f)&&c.peakAt-c.start<370 ?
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
          // Depth belongs to the person-relative model once it has scored the repetition; the
          // knee-angle review against the set's own history covers the repetitions before that.
          review:this.exercise==='squat'&&c.missing<=.25*c.observed&&!shallow?this.depthWindow.update(c.depth):null,
          activity:this.reviewWindow.review(this.exercise,{start:c.start,turn:c.peakAt,end:at}),
          metric,calibrated:goal!==defaultGoal,hipDrop:this.projection==='drop'?+(c.peak/DROP_SCALE).toFixed(4):undefined,
          issueMs:depth==='fail'?Math.round(c.peakAt):qualityError?(c.locations[qualityError]?.[Math.floor(c.bad[qualityError]/2)]??Math.round(c.peakAt)):warning?Math.round(c.peakAt):null,
          trend,turnMs:Math.round(c.peakAt),outMs:Math.round(c.peakAt-c.start),backMs:Math.round(at-c.peakAt),
          intervals:Object.fromEntries(Object.entries(c.locations).map(([key,list])=>[key,list.reduce((segments,t)=>{
            if(!segments.length||t-segments.at(-1)[1]>200)segments.push([t,t]);else segments.at(-1)[1]=t;
            return segments;
          },[])])),
          flowFrames:c.flowFrames,missingFrames:c.missing,issues:c.bad,maxOffset:c.worst,warning,
          confirmMs:Math.round(at-c.returned),bridgedFrames:c.bridged,
          viewAngle:this.viewEstimate?.confidence>=.5?+this.viewEstimate.angle.toFixed(1):null,
          form,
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
