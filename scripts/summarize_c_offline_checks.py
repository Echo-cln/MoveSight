"""Summarize v090 item errors, including abstentions, on the recorded reference populations."""
from argparse import ArgumentParser
import json
from pathlib import Path

from study_c_directional_pushups import EVIDENCE, floor
from movesight.coaching._core.evaluation import _metrics


def metrics(pairs):
    outcomes = {("fail","fail"):"tp",("pass","fail"):"fp",("pass","pass"):"tn",("fail","pass"):"fn_on_decided"}
    result = _metrics([dict(gt_verdict=t,predicted_verdict=p,missing_prediction=False,
                            outcome=outcomes.get((t,p),"abstained")) for t,p in pairs])
    denominator = result["gt_fail_count"] + result["tp"] + result["fp"]
    result["operational_error_f1"] = 2*result["tp"]/denominator if denominator else None
    return result


def rows(path):
    return [json.loads(l) for l in path.read_text(encoding="utf8").splitlines()]


def run(out):
    report = {}
    classes = {"range":{"pass":"pass","shallow":"fail","unknown":"unknown"},
               "trunk":{"straight":"pass","sag":"fail","pike":"fail","unknown":"unknown"}}
    for panel in ("caution_development","caution_transfer","later/score"):
        selected = [r for r in rows(EVIDENCE/panel/"repetitions.jsonl") if r["variant"]=="palms_toes_floor"]
        report[panel] = {variant:{check:metrics((classes[label][r["reference"][label]],r[variant][check]["verdict"])
                         for r in selected) for check,label in zip(floor.CHECKS,("range","trunk"))}
                         for variant in ("baseline","directional","caution")}
    for study,variant in (("symmetry","personal"),("segment_flexion","hinge")):
        groups = {}
        for r in rows(EVIDENCE/study/"queries.jsonl"):
            group = r["group"]
            if group in ("additional_camera_subjects","new_camera_subjects"):
                group = "rehab_previous_eight"
            if r.get("panel") == "unseen_s05_s08":
                group = "ui_s05_s08"
            groups.setdefault(group,[]).append(r)
        variants = ("baseline","raw_projected_angles","raw_shortening",variant) if variant=="hinge" else ("baseline",variant)
        report[study] = {g:{v:metrics((r["reference_3d"]["verdict"],r[v]["verdict"]) for r in records)
                         for v in variants} for g,records in groups.items()}
    floor.write_json(out,report)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--out",required=True,type=Path)
    run(parser.parse_args().out)
