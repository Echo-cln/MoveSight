"""Fit directional hip thresholds on other people and measure an explicitly retrospective ceiling."""

import argparse
from collections import Counter
from pathlib import Path

import numpy as np
from report_c_effectiveness import subject_interval, summarize
from study_c_external_floor_panels import LABEL, floor
from study_c_floor_view_offset import BASELINE, SIGNS

PLAN = floor.ROOT / "configs/c_floor_error_peak_limits.json"


def value(r, sign):
    obs = r["peaks"]["depth"][sign]
    return obs["value"] if obs is not None else np.nan


def encode(threshold):
    if np.isposinf(threshold):
        return "never"
    if np.isneginf(threshold):
        return "always_if_observed"
    return float(threshold)


def decode(t):
    return {"never": np.inf, "always_if_observed": -np.inf}.get(t, t)


def fit(train, held, sign, specificity):
    selected = [
        r
        for r in train
        if r["person"] != held
        and r["label"] in ("straight", sign)
        and np.isfinite(value(r, sign))
    ]
    counts = Counter((r["person"], r["label"]) for r in selected)
    groups = Counter(label for _, label in counts)
    if min(groups[sign], groups["straight"]) < 2:
        return None
    x = np.asarray([value(r, sign) for r in selected])
    positive = np.array([r["label"] == sign for r in selected])
    w = np.array(
        [1 / (groups[r["label"]] * counts[r["person"], r["label"]]) for r in selected]
    )
    best = None
    for c in np.r_[-np.inf, np.unique(x), np.inf]:
        alert = x > c
        sens = float(w[positive & alert].sum())
        spec = float(w[~positive & ~alert].sum())
        if spec + 1e-12 < specificity:
            continue
        rank = (round((sens + spec) / 2, 12), round(spec, 12), c)
        if best is None or rank > best[0]:
            best = (
                rank,
                {"limit": encode(c), "sensitivity": sens, "specificity": spec},
            )
    return {
        **best[1],
        "people": {
            label: sorted(p for p, l in counts if l == label) for label in groups
        },
    }


def ceiling(rows, external):
    """Exact global cutoff family. The two score columns use reference labels only in this diagnostic."""
    levels = [
        np.unique(
            np.r_[
                -np.inf,
                [value(r, s) for r in rows + external if np.isfinite(value(r, s))],
                np.inf,
            ]
        )
        for s in SIGNS
    ]
    sag = np.array([value(r, "sag") for r in rows])
    pike = np.array([value(r, "pike") for r in rows])
    base = np.array([r["predictions"]["depth"]["decision"] for r in rows])
    truth = np.array([LABEL[r["label"]] for r in rows])
    err, normal = truth == "fail", truth == "pass"
    best = {}
    for s in levels[0]:
        alarms = (sag > s)[None, :] | (pike[None, :] > levels[1][:, None])
        fail = alarms | (base == "fail")[None, :]
        passed = ~alarms & (base == "pass")[None, :]
        tp, fp = (fail & err).sum(axis=1), (fail & normal).sum(axis=1)
        tn, wrong = (passed & normal).sum(axis=1), (passed & err).sum(axis=1)
        score = (
            2 * tp / (err.sum() + tp + fp) + 2 * tn / (normal.sum() + tn + wrong)
        ) / 2
        j = max(range(len(levels[1])), key=lambda i: (score[i], -fp[i], levels[1][i]))
        for scope in ("all", "sag_cue_on_all_previous_external_errors"):
            if scope != "all" and not all(value(r, "sag") > s for r in external):
                continue
            rank = (float(score[j]), -int(fp[j]), s, levels[1][j])
            if scope not in best or rank > best[scope][0]:
                pred = np.where(fail[j], "fail", np.where(passed[j], "pass", "unknown"))
                measures = summarize(
                    [
                        (LABEL[r["label"]], str(p), r["duration_seconds"], r["person"])
                        for p, r in zip(pred, rows, strict=True)
                    ]
                )
                if not np.isclose(measures["macro_f1"], score[j]):
                    raise ValueError("Public score identity failed")
                best[scope] = (
                    rank,
                    {"sag": encode(s), "pike": encode(levels[1][j]), "table": measures},
                )
    return {k: v[1] for k, v in best.items()}


def run(out):
    panels = floor.read(BASELINE)["rows"]
    train = panels["mendeley"]
    folds, records, tables = {}, {}, {}
    for name, rows in panels.items():
        output = []
        for r in rows:
            held = r["person"] if name == "mendeley" else None
            key = held or "all_training_people"
            if key not in folds:
                folds[key] = {
                    k: {s: fit(train, held, s, b) for s in SIGNS}
                    for k, b in (("specificity_95", 0.95), ("unrestricted", 0))
                }
            base = r["predictions"]["depth"]["decision"]
            decisions, cues = {}, {}
            for k, f in folds[key].items():
                cues[k] = [
                    s for s in SIGNS if f[s] and value(r, s) > decode(f[s]["limit"])
                ]
                decisions[k] = "fail" if cues[k] else base
            output.append(
                {
                    **{
                        k: r[k]
                        for k in (
                            "person",
                            "label",
                            "clip",
                            "frames",
                            "duration_seconds",
                        )
                    },
                    "base": base,
                    "overlap": bool(r.get("overlap") or r.get("previous_ucf_scene")),
                    "decisions": decisions,
                    "cues": cues,
                }
            )
        records[name] = output
        tables[name] = {}
        for method in ("specificity_95", "unrestricted"):
            obs = [
                (
                    LABEL[r["label"]],
                    r["decisions"][method],
                    r["duration_seconds"],
                    r["person"],
                )
                for r in output
                if not r["overlap"]
            ]
            m = summarize(obs)
            if name == "mendeley" and method == "specificity_95":
                m["interval"] = subject_interval(obs)
            tables[name][method] = m
        print(
            name,
            [
                (
                    k,
                    t["macro_f1"],
                    t["false_positive"],
                    t["wrong_pass"],
                    t["rejected_known"],
                )
                for k, t in tables[name].items()
            ],
        )
    external = [
        r
        for panel in ("hmdb", "ucf", "ucf_target")
        for r in panels[panel]
        if r["label"] == "sag" and not (r.get("overlap") or r.get("previous_ucf_scene"))
    ]
    if not external:
        raise ValueError("External sag comparison is undefined")
    oracle = ceiling(train, external)
    print(
        "retrospective ceilings",
        [
            (k, v["table"]["macro_f1"], v["table"]["false_positive"])
            for k, v in oracle.items()
        ],
    )
    floor.write_json(
        out,
        {
            "plan_sha256": floor.sha256(PLAN),
            "source_sha256": floor.sha256(BASELINE),
            "rows": records,
            "tables": tables,
            "folds": folds,
            "retrospective_oracle": oracle,
        },
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    if args.out.exists():
        raise FileExistsError(args.out)
    run(args.out)
