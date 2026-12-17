import squatWeights from './learned/form-weights.mjs';
import raiseWeights from './learned/raise-weights.mjs';
// Reviews one finished repetition against the professional error taxonomy of the training data.
// Every error is a logistic score over the summary features of the exercise's form module
// (squat-form.mjs, arm-form.mjs), and is only reported for the viewing range in which its
// feature can be seen. Features the model lists in `relative` come from SessionReference: their
// distance from the person's own earlier repetitions. Without that reference the deviation is
// not scored.
export const FORM_ERRORS = {
  squat: [
    ['ERR_KNEES_INSIDE', 'squat_knee', '膝盖内扣'],
    ['ERR_TORSO_TO_SIDE', 'squat_side', '躯干侧偏'],
    ['ERR_LIFTED_HEELS', 'squat_heel', '脚跟抬起'],
    ['ERR_KNEES_FORWARD', 'squat_knees_forward', '膝盖过脚尖'],
    ['ERR_SHALLOW_SQUAT', 'squat_depth', '幅度不足']
  ],
  lateralRaise: [
    ['ERR_BENT_ARM', 'lateralRaise_bent', '手臂弯曲'],
    ['ERR_ELEVATED_SHOULDER', 'lateralRaise_shoulder', '耸肩'],
    ['ERR_HEAD_TO_SIDE', 'lateralRaise_head', '头向一侧偏'],
    ['ERR_ARM_FORWARD', 'lateralRaise_forward', '手臂前摆'],
    ['ERR_LOW_ABDUCTION', 'lateralRaise_depth', '幅度不足']
  ]
};
// The shipped models of each reviewed exercise.
export const FORM_WEIGHTS = {squat: squatWeights, lateralRaise: raiseWeights};
const clamp = (x, lo, hi) => Math.max(lo, Math.min(hi, x));
// Repetitions a session needs before its own reference can be read.
export const formWarmup = (models = squatWeights) => Number.isFinite(models?.warmup) ? models.warmup : 3;

// form: output of the exercise's summary function. angle: estimated viewing angle in degrees
// (0 frontal, 90 side), or null. reference: output of SessionReference.relative(), or null.
// models: weights to score with; the shipped ones unless an evaluation passes its own.
// errors: the exercise's rows of FORM_ERRORS.
export function formReview(form, angle, reference = null, models = squatWeights, errors = FORM_ERRORS.squat) {
  if (!form) return null;
  const checks = errors.map(([error, cue, name]) => {
    const model = models?.errors?.[error];
    if (!model) return {error, cue, name, status: 'unscored'};
    const relative = model.relative || [];
    const level = model.features.map(key => {
      if (!relative.includes(key)) return form[key];
      return reference ? reference.values[key] : undefined;
    });
    if (!level.every(Number.isFinite)) return {error, cue, name, status: relative.length && !reference ? 'warming' : 'unseen'};
    // A deviation visible from everywhere needs no view estimate to be judged.
    const everywhere = model.band[0] <= 0 && model.band[1] >= 90;
    const inBand = everywhere || angle === null || angle === undefined ? (everywhere ? true : null) : Math.abs(angle) <= model.band[1] && Math.abs(angle) >= model.band[0];
    if (inBand === false) return {error, cue, name, status: 'view', band: model.band};
    const logit = level.reduce((t, x, i) => t + model.coef[i] * clamp((x - model.mean[i]) / model.scale[i], -4, 4), model.bias);
    const score = 1 / (1 + Math.exp(-logit));
    // 'uncheckedView': a score is given, but without a viewing angle the band could not be confirmed.
    return {error, cue, name, status: inBand ? 'scored' : 'uncheckedView', score: +score.toFixed(3),
      verdict: score >= model.threshold ? 'likely' : score < model.clear ? 'clear' : 'possible', level: level.map(v => +v.toFixed(3)),
      // flag false: the model does not transfer well enough to accuse anyone; it stays a note.
      flag: model.flag !== false};
  });
  return {model: models.id, repetitions: reference ? reference.repetitions : 0, checks};
}
