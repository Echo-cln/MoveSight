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

export const REFERENCE_FEATURES = ['valgus', 'kneeMedial', 'kneeSpan', 'sideLean', 'shoulderTilt', 'hipTilt', 'lateralShift', 'heelRaise', 'kneeAhead', 'drop'];

export class SessionReference {
  constructor(warmup = 8) {
    this.warmup = warmup;
    this.history = new Map();
  }
  // summary: output of squatSummary plus its hip drop. Called once per finished repetition.
  observe(summary) {
    for (const key of REFERENCE_FEATURES) {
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
    for (const key of REFERENCE_FEATURES) {
      const past = this.history.get(key);
      if (!Number.isFinite(summary?.[key]) || !past || past.length < this.warmup) continue;
      const middle = median(past);
      out[key] = (summary[key] - middle) / spread(middle, past);
      n = Math.max(n, past.length);
    }
    return Object.keys(out).length ? {values: out, repetitions: n} : null;
  }
}
