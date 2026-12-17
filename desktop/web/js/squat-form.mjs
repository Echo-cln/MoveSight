// Per-frame deviation geometry for the squat, shared by the runtime and by training.
// Every value is dimensionless (divided by a limb length or an angle in degrees), so it
// does not depend on how far the person stands from the camera.
// Each deviation is only observable from part of the viewing range:
//   valgus, kneeMedial,   frontal half   |view angle| up to about 45 degrees
//   kneeSpan, sideLean,
//   shoulderTilt, lateralShift
//   heelRaise, kneeAhead  side half      |view angle| from about 45 degrees
// A frame that lacks a needed joint yields null for that deviation, never a guess.
const ok = p => !!p && Number.isFinite(p.visibility) && p.visibility >= .5 && [p.x, p.y].every(Number.isFinite);

// points: 33 landmarks in normalised image coordinates. aspect: width / height.
// base: the same output for the standing posture, or null before one exists.
export function squatFrame(points, aspect = 1, base = null) {
  if (!points?.length || !(aspect > 0)) return null;
  const P = i => ok(points[i]) ? [points[i].x * aspect, points[i].y] : null;
  const d = (a, b) => a && b ? Math.hypot(a[0] - b[0], a[1] - b[1]) : 0;
  const out = {valgus: null, kneeMedial: null, kneeSpan: null, sideLean: null, shoulderTilt: null, hipTilt: null, lateralShift: null, heelRaise: null, kneeAhead: null};
  const hips = [P(23), P(24)],
    knees = [P(25), P(26)],
    ankles = [P(27), P(28)],
    shoulders = [P(11), P(12)];
  const legLength = Math.max(d(hips[0], ankles[0]) || 0, d(hips[1], ankles[1]) || 0, 1e-6);
  const midOf = (a, b) => [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
  const tiltOf = (a, b) => {
    const tilt = Math.atan2(b[1] - a[1], b[0] - a[0]) * 180 / Math.PI;
    return Math.abs(tilt) > 90 ? Math.sign(tilt) * 180 - tilt : tilt;
  };
  // Knee inward of the hip-ankle line and of its own ankle, knees narrowing, pelvis drifting
  // sideways. Positive values point to the body's midline. Frontal views only.
  if (hips.every(Boolean) && knees.every(Boolean) && ankles.every(Boolean)) {
    const mid = (hips[0][0] + hips[1][0]) / 2;
    const inward = side => Math.sign(mid - hips[side][0] || 1);
    const valgus = [0, 1].map(side => {
      const h = hips[side], k = knees[side], a = ankles[side];
      const along = (k[1] - h[1]) / ((a[1] - h[1]) || 1e-6);
      const lineX = h[0] + (a[0] - h[0]) * along;
      return (k[0] - lineX) * inward(side) / legLength;
    });
    out.valgus = Math.max(...valgus);
    out.kneeMedial = Math.max(...[0, 1].map(side => (knees[side][0] - ankles[side][0]) * inward(side) / legLength));
    const span = d(knees[0], knees[1]) / Math.max(d(ankles[0], ankles[1]), 1e-6);
    out.standKneeAnkle = base?.standKneeAnkle ?? span;
    // Capped: seen from the side the two knees overlap and the ratio is meaningless.
    out.kneeSpan = Number.isFinite(base?.standKneeAnkle) ? Math.min(2, base.standKneeAnkle / Math.max(span, 1e-6) - 1) : null;
    const shift = (midOf(hips[0], hips[1])[0] - midOf(ankles[0], ankles[1])[0]) / legLength;
    out.standHipOffset = base?.standHipOffset ?? shift;
    out.lateralShift = Number.isFinite(base?.standHipOffset) ? shift - base.standHipOffset : null;
  }
  if (hips.every(Boolean) && shoulders.every(Boolean)) {
    const midHip = midOf(hips[0], hips[1]);
    const midShoulder = midOf(shoulders[0], shoulders[1]);
    out.sideLean = Math.atan2(midShoulder[0] - midHip[0], midHip[1] - midShoulder[1]) * 180 / Math.PI;
    out.hipTilt = tiltOf(hips[0], hips[1]);
    out.shoulderTilt = tiltOf(shoulders[0], shoulders[1]);
  }
  // Heel rising relative to the forefoot compared with standing. Side views only.
  const heels = [P(29), P(30)], toes = [P(31), P(32)];
  if (heels.every(Boolean) && toes.every(Boolean)) {
    const raise = [0, 1].map(side => (toes[side][1] - heels[side][1]));
    const standing = base?.standToeHeel || raise;
    out.heelRaise = Math.max(...raise.map((v, side) => (v - standing[side]) / legLength));
    out.standToeHeel = standing;
  }
  // Knee in front of the toes along the facing direction. Side views only.
  const ahead = [0, 1].map(side => {
    const h = hips[side], k = knees[side], a = ankles[side], heel = heels[side], toe = toes[side];
    if (!h || !k || !a || !heel || !toe) return null;
    const facing = Math.sign(toe[0] - heel[0] || 1);
    return Math.max(0, (k[0] - toe[0]) * facing / legLength);
  });
  out.kneeAhead = ahead.every(v => v === null) ? null : Math.max(...ahead.map(v => v ?? 0));
  return out;
}

// The largest deviation seen in a repetition, measured against the standing posture.
// rows: squatFrame outputs for the frames of one repetition (null entries skipped).
export function squatSummary(rows, base = null) {
  const valid = (rows || []).filter(Boolean);
  const extreme = key => {
    const values = valid.map(r => r[key]).filter(Number.isFinite);
    return values.length ? Math.max(...values) : null;
  };
  const signed = key => {
    const values = valid.map(r => r[key]).filter(Number.isFinite);
    return values.length ? values.reduce((a, b) => Math.abs(b - (base?.[key] ?? 0)) > Math.abs(a.v - (base?.[key] ?? 0)) ? {v: b} : a, {v: values[0]}).v : null;
  };
  return {
    frames: valid.length,
    valgus: extreme('valgus'),
    kneeMedial: extreme('kneeMedial'),
    kneeSpan: extreme('kneeSpan'),
    sideLean: signed('sideLean'),
    shoulderTilt: signed('shoulderTilt'),
    hipTilt: signed('hipTilt'),
    lateralShift: signed('lateralShift'),
    heelRaise: extreme('heelRaise'),
    kneeAhead: extreme('kneeAhead')
  };
}
