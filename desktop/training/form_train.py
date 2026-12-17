"""Trains the squat deviation models on rows from form_features.mjs and writes the weights.

Usage: python training/form_train.py features.json [--out web/js/learned/form-weights.mjs]
                                                 [--report training/form-report.json]
                                                 [--ceiling .05] [--warmup 8] [--reference causal]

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
MODELS = collections.OrderedDict([
    ("ERR_KNEES_INSIDE", dict(cue="squat_knee", name="膝盖内扣", features=["valgus", "kneeMedial", "kneeSpan"], band=(0, 45), relative="all")),
    ("ERR_TORSO_TO_SIDE", dict(cue="squat_side", name="躯干侧偏", features=["sideLean", "shoulderTilt", "hipTilt", "lateralShift"], band=(0, 45), relative="all")),
    ("ERR_LIFTED_HEELS", dict(cue="squat_heel", name="脚跟抬起", features=["heelRaise", "kneeAhead", "drop"], band=(0, 91), relative="all")),
    ("ERR_KNEES_FORWARD", dict(cue="squat_knees_forward", name="膝盖过脚尖", features=["kneeAhead", "drop"], band=(45, 91), relative=[], flag=False)),
    ("ERR_SHALLOW_SQUAT", dict(cue="squat_depth", name="幅度不足", features=["drop"], band=(0, 91), relative="all")),
])
# The boundary between the frontal and the side half is 45 annotated degrees. The view estimate
# of the application (web/js/view.mjs) reads a body turned 45 degrees as about 38, so the
# weights carry the boundary as that estimate sees it.
ESTIMATED_EDGE = 38
L2_GRID = [.3, 1, 3, 10, 30]
FEATURES = ("valgus", "kneeMedial", "kneeSpan", "sideLean", "shoulderTilt", "hipTilt", "lateralShift", "heelRaise", "kneeAhead", "drop")


def spread(middle, values):
    """Robust spread of one feature, never below a small share of its level. Mirrors SessionReference."""
    return max(1.4826 * float(np.median(np.abs(values - middle))), .05 * abs(middle), 1e-3)


def with_reference(rows, how, warmup):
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
                r["rel"] = {f: (r[f] - m) / s for f, m, s in reference_of(session, r)} if all(r[f] is not None for f in FEATURES) else {}
                continue
            table = {}
            for feature in FEATURES:
                past = history[feature]
                if len(past) >= warmup and r[feature] is not None:
                    middle = float(np.median(past))
                    table[feature] = (r[feature] - middle) / spread(middle, np.array(past))
                if r[feature] is not None:
                    past.append(r[feature])
            r["rel"] = table
    return rows


def reference_of(session, row):
    """Median and spread of every feature over this person's correct repetitions."""
    own = [r for r in session if r["person"] == row["person"]]
    correct = [r for r in own if r["correct"]]
    source = correct if len(correct) >= 8 else own
    return [(f, float(np.median(values)), spread(float(np.median(values)), np.array(values)))
            for f in FEATURES for values in [np.array([r[f] for r in source if r[f] is not None])]]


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

    def standardise(self, X):
        return (X - self.mean) / self.scale

    def score(self, X):
        return sigmoid(self.standardise(X) @ self.coef + self.bias)


def out_of_fold(X, y, people, l2):
    """Scores of every row from a model that never saw that row's person."""
    scores = np.zeros(len(y))
    for person in np.unique(people):
        test = people == person
        scores[test] = Model(X[~test], y[~test], l2).score(X[test])
    return scores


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
    cuts = np.unique(np.round(scores, 6))
    recall = np.array([rates(scores, y, c)[0] for c in cuts])
    alarm = np.array([rates(scores, y, c)[1] for c in cuts])
    cautious = int(np.argmax(np.where(alarm <= ceiling, recall, -1)))
    return dict(balanced=float(cuts[np.argmax(.5 * (recall + 1 - alarm))]), cautious=float(cuts[cautious]),
                # Below it nine tenths of the correct repetitions score: a "possible" is everything in between.
                clear=max(0.0, min(float(np.percentile(scores[y == 0], 90)), float(cuts[cautious]))))


def evaluate(error, rows, ceiling):
    """Leave-one-person-out figures for one deviation, then the model fitted on everyone."""
    spec = MODELS[error]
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
        cut = thresholds(out_of_fold(X[~test], y[~test], people[~test], l2), y[~test], ceiling)
        scores = Model(X[~test], y[~test], l2).score(X[test])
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
    cut = thresholds(out_of_fold(X, y, people, l2), y, ceiling)
    model = Model(X, y, l2)
    weights = dict(features=spec["features"], relative=(spec["features"] if spec["relative"] == "all" else spec["relative"]), flag=spec.get("flag", True),
                   band=[0 if spec["band"][0] == 0 else ESTIMATED_EDGE, 91 if spec["band"][1] >= 91 else ESTIMATED_EDGE],
                   mean=[round(float(v), 5) for v in model.mean],
                   scale=[round(float(v), 5) for v in model.scale], coef=[round(float(v), 4) for v in model.coef],
                   bias=round(float(model.bias), 4), threshold=round(cut["cautious"], 4), clear=round(cut["clear"], 4),
                   leftOut={k: report[k] for k in ("auc", "balanced", "cautious")})
    return weights, report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("features")
    parser.add_argument("--out", default=str(Path(__file__).resolve().parent.parent / "web" / "js" / "learned" / "form-weights.mjs"))
    parser.add_argument("--report", default=str(Path(__file__).resolve().parent / "form-report.json"))
    parser.add_argument("--reference", choices=["causal", "correct"], default="causal")
    parser.add_argument("--warmup", type=int, default=8, help="repetitions before a session has a reference")
    parser.add_argument("--ceiling", type=float, default=.03, help="false accusations allowed on a held-out person by the cautious threshold")
    parser.add_argument("--exclude", help="leave this person out of everything, and write models that never saw them")
    options = parser.parse_args()
    rows = with_reference(json.load(open(options.features, encoding="utf-8")), options.reference, options.warmup)
    if options.exclude:
        rows = [r for r in rows if r["person"] != options.exclude]
    people = sorted({r["person"] for r in rows})
    weights, report = collections.OrderedDict(), collections.OrderedDict()
    print("reference: %s, warm-up %d, cautious ceiling %.0f%% false accusations" % (options.reference, options.warmup, 100 * options.ceiling))
    print("%-20s %5s %4s  %-5s  %-17s %-17s" % ("error", "rows", "pos", "auc", "balanced rec/alarm", "cautious rec/alarm"))
    for error, spec in MODELS.items():
        weights[error], report[error] = evaluate(error, rows, options.ceiling)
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
    return ("// Squat deviation models, fitted by training/form_train.py on the professionally labelled squats of\n"
            "// REHAB26-ViewAngles (CC BY-NC 4.0, non-commercial research): %d repetitions of %d people (%s).\n"
            "// Features with relative:true are distances from the person's own earlier repetitions (SessionReference).\n"
            "// leftOut gives what each model achieved on a person it was not fitted on: see training/form-report.json.\n"
            "// The scores say whether a deviation shows in the landmarks; they are not a coach's verdict.\n"
            "export default %s;\n") % (len(rows), len(people), ", ".join(people),
                                        js(dict(id="squat-form-rehab26-v1" + ("-without-" + options.exclude.lower() if options.exclude else ""),
                                                trained="2026-12-16", people=people, warmup=options.warmup,
                                                reference=options.reference, errors=weights)))


if __name__ == "__main__":
    main()
