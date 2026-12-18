// The person's own earlier repetitions of a session, kept as a reference for the deviation
// geometry. Absolute geometry does not transfer between people: one person's too-shallow
// squat can be deeper than another's correct one. A feature is therefore read as its distance
// from the median of the person's earlier repetitions, in multiples of their spread. Nobody
// needs to know which of them were correct; the first ones only have to be enough.
// Mirrors training/form_train.py, so that what the models were fitted on is what they get.
const median = values => {
  const s = [...values].sort((a, b) => a - b), n = s.length;
  return n ? (s[(n - 1) >> 1] + s[n >> 1]) / 2 : null;
};
const spread = (middle, values) => Math.max(1.4826 * median(values.map(v => Math.abs(v - middle))), .05 * Math.abs(middle), 1e-3);

// The features of each reviewed exercise that its models read against the reference.
export const REFERENCE_FEATURES = {
  squat: ['valgus', 'kneeMedial', 'kneeSpan', 'sideLean', 'shoulderTilt', 'hipTilt', 'lateralShift', 'heelRaise', 'kneeAhead', 'drop'],
  lateralRaise: ['straight', 'shoulderUp', 'earNear', 'lineUp', 'armForward', 'earTilt', 'noseShift', 'headSide', 'swing']
};

export class SessionReference {
  constructor(warmup = 3, features = REFERENCE_FEATURES.squat) {
    this.warmup = warmup;
    this.features = features;
    this.history = new Map();
  }
  // summary: output of the exercise's summary function (squatSummary plus its hip drop).
  // Called once per finished repetition.
  observe(summary) {
    for (const key of this.features) {
      if (Number.isFinite(summary?.[key])) {
        const list = this.history.get(key);
        if (list) list.push(summary[key]);
        else this.history.set(key, [summary[key]]);
      }
    }
  }
  // Each feature as its distance from the reference, or nothing before `warmup` repetitions.
  relative(summary) {
    const out = {};
    let n = 0;
    for (const key of this.features) {
      const past = this.history.get(key);
      if (!Number.isFinite(summary?.[key]) || !past || past.length < this.warmup) continue;
      const middle = median(past);
      out[key] = (summary[key] - middle) / spread(middle, past);
      n = Math.max(n, past.length);
    }
    return Object.keys(out).length ? {values: out, repetitions: n} : null;
  }
}
