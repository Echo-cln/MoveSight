import {depthSample} from './depth-features.mjs';
import {DepthWindow} from './depth.mjs';
import {ActivityWindow} from './temporal.mjs';
import {thresholds} from './thresholds.mjs';
import {extra,variants,ratio,extraMeasure,extraIssue,extraTravel,TILT_LIMIT} from './profiles.mjs';
import {SparseFlow} from './flow.mjs';
import {compare} from './trend.mjs';
import {LandmarkSmoother,LandmarkTracks,OneEuroVector} from './smoothing.mjs';
import {viewAngle} from './view.mjs';
import {squatFrame,squatSummary} from './squat-form.mjs';
import {raiseFrame,raiseSummary} from './arm-form.mjs';
import {formReview,formWarmup,FORM_ERRORS,FORM_WEIGHTS} from './form-review.mjs';
import {SessionReference,REFERENCE_FEATURES} from './form-calibration.mjs';
/* MoveSight desktop 0.18.0: exercise-specific 2-D pose cycles.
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
// The level a wrist hangs at between repetitions of a shoulder extension: the middle of the
// lower half of the readings. A tenth of them, the raise's hanging level, is here a single low
// outlier or a trunk that leaned for a moment, and every reading after it would sit above it.
function hangLevel(values) {
  const middle = quantile(values, .5), low = values.filter(v => v <= middle + .05);
  return low.length ? quantile(low, .5) : null;
}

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
export function measure(frame, exercise, side, c = .55, view = "side", elbowOptional = false, wristMin = .35) {
  const f = family(exercise),
    p = frame.points,
    aspect = frame.aspect;
  if (!Number.isFinite(aspect) || aspect <= 0) return null;
  if(extra[f])return extraMeasure(f,frame,side,c,isVisible,angle,len,tilt,lineOffset,elbowOptional,wristMin);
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
//   formReview       keep per-frame deviation geometry (squat, lateral raise) and score it when a
//                    repetition ends
//   squatSignal      'knee' drives the squat by the knee angle, 'drop' by the hip's fall. The
//                    knee angle needs the side of the leg; from the front it depends on depth
//                    estimates. The hip's height above the ankle reads the same from anywhere.
//   armSignal        'angle' drives the lateral raise by the projected arm angle, 'rise' by how
//                    far the wrist has risen above its hanging level. The angle follows the arm
//                    seen best, which from the front is the one still hanging, and needs the elbow.
//                    The rise follows the rising wrist from anywhere and gets on without the elbow.
//   wristVisibility   the visibility from which the wrist is read for that rise (.35). Lower, a
//                    wrist hidden behind the body still counts where the pose model keeps
//                    tracking it; see docs/优化记录_V0.17.md for what that costs and gains.
//   extensionFace    a cycle of the shoulder extension that carries the wrist away from where the
//                    face points is a repetition seen after the person turned, and not the swing
//                    forward, whatever its size (pose-coach.mjs EXTENSION_FACE). Off in the
//                    release: see the note with releaseOptions.
export const coachDefaults = {smooth:false, kalman:false, metricFilter:'ema', returnMode:'fixed', incompleteReturn:false, autoView:false, rebase:false, worldBelow:90, formReview:false, squatSignal:'knee', armSignal:'angle', wristVisibility:.35, extensionFace:false};
// What the 0.17 application ships with, chosen by replaying the annotated recordings of the
// training data (15 squat recordings, 5 people, 3 cameras, 1662 squats; 15 arm abduction
// recordings, 1668 raises) with each technique on and off (tests/replay.mjs); see
// docs/优化记录_V0.17.md for the measurements.
//   squatSignal 'drop'     counts 99.5% of the annotated squats at every viewing angle from 0 to
//                          90 degrees, where the knee angle found 87% and 72% from the front
//   armSignal 'rise'       counts 92% of the annotated raises, where the projected angle found
//                          41%: every one from the two cameras that see the arm, seven in ten
//                          from the camera behind the body
//   returnMode 'dynamic'   confirms 100 ms sooner at 30 frames per second, 133 at 15, 200 at 10
//   kalman                 only acts when a joint is briefly hidden
//   Off: landmark smoothing (adds about 130 ms and loses repetitions), the One Euro metric
//       filter, rebase (loses repetitions)
//   extensionFace is left off as well. On the recordings it counts 13 more of the 1665 annotated
//       shoulder extensions (9 on the 45-degree camera, 4 on the arm's side) at one more counted
//       outside the annotations, but a repetition it saves waits for the next like it, which
//       moves the latency P95 from 34 to 66 ms on the arm's side and from 100 to 134 ms on the
//       45-degree camera, the misjudgment rate of that camera from 18.3 to 19.1%, and all of it
//       on two of the five people.
export const releaseOptions = {...coachDefaults, kalman:true, returnMode:'dynamic', incompleteReturn:true, formReview:true, squatSignal:'drop', armSignal:'rise'};
// A hip drop of 20% reads as the rule's 70 degrees: the drop of a leg flexed 70 degrees with
// the thigh at 45 and the shin at 25 degrees to vertical. Near the top the scale stays coarse
// on purpose: a degree of flexion moves the hip by a fraction of a percent, below the jitter.
export const DROP_SCALE = 350;
// Squat by the drop signal: a repetition starts at an 8.6% fall of the hip, so that even the
// clearly too shallow squats of the training data are counted and then marked as too shallow,
// while a shift of weight or a step does not start one.
export const SQUAT_DROP_RULE = [26, 30, 16, 70, 5];
// A lateral raise by the rise of the wrist. Hanging, the wrist is a little over a torso length
// below the shoulder; level with it, it has risen by exactly that, whatever the person's
// proportions and whatever the viewing direction. The rise is read as a share of that way: 0
// hanging, 250 level with the shoulder, 500 overhead. The share follows the wrist's height in a
// straight line: near hanging, an arm that sways by a thirtieth of the torso moves it by eight
// units, where the arm's angle, read from the cosine, would move by fourteen degrees and keep a
// finished repetition from closing.
export const RAISE_SCALE = 250;
// Without a usable hanging level the rise itself serves, a torso length reading as 80.
export const RISE_SCALE = 80;
export const armSwing = (rise, rest) => rest<=-.4 ? RAISE_SCALE*Math.max(0,1-rise/rest) : RISE_SCALE*Math.max(0,rise-rest);
// Lateral raise by the rise signal. A repetition starts at 18% of the way up and is one from 30%:
// on the labelled raises the lowest too low one reached 44%, while arm movements between the
// blocks that nobody would call a raise stay under it. The arm is back when it hangs within 5% of
// the level it started from, as the annotation of the training data ends a repetition. The fixed
// rule asks only for the shoulder's level, a wrist risen by about the distance it hangs (94%, give
// or take six): on the labelled raises a correct raise reaches a median of 180% of the way and a
// too low one 140%, but one person's correct raises sit below another's too low ones, so what is
// low for a person is left to their own reference. An arm that is back within 800 ms has been
// swung or jerked, not raised: a repetition takes well over a second up and down.
export const RAISE_RISE_RULE = [26, 45, 75, 235, 12, 800];
// A shoulder extension by how far the wrist has risen above where it hangs, in thousandths of a
// torso length (profiles.mjs keeps the rule). The hanging level is kept like the raise's. The
// wrist's height is read against the shoulder, so it shows alike from the side of the arm, from
// straight ahead, where the arm swings into the depth, and at any angle between; from the other
// side of the body the arm is behind the trunk and out of sight.
export const EXTENSION_SCALE = 1000;
// An extension goes backwards. Seen from the side of the arm, the lift carries the wrist to one
// side of where it hangs and the swing forward that may follow a repetition to the other; a
// cycle that goes sideways by a tenth of the torso (EXTENSION_REACH) and by a share of its own
// rise (EXTENSION_SHARE) is seen from far enough to the side to tell, and the repetitions say
// which of the two ways is backwards. From straight ahead both look the same; there the minimum
// rise of the rule (profiles.mjs) keeps the smaller swings out.
const EXTENSION_REACH = 100, EXTENSION_SHARE = .6, EXTENSION_SHARE_PEAK = .5;
// Seen from the side, a repetition carries the wrist away from where the face points and the swing
// forward towards it. Where the nose sits this far (in trunk lengths) from the middle of the
// shoulders, that says which way is backwards in the picture without asking the repetitions seen
// before, which may have been made with the person standing another way round. From in front the
// nose sits over the middle of the shoulders and nothing is said.
const EXTENSION_FACE = .08;
// How soon after a held cycle a second one on the same arm must end for both to count.
const EXTENSION_SWITCH_MS = 10000;
// How far above the shoulder line (in torso lengths) a wrist of another arm may get before its
// cycle is a gesture: on the recordings no correct extension took the wrist above the line at all.
const EXTENSION_SHOULDER = .05;
// How long a cycle of the shoulder extension waits for a wrist that went out of sight while its
// arm was still up: seen from in front, the wrist passes behind the trunk for up to a second at
// the top of a repetition and is seen again on the way down; from the other side of the body it
// is not seen again until the arm hangs, if at all, and the cycle is let go. Up to
// EXTENSION_QUIET_MS that is a moment of the repetition and nothing is said.
const EXTENSION_HIDDEN_MS = 2000, EXTENSION_QUIET_MS = 700;
// What the person is told when the arm stays out of sight.
const EXTENSION_BEHIND = '手臂被身体挡住 · 请移到抬起手臂的一侧拍摄';
// A wrist seen again after longer than this may be guessed at for a frame or two: its return
// holds for as long again before it counts.
const EXTENSION_GAP_MS = 250;
// The deviations of the shoulder extension, each read on a repetition as the middle of its upper
// half and against the trunk and the arm as they hang between repetitions
// (docs/优化记录_V0.18.md), from the camera on the side of the arm unless said otherwise:
//   FOLD       the wrist closer to the shoulder than 96% of the arm's length, where the arm lies
//              in the picture (SPAN of the thigh): 46 of 55 labelled bent arms, none of 267 correct.
//   LEAN       the shoulders ahead of the hips by a tenth of the trunk, towards the side the arm
//              does not go: 43 of 54, none correct.
//   TURN       the shoulders showing a fifth of the trunk wider than when hanging: 17 of 50. From
//              the front half, where the shoulders show .7 of the trunk wide when hanging
//              (TURN_FRONT), also the shoulders turned 15 degrees (TURNED) against the hips in the
//              world landmarks (profiles.mjs shoulderTurn): with it 20 of 46 rotations are caught
//              on the 45-degree camera (3 by the widening alone) and 34 of 51 on the arm's side
//              (23), none correct; left out one person at a time, the threshold comes out at
//              10-15 degrees and at most 3 of 227 correct ones are accused. From further round
//              the side the hips' axis is read from depth alone and one person's correct
//              repetitions turn by 15-22 degrees, so there it is not read.
//   SHRUG      the ear or the nose .15 of the thigh closer to the working shoulder than when
//              hanging, unless the trunk leans (LEAN), which brings the head down as well: 35 of
//              55 labelled, 1 of 267 correct; at .10 it would be 42, but 54 correct ones too.
//   OUT        the wrist carried half the trunk sideways of where it hangs, seen where the
//              shoulders show .6 of the trunk wide (WIDE), i.e. from the front: straight back the
//              arm leaves the picture plane there and shows no such travel. 11 of the 18 labelled
//              ones that showed the shoulders that wide, none correct.
const EXTENSION_FOLD = .96, EXTENSION_SPAN = .4, EXTENSION_LEAN = .1, EXTENSION_TURN = .2, EXTENSION_SHRUG = .15, EXTENSION_OUT = .5, EXTENSION_WIDE = .6;
const EXTENSION_TURNED = 15, EXTENSION_TURN_FRONT = .7;
// The keys of the hanging posture that the rules compare with (profiles.mjs trunkGeometry,
// shoulderTurn).
const EXTENSION_REST = ['lean','width','ear','nose','turn'];
// How long a wrist that was about to hang must stay out of sight before its repetition is closed
// on the last reading.
const UNSEEN_RETURN_MS = 300;
// The shortest repetition closed that way, from the moment its cycle began to the closure.
const RAISE_UNSEEN_MIN_MS = 400;
// The elbow's angle in the image bends with the viewing direction: from the side the fixed elbow
// rule fires on one straight raise in twenty, and on the recordings a bent one shows a fold of
// the arm of a fifth (arm-form.mjs). The raise's general control cue therefore stands with a
// fold like that, or with a trunk that turned; without a fold to read it stands as before.
export const RAISE_FOLD_CONFIRM = .2;
// The error code of the training data that says a repetition did not go deep enough, by family.
const DEPTH_ERROR={squat:'ERR_SHALLOW_SQUAT',lateralRaise:'ERR_LOW_ABDUCTION'};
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
    // The deviation models of this exercise family: the shipped ones unless an evaluation passes
    // its own. A family without a table is never reviewed and keeps no reference.
    this.formModels = this.options.formWeights ?? FORM_WEIGHTS[this.f] ?? null;
    // The models were fitted on the plain squat and the plain raise; variants keep the fixed rules.
    this.formReviewed = !!this.formModels && exercise===this.f;
    // Lives for the whole session: a gap in tracking must not cost the person their reference.
    this.formReference = new SessionReference(formWarmup(this.formModels), REFERENCE_FEATURES[this.f] || []);
    this.metricFilter = new OneEuroVector(1, METRIC_SMOOTHING);
    this.velocity = 0;
    this.period = null;
    this.viewEstimate = null;
    // The hanging level of each wrist, for the whole session; for the shoulder extension also
    // where each wrist hangs sideways, and which way the repetitions go.
    this.restRise=[null,null];this.riseWindow=[[],[]];
    this.restSide=[null,null];this.back={way:0,peak:0};
    // How the trunk and each arm hang between repetitions, for the extension's deviation rules.
    this.trunkRest=[null,null];this.trunkWindow=[[],[]];
    // A repetition held until the next one like it, and held ones to give out.
    this.pending=null;this.queue=[];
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
    this.restRise=[null,null];this.riseWindow=[[],[]];this.riseFlat=null;
    this.restSide=[null,null];
    this.pending=null;this.trunkWindow=[[],[]];
    this.clearSignal();
  }
  reset() {
    this.reviewWindow=new ActivityWindow();
    this.depthWindow=new DepthWindow();
    this.readySamples=[];
    this.side = null;
    this.projection=null;this.readyEnd=null;this.standHip=null;this.standLevels=[null,null];this.hipWindow=[[],[]];this.flat=null;
    // The hanging level of the wrist is a proportion of the body: it outlives a gap in tracking.
    this.riseFlat=null;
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
  // Deviation geometry of the repetition that just ended, scored against the person's own earlier
  // repetitions and inside the viewing range where each deviation can be seen. The score is a
  // review note: only a "likely" deviation of a model marked to flag becomes a correction.
  // `from` is the first buffer row that belongs to the repetition, `swing` the depth reading of
  // the counter (the squat's hip drop, the raise's arm swing), `side` the raising arm.
  formEvidence(from = 0, swing = null, side = null) {
    const rows = this.formRows.slice(from);
    let summary;
    if(this.f==='lateralRaise') summary = raiseSummary(rows.map(r => r?.[side??1]), this.standForm?.[side??1], swing);
    else {
      summary = squatSummary(rows, this.standForm);
      if(swing!==null)summary.drop=swing;
    }
    const angle = this.viewEstimate?.confidence >= .5 ? +this.viewEstimate.angle.toFixed(1) : null;
    const relative = this.formReference.relative(summary);
    return {...summary, viewAngle: angle, reference: relative?.repetitions||0,
      review: formReview(summary, angle, relative, this.formModels, FORM_ERRORS[this.f] || [])};
  }
  // One row of deviation geometry for a frame: the squat's, or one per arm for the lateral raise,
  // each measured against that arm's hanging posture. The world landmarks serve the raise's head
  // offset, which the image does not show the same way from every camera.
  formRow(points, aspect, world) {
    return this.f==='lateralRaise' ? [0,1].map(side=>raiseFrame(points,aspect,this.standForm?.[side],side,world)) : squatFrame(points,aspect,this.standForm);
  }
  // Whether the raise's general control cue stands for a cycle: the elbow's angle in the image
  // is confirmed by a fold of the raising arm, or the trunk turned from the starting pose.
  controlStands(c){
    const folds=this.formRows.slice(c.formFrom).map(r=>r?.[c.side]?.straight).filter(Number.isFinite);
    return !folds.length||Math.max(...folds)>=RAISE_FOLD_CONFIRM||c.series.some(([, , t])=>Math.abs(t-c.series[0][2])>TILT_LIMIT);
  }
  // How far a wrist has risen from where it hangs, in thousandths of a torso length: nothing
  // before its hanging level is known. The rise is negative hanging and 0 level with the shoulder.
  wristBack(rise,side){
    const rest=this.restRise[side];
    return rest!==null&&Number.isFinite(rise)?EXTENSION_SCALE*Math.max(0,rise-rest):null;
  }
  // One frame's readings for the extension's deviation rules, against the hanging posture of the
  // same arm (trunkGeometry in profiles.mjs): what cannot be read is NaN.
  extensionReading(v,side){
    const g=v.trunk,r=this.trunkRest[side]||{},gap=(a,b)=>Number.isFinite(a)&&Number.isFinite(b)?a-b:NaN;
    const near=[gap(g.ear,r.ear),gap(g.nose,r.nose)].filter(Number.isFinite);
    return {
      straight:g.span>=EXTENSION_SPAN?g.straight:NaN,
      lean:this.back.way?gap(g.lean,r.lean)*-this.back.way:NaN,
      width:gap(g.width,r.width),
      near:near.length?Math.max(...near):NaN,
      travel:Number.isFinite(v.side)?v.side-(this.restSide[side]??v.side):NaN,
      wide:r.width,
      turn:gap(g.turn,r.turn)
    };
  }
  // The extension's deviations judged on the repetition as a whole: the middle reading of the
  // frames of its upper half, since single frames move too much to tell a shoulder that rose
  // from one that was read a little high. The rules stand in the order in which one deviation
  // explains another (a bent arm, a turning or leaning trunk bring the shoulder up to the head
  // as well): the first that holds is the correction, the others that hold stay among the issues.
  extensionVerdict(c){
    const top=c.readings.filter(r=>r.x>=.5*c.peak);
    if(top.length<2)return;
    const mid=k=>quantile(top.map(r=>r[k]).filter(Number.isFinite),.5);
    const read={straight:mid('straight'),lean:mid('lean'),width:mid('width'),near:mid('near'),travel:mid('travel'),wide:mid('wide'),turn:mid('turn')};
    const rules=[
      ['shoulderExtension_bent',r=>r.straight<EXTENSION_FOLD],
      ['shoulderExtension_turn',r=>r.width>=EXTENSION_TURN||r.wide>=EXTENSION_TURN_FRONT&&Math.abs(r.turn)>=EXTENSION_TURNED],
      ['shoulderExtension_torso',r=>r.lean>=EXTENSION_LEAN],
      ['shoulderExtension_side',r=>r.wide>=EXTENSION_WIDE&&Math.abs(r.travel)>=EXTENSION_OUT],
      ['shoulderExtension_shoulder',r=>!(r.lean>=EXTENSION_LEAN)&&r.near>=EXTENSION_SHRUG]
    ];
    // The first rule that holds on the middle reading is the correction; every rule that holds
    // is among the issues, counted on the frames of its own that show it.
    for(const [id,holds] of rules){
      if(!holds(read))continue;
      const hits=top.filter(holds);
      c.verdict??=id;
      c.bad[id]=Math.max(c.bad[id]||0,hits.length);
      (c.locations[id]??=[]).push(...hits.map(r=>Math.round(r.at)));
    }
    c.extension=Object.fromEntries(Object.entries(read).map(([k,value])=>[k,Number.isFinite(value)?+value.toFixed(3):null]));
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
    // A repetition held until the next one like it (confirmChange) is given out before this frame.
    if(this.queue.length)return this.queue.shift();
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
    if(f==='squat' && this.projection==='front'&&!frame.world?.length&&points?.length){
      if(!this.options.autoView)return {phase:'兼容模式请改为侧面',cue:'side'};
      this.startOver(this.view);
    }
    // Between cycles, read the body's yaw: it tells which rules can see anything at all,
    // decides whether the knee can be taken in the image plane, and restarts the baseline
    // whenever that decision changes. A frame may state its viewing angle instead.
    if((f==='squat'||this.formReviewed)&&points?.length&&!this.cycle){
      const estimate=Number.isFinite(frame.viewAngle)?{angle:frame.viewAngle,confidence:1,basis:'given'}:viewAngle(points,frame.world);
      if(estimate.confidence>=.4)this.viewEstimate=estimate;
    }
    if(!drop&&this.options.autoView&&f==='squat'&&this.viewEstimate?.confidence>=.5&&!this.cycle){
      const wanted=Math.abs(this.viewEstimate.angle)<this.options.worldBelow&&frame.world?.length>=29?'front':this.view;
      if(this.projection&&wanted!==this.projection)this.startOver(wanted);
    }
    const source=this.smoother?this.smoother.smooth(frame):frame;
    // A lateral raise read by the wrist's rise, and a shoulder extension, get on without the elbow.
    const extension=f==='shoulderExtension',riseMode=extension||f==='lateralRaise'&&this.options.armSignal==='rise';
    const obs=S.map((_,i)=>measure(source,this.exercise,i,this.confidence,this.projection||this.view,riseMode,this.options.wristVisibility));
    let predicted=false;
    // Between repetitions the arm that has done them so far is read if it is seen, else whichever
    // is seen better.
    const preferred=this.side??(extension&&this.arm!==undefined&&obs[this.arm]?this.arm:undefined)??((obs[1]?.confidence>(obs[0]?.confidence??-1))?1:0);
    let selected = preferred, v = obs[selected];
    // Before departure, alternating lunge/deadbug may select the side actively moving, but never switch mid-rep.
    if (!this.cycle && this.base && ['lunge', 'deadbug','mountainClimber'].includes(f)) {
      let alternate = obs[1 - selected];
      if (alternate && v && alternate.value > v.value + (f === 'lunge' ? 12 : 8)) {
        selected = 1 - selected;
        v = alternate;
        this.clearSignal();
      }
    }
    // One arm lifted while the other hangs: follow the rising wrist, whichever is seen better. An
    // arm swung back may be the one behind the trunk, whose wrist is guessed at where it is not
    // seen: for the extension the other arm has to be seen well and to have risen from its own
    // hanging level, and higher than the one read.
    if(!this.cycle&&this.base&&riseMode){
      const alternate=obs[1-selected];
      if(alternate&&Number.isFinite(alternate.rise)){
        // The raise compares the two wrists' heights; the extension their rises from their own
        // hanging levels, and asks for the other wrist to be seen well.
        const other=extension?this.wristBack(alternate.rise,1-selected):alternate.rise,
          here=extension?(this.wristBack(v?.rise,selected)??0):(Number.isFinite(v?.rise)?v.rise:-Infinity),
          higher=extension?other!==null&&other>=80&&other>here+60&&source.points?.[15+(1-selected)]?.visibility>=.6:other>here+.08;
        if(higher){
          selected=1-selected;
          v=alternate;
          this.clearSignal();
        }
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
      const candidate=bridge&&measure(bridge,this.exercise,selected,this.confidence,this.projection,riseMode,this.options.wristVisibility);
      if(candidate){v=candidate;v.provisional=true;predicted=true}
    }
    const down=['squat','lunge','pushup','deadlift'].includes(f), up=['bridge','press','curl','calf','row','lateralRaise','shoulderExtension'].includes(f);
    const roi=f==='pushup'?[11,12]:['press','curl','row','lateralRaise','shoulderExtension'].includes(f)?[15,16]:[23,24];
    const hint=this.flow.update(frame.video,points,roi,!!v,at,down?1:up?-1:0);
    if (!v) {
      this.lastHold=null;
      if(this.cycle)this.cycle.missing++;
      if(this.cycle && this.last!==null && at-this.last<=250 && hint){
        this.cycle.flowFrames++;
        return {phase:'短时追踪 · '+hint,cue:'moving',low:true,flow:hint};
      }
      const low=!!this.cycle && this.last!==null&&at-this.last<=250&&!!(down||up);
      // A wrist that was about to hang when it went out of sight, and has stayed there, has gone
      // down behind the body: an arm raised on the far side is seen again only once it is up.
      // The repetition is closed on its last reading and says so.
      const last=this.cycle?.riseReading;
      if(riseMode&&last&&at-last.at>=UNSEEN_RETURN_MS&&last.arrival<=1.6*(this.period||110))
        return this.settle(this.cycle,at,{...last,frame,points,aspect,useRise:true,unseen:true});
      if(trunkVisible&&at-this.last<=650){
        return {phase:'脚踝暂不可见 · 保留进度',cue:'framing',low};
      }
      // An arm swung back goes behind the trunk in the picture from in front of the person and
      // from the camera on its other side. Seen in front, the wrist is out of sight while the arm
      // is up and is seen again as it comes down: the cycle waits for it. From the other side it
      // is not seen again until the arm hangs, if at all: after a while the cycle is let go and
      // the person is told to move the camera.
      const hidden=extension&&points?.length&&[j.s,j.h].every(i=>isVisible(points[i],this.confidence))&&!isVisible(points[j.w],this.options.wristVisibility);
      const unseen=extension&&this.cycle?at-(this.cycle.lastSeen??this.cycle.start):at-this.last;
      if(extension&&this.cycle&&hidden&&unseen<=EXTENSION_HIDDEN_MS)
        return unseen<EXTENSION_QUIET_MS?{phase:'手腕暂被遮挡 · 继续完成动作',cue:'moving',low}:{phase:EXTENSION_BEHIND,cue:'framing',low};
      if (this.last === null || at - this.last > 350) this.reset();
      return {
        phase: hidden?EXTENSION_BEHIND:'等待关键点',low,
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
    // A lateral raise read by the rise of the wrist above its hanging level; a shoulder extension
    // by the same rise, in torso lengths.
    const useRise=riseMode&&Number.isFinite(v.rise);
    const [ready, start, minRange, defaultGoal, margin, minMs=400] = this.projection==='drop'?SQUAT_DROP_RULE:useRise&&!extension?RAISE_RISE_RULE:RULE[f];
    const metric=ratio.has(f)?'torso_ratio':this.projection==='drop'?'hip_drop':extension?'wrist_back':useRise?'wrist_rise':f==='squat'&&this.projection==='front'?'world_flexion':'projected_angle';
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
    // The rise of the wrist is measured against the shoulder, so the distance to the camera and a
    // turn of the body do not matter; only the hanging level has to be found. It is the lowest the
    // wrist has been between repetitions of the last three seconds. A hold at the top, however
    // long, never becomes the level the arm hangs from, and a repetition that has begun keeps the
    // level it began with. A pose held level for 700 ms near that level is the hanging pose from
    // then on, so an arm that was kept half raised is not mistaken for a slow raise.
    if(useRise){
      const windows=[0,1].map(side=>{
        const o=side===selected?v:obs[side],w=this.riseWindow[side]=this.riseWindow[side].filter(s=>at-s.at<=3000);
        if(o&&Number.isFinite(o.rise)&&!(side===selected&&v.provisional)&&!this.cycle)w.push({at,rise:o.rise,sideways:o.side});
        return w;
      });
      if(!v.provisional){
        if(!this.riseFlat||this.riseFlat.side!==selected||v.rise<this.riseFlat.low-.04||v.rise>this.riseFlat.high+.04)this.riseFlat={side:selected,since:at,low:v.rise,high:v.rise,samples:[]};
        const flat=this.riseFlat,since=at-flat.since;
        flat.samples.push({at,rise:v.rise});flat.low=Math.min(flat.low,v.rise);flat.high=Math.max(flat.high,v.rise);
        if(since>=700&&v.rise<=(this.restRise[selected]??v.rise)+.15){
          windows[selected].splice(0,windows[selected].length,...flat.samples);
          if(this.cycle)this.cycle.pausedReturn=true;
        }
      } else this.riseFlat=null;
      this.restRise=[0,1].map(side=>{
        const w=windows[side],values=w.map(s=>s.rise);
        const rest=w.length>=3&&at-w[0].at>=400?(extension?hangLevel(values):quantile(values,.1)):null;
        return rest??this.restRise[side]??null;
      });
      // Where each wrist hangs sideways: the middle of where it sat between repetitions while it
      // hung, that is within .05 of the hanging level. An arm at rest sways forward and back, and
      // a swing forward held for a moment is above the level and left out.
      if(extension)this.restSide=[0,1].map(side=>{
        const hang=this.restRise[side];
        if(hang===null)return this.restSide[side]??null;
        const w=windows[side].filter(s=>Number.isFinite(s.sideways)&&Math.abs(s.rise-hang)<=.05);
        return w.length>=3&&at-w[0].at>=400?quantile(w.map(s=>s.sideways),.5):this.restSide[side]??null;
      });
    }
    const raw=useDrop?DROP_SCALE*Math.max(-.2,(this.standHip-v.hip)/this.standHip):extension?this.wristBack(v.rise,selected)??0:useRise?armSwing(v.rise,this.restRise[selected]??v.rise):v.value;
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
    // How the trunk and each arm hang, for the extension's deviation rules: the middle of the last
    // three seconds' readings of an arm that hangs below the ready line. Both arms are read, as
    // the one that will do the next repetition is not known before it moves. The readings outlive
    // a gap in tracking like the hanging level of the wrist.
    if(extension&&!this.cycle&&!v.provisional)for(const arm of [0,1]){
      const o=obs[arm];
      if(!o?.trunk||!Number.isFinite(o.rise)||(this.wristBack(o.rise,arm)??0)>ready)continue;
      const w=this.trunkWindow[arm]=this.trunkWindow[arm].filter(s=>at-s.at<=3000);
      w.push({at,...o.trunk});
      if(w.length>=3&&at-w[0].at>=400){
        const rest={};
        for(const k of EXTENSION_REST){const values=w.map(s=>s[k]).filter(Number.isFinite);if(values.length)rest[k]=quantile(values,.5);}
        this.trunkRest[arm]={...this.trunkRest[arm],...rest};
      }
    }
    if(f==='squat'&&!this.cycle&&x<=ready&&!v.provisional)
      this.readySamples.push({at,v});
    // Deviation geometry for the review: one row per observed frame. Kept rows of the ready pose
    // are its posture; a cycle keeps every row of its own.
    if(this.formReviewed&&this.options.formReview&&!v.provisional&&points?.length){
      const row=this.formRow(points,aspect,frame.world);
      if(row&&(f!=='lateralRaise'||row.some(Boolean))){
        this.formRows.push(row);
        if(!this.cycle){
          // An arm that is out of view keeps the hanging posture it had.
          if(this.base&&x<=ready)this.standForm=f==='lateralRaise'?row.map((r,side)=>r??this.standForm?.[side]??null):row;
          if(this.formRows.length>4)this.formRows.splice(0,this.formRows.length-4);
        } else if(this.formRows.length>600)this.formRows.shift();
      }
    }
    if (!this.base) {
      if (x > ready) this.readyAt = null;
      else this.readyAt ??= at;
      if (this.readyAt !== null && at - this.readyAt >= 180) this.base = {
        ...v,
        value: extension?0:x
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
        this.base={...v,value:useDrop||extension?0:x};this.readySamples=[];this.driftAt=null;this.clearSignal();
        // Another distance to the camera rescales every hip height seen so far.
        if(useDrop){this.standHip=v.hip;this.standLevels=[null,null];this.hipWindow=[[],[]];this.flat=null;}
        // A new place or pose gives the wrist another hanging level.
        if(useRise){this.restRise=[null,null];this.riseWindow=[[],[]];this.riseFlat=null;this.restSide=[null,null];this.trunkWindow=[[],[]];this.trunkRest=[null,null];}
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
        side: selected,
        lastSeen: null,
        reappeared: null,
        readings: [],
        faces: []
      };
    }
    let c = this.cycle;
    if(predicted)c.bridged++;
    // A cycle of the shoulder extension whose wrist has not been seen well for a while is let go.
    if(extension&&at-(c.lastSeen??c.start)>EXTENSION_HIDDEN_MS){
      this.reset();
      return {phase:EXTENSION_BEHIND,cue:'framing',low:true};
    }
    if(extension&&!v.provisional){
      if(c.lastSeen!==null&&at-c.lastSeen>EXTENSION_GAP_MS)c.reappeared=at;
      c.lastSeen=at;
    }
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
      // How far sideways of its hanging place the wrist is at the top, in thousandths of a torso length.
      if(extension)c.reach=EXTENSION_SCALE*((v.side??0)-(this.restSide[selected]??v.side??0));
    }
    // How high the wrist gets above the shoulder line in the cycle (0 level with it).
    if(extension&&!v.provisional)c.top=Math.max(c.top??-Infinity,v.rise);
    if(useRise&&!v.provisional)c.rise=Math.max(c.rise??-Infinity,v.rise-(this.restRise[selected]??v.rise));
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
    if(extension&&!v.provisional&&v.trunk)c.readings.push({x,at,...this.extensionReading(v,selected)});
    if(extension&&!v.provisional&&Number.isFinite(v.trunk?.face))c.faces.push(v.trunk.face);
    if (c.frames.length < 150 && (!c.frames.length || at - c.frames.at(-1)[0] >= 100)) c.frames.push(sample(points, at, aspect, this.confidence));
    const upright=f==='squat'&&c.peak>=goal&&x<=ready&&
      v.hipY<=c.top.hipY+.12*c.top.L&&v.shoulderY<=c.top.shoulderY+.12*c.top.L;
    // The room of a return is a share of the minimum except where the rule is in degrees, or in
    // torso lengths for the shoulder extension: a hanging wrist sways by a few hundredths.
    const roomMax=ratio.has(f) ? minRange*.75 : extension ? 40 : Math.min(13,minRange*.75);
    const band=Math.min(Math.max(ready-this.base.value,roomMax*.5),roomMax);
    // The last degrees of a return are the slowest, so a deep cycle earns a little more room before the top.
    const room=this.options.returnMode==='dynamic'&&!ratio.has(f)?Math.min(band*.5,Math.max(0,c.peak-goal)*.2):0;
    const level=this.base.value+band+room;
    // Time the signal needs to reach the level at its present speed. The next sample may confirm on it.
    const arrival=this.velocity<-(band+room)/.5?(x-level)/-this.velocity*1000:Infinity;
    if(riseMode&&!v.provisional)c.riseReading={at,x,v,goal,margin,minRange,defaultGoal,metric,minMs,arrival};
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
      this.arrival=arrival;
      const issue=error&&c.bad[error]>=4&&c.bad[error]/c.observed>=.3?error:null;
      return {
        phase: x < c.peak - (ratio.has(f)||extension ? minRange*.6 : Math.min(9,minRange*.65)) ? '返回起始姿势' : '动作进行中',
        cue: issue&&!(issue==='lateralRaise_control'&&!this.controlStands(c)) ? issue : 'moving'
      };
    }
    if(c.returned===null)c.returned=at;
    // Hold a second sample, or confirm at once when the previous sample's motion already
    // predicted arrival. The hold follows the frame period instead of a fixed 110 ms.
    const dwell=this.options.returnMode==='dynamic'?Math.min(110,Math.max(45,.9*(this.period||110))):110;
    const expected=this.options.returnMode==='dynamic'&&c.returned===at&&this.arrival<=1.6*(this.period||110);
    // The wrist of a shoulder extension seen again after a moment out of sight (EXTENSION_GAP_MS).
    if(extension&&c.reappeared!==null&&at-c.reappeared<EXTENSION_GAP_MS) return {
      phase: '返回起始姿势',
      cue: 'moving'
    };
    if(at-c.returned<dwell&&!expected) return {
      phase: '返回起始姿势',
      cue: 'moving'
    };
    return this.settle(c,at,{x,v,frame,points,aspect,goal,margin,minRange,defaultGoal,metric,useRise,minMs});
  }
  // Closes a finished cycle: counts it, or says why not. `reading` is the frame that confirmed
  // the return with the rule it was judged by, or, with `unseen`, the last reading before the
  // wrist went out of sight on its way down.
  settle(c,at,{x,v,frame,points,aspect,goal,margin,minRange,defaultGoal,metric,useRise,minMs=400,unseen=false}){
    const f=this.f,useDrop=this.projection==='drop',extension=f==='shoulderExtension';
    this.arrival=Infinity;
    this.cycle = null;
    this.readyEnd=at;
    const range = c.peak - this.base.value;
    // A confirmation is not a standing pose: by the drop signal the baseline stays the standing
    // reference itself, and by the wrist's rise in a shoulder extension the hanging level, so the
    // return level of the next repetition is the same as of this one.
    this.base = {
      ...v,
      value: useDrop||extension?0:x
    };
    this.side = null;
    this.clearSignal();
    // A finished cycle that is not counted says why, for the replay evaluation.
    const discarded={start:c.start,end:at,peak:c.peak,range,good:c.good,confirmed:c.confirmed,jointTravel:c.jointTravel,missing:c.missing,observed:c.observed,returnSeen:!unseen,reach:c.reach,side:c.side};
    if(f==='squat'&&c.jointTravel<2)return {phase:'等待肩髋同步下移',cue:'ready',discarded:{...discarded,why:'travel'}};
    // An arm back within the minimum was swung, not raised. A repetition closed on the last
    // reading before the wrist left the image began when the wrist appeared, not when the arm
    // moved, so the part of it that was seen is shorter than the raise was: there the common
    // minimum of 400 ms holds.
    const brief=at-c.start<(unseen?RAISE_UNSEEN_MIN_MS:minMs);
    // An extension keeps the wrist at or below the shoulder (EXTENSION_SHOULDER). Another arm
    // than the one that did the repetitions, lifted above it, is a gesture and not a repetition;
    // lifted below it, it is the person changing arms.
    const gesture=extension&&this.arm!==undefined&&c.side!==this.arm&&(c.top??-Infinity)>EXTENSION_SHOULDER;
    // The extension goes backwards. Seen from far enough to the side, a cycle carries the wrist
    // sideways by a share of its rise (EXTENSION_SHARE): that says which way is backwards in the
    // picture, and the first such cycle settles it. A later cycle seen that way, carrying the
    // wrist the other way, is the swing forward after a repetition when it is smaller than the
    // repetitions usual by then (EXTENSION_SHARE_PEAK); one as large is either a change of side
    // or a big swing, and is held for the next cycle to confirm (confirmChange). From in front
    // the wrist only rises, and nothing is decided.
    let forward=false,way=null;
    if(extension&&!gesture){
      const size=Math.abs(c.reach??0);
      if(size>=EXTENSION_REACH&&size>=EXTENSION_SHARE*c.peak){
        way=Math.sign(c.reach??0);
        if(way!==this.back.way&&this.back.way!==0&&c.peak<EXTENSION_SHARE_PEAK*this.back.peak)forward=true;
      }
      // A cycle that carries the wrist away from where the face points is an extension, so it is one
      // made after the person turned, and the next like it confirms it (confirmChange); it is not
      // the swing forward. One closed on the last reading before the wrist left the picture does
      // not say which way it went.
      const faces=this.options.extensionFace&&!unseen?c.faces.filter(Number.isFinite):[];
      if(forward&&faces.length){
        const nose=quantile(faces,.5);
        if(Math.abs(nose)>=EXTENSION_FACE&&Math.sign(nose)===-way)forward=false;
      }
    }
    if(!brief && range>=minRange && (c.good<2||!c.confirmed))return {phase:'检查机位与动作配合',cue:'framing',incomplete:true,discarded:{...discarded,why:'unconfirmed'}};
    if (brief || range < minRange || forward || gesture) return {
      phase: '等待下一次',
      cue: 'ready',
      discarded:{...discarded,why:gesture?'gesture':forward?'forward':brief?'short':'range'}
    };
    const near=Math.abs(c.peak-goal)<margin;
    // The geometry of the movement, read against the person's own earlier repetitions. The models
    // were fitted on the plain squat and the plain raise; the loaded variants keep the fixed rules.
    // The raise is read as the swing of the raising arm: 0 hanging, 90 level with the shoulder.
    const form=this.formReviewed&&this.options.formReview?this.formEvidence(c.formFrom,f==='squat'?(this.projection==='drop'?+(c.peak/DROP_SCALE).toFixed(4):null):+(90*c.peak/RAISE_SCALE).toFixed(1),c.side):undefined;
    if(form)this.formReference.observe(form);
    // Only a deviation whose viewing range is confirmed can become a correction; without a view
    // estimate the score stays in the review.
    const scored=(form?.review?.checks||[]).filter(c=>c.status==='scored');
    const depthError=DEPTH_ERROR[f];
    const shallow=scored.find(c=>c.error===depthError);
    // Depth by the person's own habit once their reference exists, by the fixed rule before it.
    // The hip drop and the wrist rise are read in the image and need no depth estimates.
    const planar=this.projection==='drop'||useRise;
    const depth = shallow ? (shallow.verdict==='likely'?'fail':'pass')
      : near && (c.observed<6 || (!planar&&!frame.world?.length)) ? 'unknown' : c.peak>=goal ? 'pass':'fail';
    // The extension's own rules name the deviation; otherwise the rule seen on most frames.
    if(extension)this.extensionVerdict(c);
    let ruleError = c.verdict || Object.entries(c.bad).sort((a, b) => b[1] - a[1]).find(([, n]) => n >= 2 && n / c.observed >= .18)?.[0] || null;
    if(ruleError==='lateralRaise_control'&&!this.controlStands(c))ruleError=null;
    // A trained deviation is a correction only when its model says "likely" and transfers well
    // enough to accuse; the rest stay in the review. The rules of the image win over it, except
    // for the exercise's general control rule: a deviation the models can name corrects better.
    const named=depth!=='fail'?scored.filter(c=>c.flag&&c.verdict==='likely'&&c.error!==depthError).sort((a,b)=>b.score-a.score)[0]:undefined;
    const qualityError = ruleError&&ruleError!==f+'_control' ? ruleError : named?.cue||ruleError;
    // The reference trajectories are projected angles; they say nothing about a hip drop or a wrist rise.
    const trend=planar?null:compare(c.series,f);
    // A synthetic reference cannot independently invalidate a completed rep. Tag a review event.
    const coordination=trend && trend.channels>=2 && c.observed>=9 && trend.ncc<.55;
    const warning=c.pausedReturn?f+'_return':depth!=='pass'||qualityError?null:!c.missing&&['squat','pushup'].includes(f)&&c.peakAt-c.start<370 ?
      f+'_tempo':coordination?'coordination':null;
    const cue = depth === 'fail' ? this.exercise + '_depth' : qualityError || (depth === 'unknown' ? 'borderline' : 'complete');
    const frames = c.frames.filter((_, i, all) => i === 0 || i === all.length - 1 || i % Math.max(1, Math.ceil(all.length / 20)) === 0);
    frames.push(sample(points, at, aspect, this.confidence));
    const raise=useRise&&!extension;
    const out={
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
          // wristTravel: how far the wrist rose on the way from hanging to level with the shoulder, in percent.
          wristRise:raise?+(c.rise||0).toFixed(4):undefined,wristAngle:raise?+(90*c.peak/RAISE_SCALE).toFixed(1):undefined,
          wristTravel:raise?+(100*c.peak/RAISE_SCALE).toFixed(1):undefined,travelGoal:raise?+(100*goal/RAISE_SCALE).toFixed(0):undefined,
          // wristBack: how far the wrist rose from where it hangs, in torso lengths; reach: how
          // far sideways of its hanging place it was at the top, towards the back.
          wristBack:extension?+(c.peak/EXTENSION_SCALE).toFixed(3):undefined,backGoal:extension?+(goal/EXTENSION_SCALE).toFixed(3):undefined,
          reach:extension?+((c.reach??0)/EXTENSION_SCALE).toFixed(3):undefined,
          // What the extension's deviation rules read on the repetition: the arm's straightness,
          // the trunk's forward lean and widening, the head's distance from the shoulder, the
          // wrist's sideways travel.
          extension:c.extension||undefined,
          issueMs:depth==='fail'?Math.round(c.peakAt):qualityError?(c.locations[qualityError]?.[Math.floor(c.bad[qualityError]/2)]??Math.round(c.peakAt)):warning?Math.round(c.peakAt):null,
          trend,turnMs:Math.round(c.peakAt),outMs:Math.round(c.peakAt-c.start),backMs:Math.round(at-c.peakAt),
          intervals:Object.fromEntries(Object.entries(c.locations).map(([key,list])=>[key,list.reduce((segments,t)=>{
            if(!segments.length||t-segments.at(-1)[1]>200)segments.push([t,t]);else segments.at(-1)[1]=t;
            return segments;
          },[])])),
          flowFrames:c.flowFrames,missingFrames:c.missing,issues:c.bad,maxOffset:c.worst,warning,
          confirmMs:Math.round(at-(c.returned??c.riseReading?.at??at)),bridgedFrames:c.bridged,returnSeen:!unseen,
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
    return extension?this.confirmChange(out,c,at,discarded,way):out;
  }
  // A cycle of the shoulder extension that contradicts what the session has seen so far — on
  // another arm than the one that did the repetitions, or (seen from the side) going the other
  // way across the picture — is held until a second one like it ends within EXTENSION_SWITCH_MS.
  // The other arm raised once is a gesture, a single large swing forwards is not a change of
  // side, and a real change is credited with its second repetition, the held one given out
  // first. The first arm and the first way count at once.
  confirmChange(out,c,at,discarded,way){
    const otherArm=this.arm!==undefined&&this.arm!==c.side,otherWay=way!==null&&this.back.way!==0&&way!==this.back.way;
    if(!otherArm&&!otherWay)this.pending=null;
    else{
      const held=this.pending;
      if(!held||held.side!==c.side||held.way!==(otherWay?way:null)||at-held.at>EXTENSION_SWITCH_MS){
        this.pending={side:c.side,way:otherWay?way:null,at,result:out};
        return {phase:'等待下一次',cue:'ready',discarded:{...discarded,why:'held'}};
      }
      this.pending=null;
      (this.queue??=[]).push(held.result);
    }
    this.arm=c.side;
    if(way!==null)this.back.way=way;
    this.back.peak=this.back.peak?.5*this.back.peak+.5*c.peak:c.peak;
    return out;
  }
}
