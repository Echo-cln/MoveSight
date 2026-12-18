"""Trains the deviation models of one exercise on rows from form_features.mjs and writes the weights.

Usage: python training/form_train.py features.json [--exercise squat|lateralRaise]
                                                 [--out web/js/learned/form-weights.mjs]
                                                 [--report training/form-report.json]
                                                 [--ceiling .03] [--warmup 3] [--reference causal]

Every model is a logistic score over a few geometric features of one finished squat. A
deviation is learned, and later applied, only inside the viewing range in which its features
can be seen. No figure here is measured on the person it was fitted on: each person is left
out in turn, the models are fitted on the others, and the one left out is judged.

Absolute geometry does not transfer between people: one person's too-shallow squat can be
deeper than another's correct one. Each feature is therefore read against the person's own
earlier repetitions of the session, as the application does: its distance from their median,
in multiples of their spread. Nobody needs to know which earlier repetitions were correct.
The first repetitions of a session have no reference yet and are not scored.

Two thresholds are reported for every model. "balanced" makes the two error rates equal on
average; "cautious" keeps false accusations on a held-out person under a ceiling, because a
correct squat called wrong costs the user a counted repetition. The exported threshold is
the cautious one. tests/form_evaluate.mjs judges every recorded person with models fitted
without that person, and shows what the two rates are then.
"""
import argparse
import collections
import json
from pathlib import Path

import numpy as np

# cue and name match FORM_ERRORS in web/js/form-review.mjs. band is the range of annotated
# viewing angles, in degrees from frontal, in which the features are learned. relative lists
# the features read against the person's own earlier repetitions; the others stay absolute.
# flag false: left out, the model cannot keep its accusations low enough to correct anyone;
# it stays a review note.
SQUAT = collections.OrderedDict([
    ("ERR_KNEES_INSIDE", dict(cue="squat_knee", name="膝盖内扣", features=["valgus", "kneeMedial", "kneeSpan"], band=(0, 60), relative="all")),
    ("ERR_TORSO_TO_SIDE", dict(cue="squat_side", name="躯干侧偏", features=["sideLean", "shoulderTilt", "hipTilt", "lateralShift"], band=(0, 70), relative="all")),
    ("ERR_LIFTED_HEELS", dict(cue="squat_heel", name="脚跟抬起", features=["heelRaise", "kneeAhead", "drop"], band=(0, 91), relative="all")),
    ("ERR_KNEES_FORWARD", dict(cue="squat_knees_forward", name="膝盖过脚尖", features=["kneeAhead", "drop"], band=(45, 91), relative=[], flag=False)),
    ("ERR_SHALLOW_SQUAT", dict(cue="squat_depth", name="幅度不足", features=["drop"], band=(0, 91), relative="all")),
])
# The lateral raise was labelled on an arm abduction. A folded arm is read from up to 40
# degrees, where the wrist comes closer to the shoulder than the arm is long, as an absolute
# measure: a straight arm is straight for everyone. An arm swung forward folds in the image in
# the same way, and nothing in the landmarks tells the two apart, so the ceiling of this model
# counts them both and is set where it accuses hardly a correct raise (one in 125 on the
# recordings) while catching seven bent arms in ten. From further round the arm points at the
# camera. A raised shoulder, a tilted head and an arm swung forward are read only from the
# frontal half, where the ear line and the wrist's depth still show, each against the person's
# own earlier repetitions; the swing of the arm from everywhere. The head adds how far the ears
# stand off the shoulders along the hips, read from the world landmarks, which does not change
# with the camera's place: with it the model tells a tilted head from a level one on a person it
# never saw (AUC .95) where the image's ear line and nose alone do not (.77). World landmarks
# did not help the other deviations. Each model may set its own
# ceiling of false accusations (ceiling): the shoulder and the swing models hardly ever accuse
# a correct raise and may speak up more.
RAISE = collections.OrderedDict([
    ("ERR_BENT_ARM", dict(cue="lateralRaise_bent", name="手臂弯曲", features=["straight"], band=(0, 40), relative=[], ceiling=.05)),
    ("ERR_ELEVATED_SHOULDER", dict(cue="lateralRaise_shoulder", name="耸肩", features=["earNear", "swing"], band=(0, 46), relative="all", ceiling=.05)),
    ("ERR_HEAD_TO_SIDE", dict(cue="lateralRaise_head", name="头向一侧偏", features=["headSide", "earTilt", "noseShift"], band=(0, 46), relative="all")),
    ("ERR_ARM_FORWARD", dict(cue="lateralRaise_forward", name="手臂前摆", features=["armForward", "earNear"], band=(0, 46), relative="all", flag=False)),
    ("ERR_LOW_ABDUCTION", dict(cue="lateralRaise_depth", name="幅度不足", features=["swing"], band=(0, 91), relative="all", ceiling=.05)),
])
EXERCISES = {"squat": SQUAT, "lateralRaise": RAISE}
FEATURES = {
    "squat": ("valgus", "kneeMedial", "kneeSpan", "sideLean", "shoulderTilt", "hipTilt", "lateralShift", "heelRaise", "kneeAhead", "drop"),
    "lateralRaise": ("straight", "elbowOut", "shoulderUp", "earNear", "lineUp", "armForward", "earTilt", "noseShift", "headSide", "swing"),
}
FILES = {"squat": ("form-weights.mjs", "form-report.json"), "lateralRaise": ("raise-weights.mjs", "raise-report.json")}
TITLES = {"squat": "Squat deviation models, fitted by training/form_train.py on the professionally labelled squats of",
          "lateralRaise": "Lateral raise deviation models, fitted by training/form_train.py on the professionally labelled arm abductions of"}
IDS = {"squat": "squat-form-rehab26-v1", "lateralRaise": "raise-form-rehab26-v1"}
TRAINED = {"squat": "2026-12-16", "lateralRaise": "2026-12-18"}
# The viewing ranges are annotated degrees from frontal. A knee seen from up to 60 degrees and a
# torso from up to 70 still show their sideways movement in the image; beyond that the sweep of
# tests (training/form_band_sweep.py) finds almost nothing, and the application says the camera
# cannot see the deviation. The view estimate of the application (web/js/view.mjs) reads angles
# smaller than they are (45 annotated degrees read as about 38), so every edge is exported as
# that estimate sees it.
ESTIMATED_EDGE = 38
FRONTAL_EDGE = 45


def estimated(degrees):
    """An annotated viewing angle as the application's view estimate reads it."""
    return 0 if degrees == 0 else 91 if degrees >= 91 else max(1, round(degrees * ESTIMATED_EDGE / FRONTAL_EDGE))
L2_GRID = [.3, 1, 3, 10, 30]


def spread(middle, values):
    """Robust spread of one feature, never below a small share of its level. Mirrors SessionReference."""
    return max(1.4826 * float(np.median(np.abs(values - middle))), .05 * abs(middle), 1e-3)


def with_reference(rows, how, warmup, features):
    """Adds to every row `rel`: each feature as its distance from the person's reference, in spreads.

    causal: the reference is made of the earlier repetitions of the same session, in order.
    correct: of the repetitions labelled correct (an upper bound the application cannot reach).
    """
    sessions = collections.defaultdict(list)
    for r in rows:
        sessions[r["person"] if how == "correct" else (r["person"], r["camera"])].append(r)
    for key, session in sessions.items():
        if how == "causal":
            session.sort(key=lambda r: r["rep"])
        history = collections.defaultdict(list)
        for r in session:
            if how == "correct":
                r["rel"] = {f: (r[f] - m) / s for f, m, s in reference_of(session, r, features)} if all(r[f] is not None for f in features) else {}
                continue
            table = {}
            for feature in features:
                past = history[feature]
                if len(past) >= warmup and r[feature] is not None:
                    middle = float(np.median(past))
                    table[feature] = (r[feature] - middle) / spread(middle, np.array(past))
                if r[feature] is not None:
                    past.append(r[feature])
            r["rel"] = table
    return rows


def reference_of(session, row, features):
    """Median and spread of every feature over this person's correct repetitions."""
    own = [r for r in session if r["person"] == row["person"]]
    correct = [r for r in own if r["correct"]]
    source = correct if len(correct) >= 8 else own
    return [(f, float(np.median(values)), spread(float(np.median(values)), np.array(values)))
            for f in features for values in [np.array([r[f] for r in source if r[f] is not None])]]


def sigmoid(z):
    return 1 / (1 + np.exp(-z))


def fit(X, y, l2):
    """L2-regularised logistic regression by Newton's method, classes weighted to equal total."""
    n = X.shape[0]
    Xb = np.hstack([X, np.ones((n, 1))])
    weights = np.where(y > 0, n / (2 * y.sum()), n / (2 * (n - y.sum())))
    w = np.zeros(Xb.shape[1])
    reg = l2 * np.eye(len(w))
    reg[-1, -1] = 0
    for _ in range(100):
        p = sigmoid(Xb @ w)
        grad = Xb.T @ (weights * (p - y)) + reg @ w
        hess = (Xb * (weights * p * (1 - p))[:, None]).T @ Xb + reg + 1e-9 * np.eye(len(w))
        step = np.linalg.solve(hess, grad)
        w -= step
        if np.abs(step).max() < 1e-9:
            break
    return w


class Model:
    def __init__(self, X, y, l2):
        self.mean = X.mean(axis=0)
        self.scale = np.maximum(X.std(axis=0), 1e-6)
        w = fit(self.standardise(X), y, l2)
        self.coef, self.bias = w[:-1], w[-1]

    # As the application standardises (web/js/form-review.mjs): a feature is held to four scales
    # from its mean, so that the scores the thresholds are chosen on are the scores it computes.
    def standardise(self, X):
        return np.clip((X - self.mean) / self.scale, -4, 4)

    def score(self, X):
        return sigmoid(self.standardise(X) @ self.coef + self.bias)


def out_of_fold(X, y, people, l2):
    """Scores of every row from a model that never saw that row's person."""
    scores = np.zeros(len(y))
    for person in np.unique(people):
        test = people == person
        scores[test] = Model(X[~test], y[~test], l2).score(X[test])
    return scores


def judged(X, y, people, l2, model):
    """What the thresholds of `model` are chosen on, and how a threshold becomes one of its scores.

    A model of one feature is monotone in that feature, so the feature itself, read towards the
    deviation, is its out-of-fold score, and a threshold on it means the same for every fit. The
    out-of-fold scores of a model of several features come from fits that each have a scale of
    their own; near 0 and 1 a threshold on them does not carry over from one fit to the next.
    """
    if X.shape[1] == 1:
        towards = float(np.sign(model.coef[0])) or 1.0
        return X[:, 0] * towards, lambda cut: float(model.score(np.array([[cut * towards]]))[0])
    return out_of_fold(X, y, people, l2), lambda cut: cut


def pick_l2(X, y, people):
    best = None
    for l2 in L2_GRID:
        scores = np.clip(out_of_fold(X, y, people, l2), 1e-6, 1 - 1e-6)
        loss = -.5 * (np.mean(np.log(scores[y > 0])) + np.mean(np.log(1 - scores[y == 0])))
        if best is None or loss < best[0]:
            best = (loss, l2)
    return best[1]


def rates(scores, y, cut):
    flagged = scores >= cut
    return float(flagged[y > 0].mean()), float(flagged[y == 0].mean())  # recall, false alarm


def auc(scores, y):
    order = np.argsort(scores)
    ranks = np.empty(len(scores))
    ranks[order] = np.arange(1, len(scores) + 1)
    return float((ranks[y > 0].sum() - y.sum() * (y.sum() + 1) / 2) / (y.sum() * (len(y) - y.sum())))


def thresholds(scores, y, ceiling):
    """Balanced and cautious thresholds on `scores`, and where nine tenths of the correct
    repetitions score below: a "possible" is everything in between."""
    cuts = np.unique(np.round(scores, 6))
    recall = np.array([rates(scores, y, c)[0] for c in cuts])
    alarm = np.array([rates(scores, y, c)[1] for c in cuts])
    cautious = int(np.argmax(np.where(alarm <= ceiling, recall, -1)))
    return dict(balanced=float(cuts[np.argmax(.5 * (recall + 1 - alarm))]), cautious=float(cuts[cautious]),
                clear=min(float(np.percentile(scores[y == 0], 90)), float(cuts[cautious])))


def evaluate(error, rows, ceiling, models):
    """Leave-one-person-out figures for one deviation, then the model fitted on everyone."""
    spec = models[error]
    ceiling = spec.get("ceiling", ceiling)
    relative = set(spec["features"]) if spec["relative"] == "all" else set(spec["relative"])

    def value(r, feature):
        return r["rel"].get(feature) if feature in relative else r.get(feature)
    band = [r for r in rows if spec["band"][0] <= abs(r["viewAngle"]) < spec["band"][1] + 1 and all(value(r, f) is not None for f in spec["features"])]
    X = np.array([[value(r, f) for f in spec["features"]] for r in band] or np.empty((0, len(spec["features"]))))
    y = np.array([error in r["errors"] for r in band], dtype=float)
    people = np.array([r["person"] for r in band])
    report = dict(band=list(spec["band"]), relative=spec["relative"], rows=len(band), positives=int(y.sum()), folds=[])
    for person in sorted(set(people)):
        test = people == person
        l2 = pick_l2(X[~test], y[~test], people[~test])
        model = Model(X[~test], y[~test], l2)
        reference, as_score = judged(X[~test], y[~test], people[~test], l2, model)
        cut = {name: as_score(value) for name, value in thresholds(reference, y[~test], ceiling).items()}
        scores = model.score(X[test])
        fold = dict(person=person, rows=int(test.sum()), positives=int(y[test].sum()),
                    auc=auc(scores, y[test]) if 0 < y[test].sum() < test.sum() else None)
        for name in ("balanced", "cautious"):
            fold[name] = dict(zip(("recall", "falseAlarm"), (round(v, 3) for v in rates(scores, y[test], cut[name]))), cut=round(cut[name], 3))
        report["folds"].append(fold)
    for name in ("balanced", "cautious"):
        report[name] = {k: round(float(np.mean([f[name][k] for f in report["folds"]])), 3) for k in ("recall", "falseAlarm")}
    aucs = [f["auc"] for f in report["folds"] if f["auc"] is not None]
    report["auc"] = round(float(np.mean(aucs)), 3) if aucs else None
    l2 = pick_l2(X, y, people)
    model = Model(X, y, l2)
    reference, as_score = judged(X, y, people, l2, model)
    cut = {name: as_score(value) for name, value in thresholds(reference, y, ceiling).items()}
    weights = dict(features=spec["features"], relative=(spec["features"] if spec["relative"] == "all" else spec["relative"]), flag=spec.get("flag", True),
                   band=[estimated(spec["band"][0]), estimated(spec["band"][1])],
                   mean=[round(float(v), 5) for v in model.mean],
                   scale=[round(float(v), 5) for v in model.scale], coef=[round(float(v), 4) for v in model.coef],
                   bias=round(float(model.bias), 4), threshold=round(cut["cautious"], 4), clear=round(cut["clear"], 4),
                   leftOut={k: report[k] for k in ("auc", "balanced", "cautious")})
    return weights, report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("features")
    parser.add_argument("--exercise", choices=sorted(EXERCISES), default="squat")
    parser.add_argument("--out", help="default: web/js/learned/<the exercise's weights file>")
    parser.add_argument("--report", help="default: training/<the exercise's report file>")
    parser.add_argument("--reference", choices=["causal", "correct"], default="causal")
    parser.add_argument("--warmup", type=int, default=3, help="repetitions before a session has a reference")
    parser.add_argument("--ceiling", type=float, default=.03, help="false accusations allowed on a held-out person by the cautious threshold")
    parser.add_argument("--exclude", help="leave this person out of everything, and write models that never saw them")
    options = parser.parse_args()
    models, features = EXERCISES[options.exercise], FEATURES[options.exercise]
    weights_file, report_file = FILES[options.exercise]
    options.out = options.out or str(Path(__file__).resolve().parent.parent / "web" / "js" / "learned" / weights_file)
    options.report = options.report or str(Path(__file__).resolve().parent / report_file)
    options.report_file = Path(options.report).name
    rows = with_reference(json.load(open(options.features, encoding="utf-8")), options.reference, options.warmup, features)
    if options.exclude:
        rows = [r for r in rows if r["person"] != options.exclude]
    people = sorted({r["person"] for r in rows})
    weights, report = collections.OrderedDict(), collections.OrderedDict()
    print("exercise: %s, reference: %s, warm-up %d, cautious ceiling %.0f%% false accusations" % (options.exercise, options.reference, options.warmup, 100 * options.ceiling))
    print("%-20s %5s %4s  %-5s  %-17s %-17s" % ("error", "rows", "pos", "auc", "balanced rec/alarm", "cautious rec/alarm"))
    for error, spec in models.items():
        weights[error], report[error] = evaluate(error, rows, options.ceiling, models)
        r = report[error]
        print("%-20s %5d %4d  %-5s  %.2f / %.2f       %.2f / %.2f" % (
            error, r["rows"], r["positives"], r["auc"], r["balanced"]["recall"], r["balanced"]["falseAlarm"], r["cautious"]["recall"], r["cautious"]["falseAlarm"]))
        for fold in r["folds"]:
            print("        left out %-6s n=%3d pos=%3d auc %.2f   balanced %.2f/%.2f   cautious %.2f/%.2f" % (
                fold["person"], fold["rows"], fold["positives"], fold["auc"] or 0, fold["balanced"]["recall"], fold["balanced"]["falseAlarm"],
                fold["cautious"]["recall"], fold["cautious"]["falseAlarm"]))
    Path(options.out).write_text(source(weights, people, rows, options), encoding="utf-8")
    Path(options.report).write_text(json.dumps(dict(people=people, rows=len(rows), reference=options.reference, warmup=options.warmup,
                                                    falseAlarmCeiling=options.ceiling, models=report), indent=1), encoding="utf-8")
    print("wrote", options.out, "and", options.report)


def source(weights, people, rows, options):
    def js(value):
        if isinstance(value, dict):
            return "{" + ", ".join("%s:%s" % (key, js(item)) for key, item in value.items()) + "}"
        if isinstance(value, list):
            return "[" + ", ".join(js(item) for item in value) + "]"
        return json.dumps(value, ensure_ascii=False)
    return ("// %s\n"
            "// REHAB26-ViewAngles (CC BY-NC 4.0, non-commercial research): %d repetitions of %d people (%s).\n"
            "// Features with relative:true are distances from the person's own earlier repetitions (SessionReference).\n"
            "// leftOut gives what each model achieved on a person it was not fitted on: see training/%s.\n"
            "// The scores say whether a deviation shows in the landmarks; they are not a coach's verdict.\n"
            "export default %s;\n") % (TITLES[options.exercise], len(rows), len(people), ", ".join(people), options.report_file,
                                        js(dict(id=IDS[options.exercise] + ("-without-" + options.exclude.lower() if options.exclude else ""),
                                                trained=TRAINED[options.exercise], people=people, warmup=options.warmup,
                                                reference=options.reference, errors=weights)))


if __name__ == "__main__":
    main()
