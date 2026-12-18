// Time-based landmark smoothing and short-gap prediction for MoveSight desktop.
// Both use timestamps, so behaviour is the same at 10 or 30 frames per second.
// A prediction only keeps a running cycle alive while a joint is briefly hidden.
// It is always provisional: never a peak, a return, or a counted repetition.
const TAU = c => 1 / (2 * Math.PI * c);
const distance = (a, b) => Math.hypot(...a.map((v, i) => v - b[i]));

// One Euro filter (Casiez, Chavez & Gutierrez 2012): low cutoff when the signal is
// still, so jitter near a threshold is removed; the cutoff rises with speed, so
// fast motion is not delayed. Units of beta are Hz per unit of speed.
export class OneEuroVector {
  constructor(dim = 1, {minCutoff = 1.1, beta = .02, dCutoff = 1, maxGap = 300, maxJump = Infinity} = {}) {
    Object.assign(this, {dim, minCutoff, beta, dCutoff, maxGap, maxJump});
    this.reset();
  }
  reset() {
    this.p = null;
    this.v = null;
    this.t = null;
  }
  // x is an array of dim numbers, t is in milliseconds. Returns the filtered array, or null when x is unusable.
  filter(x, t) {
    if (!Number.isFinite(t) || x?.length !== this.dim || !x.every(Number.isFinite)) {
      this.reset();
      return null;
    }
    // A long gap, time going backwards, or a teleport starts again from the new sample.
    if (this.p === null || t <= this.t || t - this.t > this.maxGap || distance(x, this.p) > this.maxJump) {
      this.p = x.slice();
      this.v = x.map(() => 0);
      this.t = t;
      return this.p;
    }
    const dt = (t - this.t) / 1000,
      // Exponential factor for a cutoff: alpha = dt / (dt + tau). The printed paper
      // writes tau * dt, its reference implementation uses tau / dt.
      smoothDerivative = 1 / (1 + TAU(this.dCutoff) / dt);
    let speed = 0;
    for (let i = 0; i < this.dim; i++) {
      this.v[i] += smoothDerivative * ((x[i] - this.p[i]) / dt - this.v[i]);
      speed += this.v[i] * this.v[i];
    }
    const alpha = 1 / (1 + TAU(this.minCutoff + this.beta * Math.sqrt(speed)) / dt);
    for (let i = 0; i < this.dim; i++) this.p[i] += alpha * (x[i] - this.p[i]);
    this.t = t;
    return this.p;
  }
}

export const IMAGE_SMOOTHING = {minCutoff: 1.1, beta: 1.2, dCutoff: 1, maxJump: .35};
export const WORLD_SMOOTHING = {minCutoff: 1.1, beta: .6, dCutoff: 1, maxJump: .8};

// Smooths visible landmarks in place of the raw ones. A joint that is hidden or
// reappears elsewhere restarts from its new position, so nothing is carried across a gap.
export class LandmarkSmoother {
  constructor({minVisibility = .3, world = true, image = IMAGE_SMOOTHING, worldOptions = WORLD_SMOOTHING} = {}) {
    this.minVisibility = minVisibility;
    this.image = Array.from({length: 33}, () => new OneEuroVector(2, image));
    this.world = world ? Array.from({length: 33}, () => new OneEuroVector(3, worldOptions)) : null;
  }
  smooth(frame) {
    const points = frame.points?.map((p, i) => {
      if (!p || !(p.visibility >= this.minVisibility)) {
        this.image[i].reset();
        return p;
      }
      const s = this.image[i].filter([p.x, p.y], frame.at);
      return s ? {...p, x: s[0], y: s[1]} : p;
    });
    const world = frame.world?.map && frame.world.map((p, i) => {
      if (!p || !(p.visibility >= this.minVisibility) || !this.world) {
        this.world?.[i].reset();
        return p;
      }
      const s = this.world[i].filter([p.x, p.y, p.z], frame.at);
      return s ? {...p, x: s[0], y: s[1], z: s[2]} : p;
    });
    return {...frame, points, world};
  }
}

// Per-axis constant-velocity Kalman track. accel (units/s^2) and noise (units) set
// how much a prediction may run ahead of the last observation.
export class JointTrack {
  constructor(dim = 2, {accel = 6, noise = .004, maxGap = 280, maxJump = .4} = {}) {
    Object.assign(this, {dim, accel, noise, maxGap, maxJump});
    this.p = null;
  }
  reset() {
    this.p = null;
  }
  update(x, t) {
    if (!Number.isFinite(t) || x?.length !== this.dim || !x.every(Number.isFinite)) {
      this.reset();
      return;
    }
    if (this.p === null || t <= this.t || t - this.t > 350 || distance(x, this.p) > this.maxJump) {
      this.p = x.slice();
      this.v = x.map(() => 0);
      this.cov = x.map(() => [1, 0, 4]);
      this.t = t;
      return;
    }
    const dt = (t - this.t) / 1000,
      q = this.accel * this.accel * dt,
      q00 = q * dt * dt / 4,
      q01 = q * dt / 2,
      q11 = q,
      r = this.noise * this.noise;
    for (let i = 0; i < this.dim; i++) {
      const c = this.cov[i];
      this.p[i] += this.v[i] * dt;
      const p01 = c[1] + dt * c[2];
      c[0] += dt * (c[1] + p01) + dt * dt * c[2] + q00;
      c[2] += q11;
      c[1] = p01 + q01;
      const s = c[0] + r,
        y = x[i] - this.p[i],
        k0 = c[0] / s,
        k1 = c[1] / s;
      this.p[i] += k0 * y;
      this.v[i] += k1 * y;
      c[2] -= k1 * c[1];
      c[1] *= 1 - k0;
      c[0] *= 1 - k0;
    }
    this.t = t;
  }
  predict(t) {
    if (this.p === null || !Number.isFinite(t)) return null;
    const gap = t - this.t;
    if (gap < 0 || gap > this.maxGap) return null;
    return {p: this.p.map((v, i) => v + this.v[i] * gap / 1000), gap, confidence: 1 - gap / this.maxGap};
  }
}

export const IMAGE_TRACK = {accel: 6, noise: .004, maxJump: .4};
export const WORLD_TRACK = {accel: 10, noise: .006, maxJump: .8};

// Remembers where every joint was heading. fill() copies a frame and replaces the joints
// hidden below `threshold` with short predictions. A joint that was never seen, or has been
// hidden for too long, is left exactly as it is: the caller's measurement then fails on it.
export class LandmarkTracks {
  constructor({maxGap = 280, minVisibility = .3} = {}) {
    this.minVisibility = minVisibility;
    this.image = Array.from({length: 33}, () => new JointTrack(2, {...IMAGE_TRACK, maxGap}));
    this.world = Array.from({length: 33}, () => new JointTrack(3, {...WORLD_TRACK, maxGap}));
  }
  update(frame) {
    const at = frame.at;
    frame.points?.forEach((p, i) => {
      if (p && p.visibility >= this.minVisibility) this.image[i].update([p.x, p.y], at);
    });
    frame.world?.forEach((p, i) => {
      if (p && p.visibility >= this.minVisibility) this.world[i].update([p.x, p.y, p.z], at);
    });
  }
  fill(frame, threshold = .55) {
    if (!Number.isFinite(frame.at)) return null;
    const joints = frame.points || [],
      filled = joints.slice(),
      world = frame.world ? frame.world.slice() : undefined;
    let gap = 0,
      count = 0,
      confidence = 1;
    for (let i = 0; i < 33; i++) {
      const p = joints[i];
      if (p && p.visibility >= threshold) continue;
      const est = this.image[i].predict(frame.at);
      if (!est) continue;
      filled[i] = {...(p || {}), x: est.p[0], y: est.p[1], visibility: threshold + .05, predicted: true};
      gap = Math.max(gap, est.gap);
      confidence = Math.min(confidence, est.confidence);
      count++;
      if (world) {
        const w = frame.world[i];
        const we = w && w.visibility >= threshold ? null : this.world[i].predict(frame.at);
        if (we) world[i] = {...(w || {}), x: we.p[0], y: we.p[1], z: we.p[2], visibility: threshold + .05, predicted: true};
        else if (!(w && w.visibility >= threshold)) world[i] = w;
      }
    }
    return count ? {...frame, points: filled, world, gap, confidence, count} : null;
  }
}
