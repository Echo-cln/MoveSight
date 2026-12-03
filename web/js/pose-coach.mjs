export const supportedExercises = new Set(['squat', 'pushup']);

const sides = [
  {shoulder: 11, elbow: 13, wrist: 15, hip: 23, knee: 25, ankle: 27},
  {shoulder: 12, elbow: 14, wrist: 16, hip: 24, knee: 26, ankle: 28},
];
const rules = {
  squat: {ready: 151, start: 143, turn: 126, depth: 110, returned: 155},
  pushup: {ready: 149, start: 137, turn: 119, depth: 101, returned: 150},
};

export function isVisible(point, confidence = 0.55) {
  return point && (point.visibility ?? 0) >= confidence &&
    point.x >= 0 && point.x <= 1 && point.y >= 0 && point.y <= 1;
}

function angle(a, b, c) {
  const left = a.map((v, i) => v - b[i]);
  const right = c.map((v, i) => v - b[i]);
  const lengths = Math.hypot(...left) * Math.hypot(...right);
  if (lengths < 1e-7) return NaN;
  const cosine = left.reduce((sum, v, i) => sum + v * right[i], 0) / lengths;
  return Math.acos(Math.max(-1, Math.min(1, cosine))) * 180 / Math.PI;
}

function measure({points, world, aspect}, exercise, view, side, confidenceThreshold) {
  const required = exercise === 'squat'
    ? [side.shoulder, side.hip, side.knee, side.ankle]
    : [side.shoulder, side.elbow, side.wrist, side.hip, side.ankle];
  if (!required.every(i => isVisible(points?.[i], confidenceThreshold))) return null;
  const confidence = required.reduce((sum, i) => sum + points[i].visibility, 0);
  if (confidence / required.length < 0.37) return null;
  const project = i => [points[i].x * aspect, points[i].y];
  const shoulder = project(side.shoulder), hip = project(side.hip), ankle = project(side.ankle);
  const length = Math.hypot(shoulder[0] - hip[0], shoulder[1] - hip[1]);
  if (length < 0.065) return null;

  const horizontal = Math.abs(shoulder[0] - ankle[0]);
  const vertical = Math.abs(shoulder[1] - ankle[1]);
  if (exercise === 'pushup' ? horizontal < vertical * 1.15 : vertical < horizontal * 0.9) return null;
  const joint = exercise === 'squat'
    ? [side.hip, side.knee, side.ankle]
    : [side.shoulder, side.elbow, side.wrist];
  const useWorld = exercise === 'squat' && view !== 'side' &&
    joint.every(i => world?.[i] && [world[i].x, world[i].y, world[i].z].every(Number.isFinite));
  if (exercise === 'squat' && view === 'front' && !useWorld) return null;
  const axes = useWorld ? i => [world[i].x, world[i].y, world[i].z] : project;
  const bend = angle(...joint.map(axes));
  const span = Math.hypot(ankle[0] - shoulder[0], ankle[1] - shoulder[1]);
  const heightAtHip = shoulder[1] + (ankle[1] - shoulder[1]) *
    ((hip[0] - shoulder[0]) / ((ankle[0] - shoulder[0]) || 1e-6));
  return Number.isFinite(bend) ? {
    bend, hipY: hip[1], length,
    sag: exercise === 'pushup' ? (hip[1] - heightAtHip) / span : 0,
    confidence,
  } : null;
}

function poseSample(points, at, aspect, confidence) {
  return [Math.round(at), Math.round(aspect * 1000), points.map(p => isVisible(p, confidence)
    ? String.fromCharCode(256 + Math.round(127 * p.x), 256 + Math.round(127 * p.y))
    : '  ').join('')];
}

export class PoseCoach {
  constructor(exercise, view, engine) {
    this.exercise = exercise;
    this.view = view;
    this.compatible = engine === 'movenet';
    this.confidence = this.compatible ? 0.30 : 0.55;
    this.reset();
  }

  reset() {
    this.side = null;
    this.filtered = null;
    this.readyAt = null;
    this.top = null;
    this.last = null;
    this.cycle = null;
    this.descentAt = null;
  }

  update(frame) {
    const {at, points, aspect} = frame;
    const rule = rules[this.exercise];
    if (!rule) return {phase: '手动记录', cue: 'manual'};
    if (this.exercise === 'pushup' && this.view === 'front') return {phase: '调整机位', cue: 'side'};
    if (this.last !== null && (at - this.last > 500 || at <= this.last)) this.reset();
    const observations = sides.map(side => measure(frame, this.exercise, this.view, side, this.confidence));
    let selected = this.side ?? Number((observations[1]?.confidence ?? 0) > (observations[0]?.confidence ?? 0));
    if (this.compatible && !observations[selected] && this.last !== null && at - this.last <= 250) {
      const alternate = observations[1 - selected];
      if (alternate && Math.abs(alternate.bend - this.filtered) <= 30) selected = 1 - selected;
    }
    const observation = observations[selected];
    if (!observation) {
      if (this.last === null || at - this.last > 250) this.reset();
      return {phase: '等待关键点', cue: points?.length ? 'framing' : 'person'};
    }
    this.last = at;
    this.side = selected;
    const value = this.filtered === null ? observation.bend : 0.63 * observation.bend + 0.37 * this.filtered;
    this.filtered = value;

    if (!this.top) {
      if (value < rule.ready) this.readyAt = null;
      else this.readyAt ??= at;
      if (this.readyAt !== null && at - this.readyAt >= 180) this.top = observation;
      return {phase: this.top ? '起始姿势就绪' : '等待起始姿势', cue: this.top ? 'ready' : 'start'};
    }

    const enoughDrop = this.exercise === 'pushup' || observation.hipY - this.top.hipY >= this.top.length * 0.12;
    if (!this.cycle && value >= rule.ready && !enoughDrop) this.top = observation;
    if (!this.cycle) {
      if (value >= Math.min(rule.ready, this.top.bend - 7)) this.descentAt = null;
      else this.descentAt ??= at;
      if (value < rule.start) {
        const descent = Math.max(at - 1000, this.descentAt ?? at);
        this.cycle = {start: at, descent, min: value, bottomAt: at, sagFrames: 0, frames: []};
      }
    }
    if (!this.cycle) return {phase: '起始姿势就绪', cue: 'ready'};

    const cycle = this.cycle;
    if (at - cycle.start > 12000) {
      this.reset();
      return {phase: '等待重新开始', cue: 'start'};
    }
    if (value < cycle.min - 1) {
      cycle.min = value;
      cycle.bottomAt = at;
    }
    if (value <= rule.turn && enoughDrop) cycle.turned = true;
    if (observation.sag > 0.075 && cycle.turned) cycle.sagFrames++;
    if (cycle.frames.length < 44 && (!cycle.frames.length || at - cycle.frames.at(-1)[0] >= 110)) {
      cycle.frames.push(poseSample(points, at, aspect, this.confidence));
    }

    if (value < Math.min(rule.returned, this.top.bend - 8)) {
      cycle.returnAt = null;
      return {phase: value > cycle.min + 10 ? '返回起始姿势' : '下降 / 屈曲',
        cue: cycle.sagFrames >= 2 ? 'pushup_alignment' : 'moving'};
    }
    cycle.returnAt ??= at;
    if (at - cycle.returnAt < 110) return {phase: '返回起始姿势', cue: 'moving'};

    this.cycle = null;
    this.top = observation;
    this.descentAt = null;
    const elapsed = at - cycle.start;
    if (!cycle.turned || elapsed < 500) {
      return {phase: '等待下一次', cue: elapsed >= 500 ? this.exercise + '_depth' : 'ready', incomplete: elapsed >= 500};
    }
    const error = cycle.sagFrames >= 2 ? 'pushup_alignment'
      : cycle.min > rule.depth ? this.exercise + '_depth'
      : cycle.bottomAt - cycle.descent < 380 ? this.exercise + '_tempo' : null;
    const frames = cycle.frames.filter((_, i, all) => i === 0 || i === all.length - 1 ||
      i % Math.max(1, Math.ceil(all.length / 12)) === 0);
    frames.push(poseSample(points, at, aspect, this.confidence));
    return {phase: '完成一次', cue: error || 'complete',
      rep: {start: cycle.start, end: at, error, frames}};
  }
}
