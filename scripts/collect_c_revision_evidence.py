"""Collect V0.4 evidence separately; keep V0.3 measurements intact."""
import hashlib
import json
import shutil
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
root=ROOT/"docs/C/evidence"; dest=root/"v040"
dest.mkdir(parents=True,exist_ok=True)


def copy(source,target):
    output=dest/target; output.parent.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(ROOT/source,output)


for name in ("report.json","frozen_plan.json","labels.csv","predictions.csv","diagnostics.jsonl","evaluation/metrics.json","evaluation/alignment.csv"):
    copy("outputs/rehab24_v04_verified/"+name,"rehab24/"+name)
for name in ("report.json","frozen_plan.json","config.json"):
    copy("outputs/rule_revision_v04_final/"+name,"rule_revision/"+name)
for split in ("calibration","test"):
    for name in ("labels.csv","predictions.csv","diagnostics.jsonl","registry_snapshot.json","config_snapshot.json","manifest.json","evaluation/metrics.json","evaluation/alignment.csv"):
        copy(f"outputs/rule_revision_v04_final/{split}/{name}",f"rule_revision/{split}/{name}")
copy("outputs/soak_v04_final/report.json","soak_180s.json")
copy("outputs/audit_dimensions/ex6_Petra_cam1.json","dimensions_decoder_audit.json")
copy("configs/c_rehab24_data_lock.json","rehab24/data_lock.json")
copy("outputs/audit_before_fixes.txt","regression_before_fixes.txt")
copy("outputs/audit_matching_before.txt","matching_before_fix.txt")
copy("outputs/acceptance_v04_console.txt","acceptance_console.txt")

report=json.loads((dest/"rule_revision/report.json").read_text(encoding="utf-8"))
for split,value in report["conditions"].items(): value["out"]=split
(dest/"rule_revision/report.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
budget={"raw_pose_bytes":sum(p.stat().st_size for p in (ROOT/"data/public").rglob("*.npy")),
    "raw_pose_files":len(list((ROOT/"data/public").rglob("*.npy"))),"additional_rehab24_bytes":7465856,
    "whole_videos_downloaded":False,"raw_data_included_in_release":False,
    "decoder_probe_network_bytes":911042,"note":"Pose bytes are local uncompressed NPY size, not cumulative network transfer. Metadata and bounded decoder probing are separate."}
(dest/"data_budget.json").write_text(json.dumps(budget,indent=2)+"\n",encoding="utf-8")
manifest={str(p.relative_to(root)).replace("\\","/"):hashlib.sha256(p.read_bytes()).hexdigest()
    for p in sorted(root.rglob("*")) if p.is_file() and p.name!="evidence_sha256.json"}
(root/"evidence_sha256.json").write_text(json.dumps(manifest,indent=2)+"\n",encoding="utf-8")
print(json.dumps({"evidence_files":len(manifest),"revision_files":len(list(dest.rglob('*'))),"pose_bytes":budget["raw_pose_bytes"]}))
