"""Rerun frozen V0.3 thresholds with revised observation gates; no new tuning."""
import csv
import json
import sys
from dataclasses import replace
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
from movesight.coaching.config import load_config
from movesight.coaching.public_sample import assess_reps,sha256
from movesight.coaching.research import _prepare
from movesight.coaching.io import write_json

out=Path(sys.argv[1])
if out.exists() and any(out.iterdir()): raise ValueError("Choose a fresh revision audit directory")
out.mkdir(parents=True,exist_ok=True)
previous=ROOT/"docs/C/evidence/research"
cfg=replace(load_config(previous/"selected_config.json"),config_version="c-0.4.0-rehab-frozen-threshold-audit")
plan={"baseline_commit":"5ef377b42022c15c6e57b9d86afa419beb983c9a",
    "previous_config_sha256":sha256(previous/"selected_config.json"),"thresholds_refitted":False,
    "purpose":"Paired rule-gate regression on already-seen data; not a new independent test",
    "splits":{"calibration":["Petra","Terka"],"test":["Honza","Mima","Vasil"]}}
write_json(out/"frozen_plan.json",plan); write_json(out/"config.json",cfg.to_dict())
report={"plan":plan,"conditions":{},"changes":[]}
for split,people in plan["splits"].items():
    reps,sources=_prepare(ROOT/"data/public/rehab26",people,split)
    report["conditions"][split]=assess_reps(reps,cfg,out/split,provenance=sources,export_trace=True)
    old={(r["rep_id"],r["check_id"]):r for r in csv.DictReader((previous/f"calibrated_{split}/predictions.csv").open(encoding="utf-8-sig"))}
    for row in csv.DictReader((out/split/"predictions.csv").open(encoding="utf-8-sig")):
        before=old[(row["rep_id"],row["check_id"])]
        if row["verdict"]!=before["verdict"]:
            report["changes"].append({"split":split,"rep_id":row["rep_id"],"check_id":row["check_id"],"before":before["verdict"],"after":row["verdict"]})
write_json(out/"report.json",report)
print(json.dumps({"changes":report["changes"],"out":str(out.resolve())},indent=2))
