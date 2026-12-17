// Per-frame deviation geometry for the lateral raise, shared by the runtime and by training.
// Every value is dimensionless (a share of the torso length, or 0 to 1, or degrees), so it does
// not depend on how far the person stands from the camera. `side` is the raising arm: 0 left,
// 1 right. A frame that lacks a needed joint yields null for that deviation, never a guess.
const ok = p => !!p && Number.isFinite(p.visibility) && p.visibility >= .5 && [p.x, p.y].every(Number.isFinite);
// shoulder, elbow, wrist, hip, ear of each arm.
const JOINTS = [[11, 13, 15, 23, 7], [12, 14, 16, 24, 8]];
const NOSE = 0;
// Below this projected length the arm is too foreshortened for its bend to be read.
const READABLE = .12;

// points: 33 landmarks in normalised image coordinates, z as deep as x is wide.
// aspect: width / height. base: the same output for the hanging posture, or null before one exists.
export function raiseFrame(points, aspect = 1, base = null, side = 1) {
  if (!points?.length || !(aspect > 0)) return null;
  const P = i => ok(points[i]) ? [points[i].x * aspect, points[i].y] : null;
  const Z = i => ok(points[i]) && Number.isFinite(points[i].z) ? points[i].z * aspect : null;
  const d = (a, b) => a && b ? Math.hypot(a[0] - b[0], a[1] - b[1]) : 0;
  const [S, E, W, H, EAR] = JOINTS[side];
  const s = P(S), e = P(E), w = P(W), h = P(H), ear = P(EAR), nose = P(NOSE), other = P(JOINTS[1 - side][4]);
  // The elbow may be out of sight behind the body; the shoulder, the wrist and the hip may not.
  if (!s || !w || !h) return null;
  const L = d(s, h);
  if (!(L > 1e-6)) return null;
  const out = {straight: null, elbowOut: null, shoulderUp: null, earNear: null, lineUp: null, armForward: null, earTilt: null, noseShift: null, rise: null};
  // Lengths are shares of the torso as it hangs, so that a shrug shortening it moves one feature.
  const span = base?.standSpan ?? L;
  out.standSpan = span;
  const upper = d(s, e), fore = d(e, w), whole = d(s, w);
  // 0 for a straight arm whatever the viewing direction; a fold brings the wrist closer to the shoulder.
  if (e && upper > 0 && fore > 0 && whole >= READABLE * span) out.straight = Math.max(0, 1 - whole / (upper + fore));
  // The elbow out to the side of the shoulder, as the arm of a lateral raise goes. An arm swung
  // forward keeps it in front of the shoulder, and folds in the image without being bent.
  out.elbowOut = e ? Math.abs(e[0] - s[0]) / span : null;
  // How far the ear is above the raising shoulder. A shoulder that comes up towards the ear reads
  // as a smaller distance at the top of the raise than it hangs.
  const above = ear ? (s[1] - ear[1]) / span : null;
  out.standEarAbove = base ? base.standEarAbove : above;
  out.earNear = above;
  out.shoulderUp = ear && Number.isFinite(base?.standEarAbove) ? base.standEarAbove - above : null;
  // The raising shoulder higher above the other one than it hangs: the shoulder girdle lifting.
  const line = other ? (other[1] - s[1]) / span : null;
  out.standLine = base ? base.standLine : line;
  out.lineUp = other && Number.isFinite(base?.standLine) ? line - base.standLine : null;
  // The wrist nearer the camera than the shoulder, more than when the arm hangs: swung forward.
  const zs = Z(S), zw = Z(W);
  const forward = zs !== null && zw !== null ? (zs - zw) / span : null;
  out.standForward = base ? base.standForward : forward;
  out.armForward = forward !== null && Number.isFinite(base?.standForward) ? forward - base.standForward : null;
  const roll = ear && other ? Math.atan2(other[1] - ear[1], other[0] - ear[0]) * 180 / Math.PI : null;
  const folded = roll === null ? null : Math.abs(roll) > 90 ? Math.sign(roll) * 180 - roll : roll;
  out.standRoll = base ? base.standRoll : folded;
  out.earTilt = ear && other && Number.isFinite(base?.standRoll) ? Math.abs(folded - base.standRoll) : null;
  const shift = nose && ear && other ? (nose[0] - (ear[0] + other[0]) / 2) / span : null;
  out.standShift = base ? base.standShift : shift;
  out.noseShift = shift !== null && Number.isFinite(base?.standShift) ? Math.abs(shift - base.standShift) : null;
  out.rise = (s[1] - w[1]) / span;
  return out;
}

// The deviation of one repetition, measured against the hanging posture.
// rows: raiseFrame outputs for the frames of one repetition (null entries skipped).
// swing: how far the arm swung up, as the counter read it.
export function raiseSummary(rows, base = null, swing = null) {
  const valid = (rows || []).filter(Boolean);
  const empty = {frames: valid.length, topFrames: 0, straight: null, elbowOut: null, shoulderUp: null, earNear: null, lineUp: null, armForward: null, earTilt: null, noseShift: null, swing: Number.isFinite(swing) ? swing : null};
  const rises = valid.map(r => r.rise).filter(Number.isFinite);
  if (!rises.length) return empty;
  // The frames near the highest wrist, where the arm is held: a fifth of the way down counts.
  const top = Math.max(...rises), bottom = Number.isFinite(base?.rise) ? base.rise : Math.min(...rises);
  const held = valid.filter(r => Number.isFinite(r.rise) && r.rise >= top - .2 * (top - bottom));
  const mean = (list, key) => {
    const values = list.map(r => r[key]).filter(Number.isFinite);
    return values.length ? values.reduce((a, b) => a + b, 0) / values.length : null;
  };
  const largest = key => {
    const values = valid.map(r => r[key]).filter(Number.isFinite);
    return values.length ? Math.max(...values) : null;
  };
  return {
    frames: valid.length,
    topFrames: held.length,
    // A fold shows on the way up as well as at the top; the rest is read where the arm is held.
    straight: largest('straight'),
    elbowOut: mean(held, 'elbowOut'),
    shoulderUp: mean(held, 'shoulderUp'),
    earNear: mean(held, 'earNear'),
    lineUp: mean(held, 'lineUp'),
    armForward: mean(held, 'armForward'),
    earTilt: mean(held, 'earTilt'),
    noseShift: mean(held, 'noseShift'),
    swing: Number.isFinite(swing) ? swing : null
  };
}
