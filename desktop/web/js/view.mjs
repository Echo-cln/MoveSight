// How far the body is turned away from the camera plane: 0 degrees is frontal,
// 90 is a pure side view. World landmarks give the yaw of the pelvis line. A flat
// 2-D pose only shows how wide the pelvis appears next to the torso length.
const visible = p => !!p && Number.isFinite(p.visibility) && p.visibility >= .5 && [p.x, p.y].every(Number.isFinite);
const finite3 = p => p && [p.x, p.y, p.z].every(Number.isFinite);
const none = {angle: 0, confidence: 0, basis: 'none'};
// Front and back views constrain the joints the same way, so both fold onto 0..90.
const fold = a => Math.abs(a) > 90 ? Math.sign(a) * (180 - Math.abs(a)) : a;

export function viewAngle(points, world) {
  const leftHip = world?.[23],
    rightHip = world?.[24];
  if (visible(leftHip) && visible(rightHip) && finite3(leftHip) && finite3(rightHip)) {
    const dx = rightHip.x - leftHip.x,
      dz = rightHip.z - leftHip.z,
      width = Math.hypot(dx, dz, rightHip.y - leftHip.y);
    // MediaPipe world landmarks are in metres; anything else is not a pelvis.
    if (width < .08 || width > .6) return none;
    // Facing the camera, the person's right hip is on the image's left: dx is negative, dz about zero.
    const hips = fold(Math.atan2(dz, -dx) * 180 / Math.PI);
    const leftShoulder = world[11],
      rightShoulder = world[12];
    if (visible(leftShoulder) && visible(rightShoulder) && finite3(leftShoulder) && finite3(rightShoulder)) {
      const shoulders = fold(Math.atan2(rightShoulder.z - leftShoulder.z, -(rightShoulder.x - leftShoulder.x)) * 180 / Math.PI);
      if (Math.abs(shoulders - hips) < 35) return {angle: .6 * hips + .4 * shoulders, confidence: 1, basis: 'world'};
    }
    return {angle: hips, confidence: 1, basis: 'world'};
  }
  const hipL = points?.[23],
    hipR = points?.[24],
    shoulderL = points?.[11],
    shoulderR = points?.[12];
  if (![hipL, hipR, shoulderL, shoulderR].every(visible)) return none;
  const torso = Math.hypot((shoulderL.x + shoulderR.x - hipL.x - hipR.x) / 2, (shoulderL.y + shoulderR.y - hipL.y - hipR.y) / 2);
  if (torso < 1e-4) return none;
  const apparent = Math.hypot(hipR.x - hipL.x, hipR.y - hipL.y) / torso;
  // Frontal and side-on pelvis widths relative to the torso are population defaults, not a calibration.
  const turned = Math.max(0, Math.min(1, (.62 - apparent) / (.62 - .1)));
  return {angle: Math.acos(turned) * 180 / Math.PI, confidence: .4, basis: 'ratio'};
}

export const viewBand = angle => Math.abs(angle) <= 30 ? 'front' : Math.abs(angle) >= 60 ? 'side' : 'oblique';
