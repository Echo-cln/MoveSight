// Only thresholds derived from separately reviewed calibration files belong here.
// Entries are indexed by exercise, feature definition and view. See tests/calibrate.mjs.
//
// Squat depth by the fall of the hip (web/js/pose-coach.mjs, DROP_SCALE: 350 = a 100% fall),
// from the professionally labelled squats of REHAB26-ViewAngles, five people, three cameras,
// 1662 repetitions (training/calibration_export.mjs writes the calibration files):
//   the calibration group alone (Honza, Mima, Vasil) suggests 102.28, but that cut fails 85.5%
//   of the correct squats of the review group (Petra, Terka), and the rule's default of 70
//   still fails 34.5%. A fixed cut does not transfer between people.
//   50 is the highest cut whose false accusations stay under 5% on the calibration group and
//   on the review group (0.0%, 0.0%, 0.0% and 4.4%): it only catches what is too shallow for
//   anyone, about a third of the annotated shallow squats.
// After three repetitions the depth verdict is read against the person's own earlier
// repetitions instead (web/js/form-calibration.mjs, learned/form-weights.mjs), which on the
// recordings catches 74% of too-shallow squats at 0.8% false accusations.
// The lateral raise keeps its rule's goal (the wrist level with the shoulder): a cut fitted on
// one group of people misjudges the next as badly as the squat's, since what is a low raise for
// one person is another's usual height (training/calibration_export.mjs --exercise lateralRaise).
const squatDepth = { 'squat/hip_drop/side': 50, 'squat/hip_drop/front': 50, 'squat/hip_drop/oblique': 50 };
export const thresholds = {
  ...squatDepth,
  'goblet/hip_drop/side': 50, 'goblet/hip_drop/front': 50, 'goblet/hip_drop/oblique': 50,
  'barbellSquat/hip_drop/side': 50, 'barbellSquat/hip_drop/front': 50, 'barbellSquat/hip_drop/oblique': 50
};
