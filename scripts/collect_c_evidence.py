"""Copy compact measured evidence into the reviewable C delivery documents."""
import hashlib
import json
import shutil
import sys
from pathlib import Path

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/"src"))
from movesight.coaching.version import VERSION
if VERSION!="0.3.0":
    raise SystemExit("Historical V0.3 collector: use its baseline commit, or collect_c_revision_evidence.py for current evidence")
destination=root/"docs/C/evidence"
destination.mkdir(parents=True,exist_ok=True)
study=root/"outputs/research_v03_final"
def copy(source,target):
    dest=destination/target; dest.parent.mkdir(parents=True,exist_ok=True); shutil.copyfile(source,dest)

for file in ("study_report.json","report.md","calibration_grid.json","selected_config.json","calibration_lock.json","frozen_plan.json"):
    copy(study/file,"research/"+file)
for condition in json.loads((study/"study_report.json").read_text(encoding="utf-8"))["conditions"]:
    for file in ("diagnostics.jsonl","labels.csv","predictions.csv","manifest.json","registry_snapshot.json"):
        copy(study/condition/file,f"research/{condition}/{file}")
    for file in ("metrics.json","alignment.csv"):
        copy(study/condition/"evaluation"/file,f"research/{condition}/evaluation/{file}")
for source,target in (("feedback_device_v03/report.json","feedback/cold_report.json"),
                      ("feedback_warm_v03/report.json","feedback/warm_report.json"),
                      ("feedback_policy_v03/report.json","feedback/policy_comparison.json"),
                      ("mmfit_v03/research_report.json","mmfit_report.json"),
                      ("soak_20min_v2/report.json","soak_20min.json")):
    copy(root/"outputs"/source,target)
for condition in ("always_request","speak_gate"):
    for file in ("requests.jsonl","acks.jsonl","targets.csv","metrics.json"):
        copy(root/"outputs/feedback_policy_v03"/condition/file,f"feedback/policy/{condition}/{file}")
for folder in (root/"outputs/feedback_device_v03").iterdir():
    if folder.is_dir():
        for file in ("request.json","acks.jsonl"):
            copy(folder/file,f"feedback/cold/{folder.name}/{file}")
for file in ("requests.jsonl","acks.jsonl"):
    copy(root/"outputs/feedback_warm_v03"/file,"feedback/warm/"+file)
for file in ("report.json","exploratory_plan.json","calibration_grid.json","selected_thresholds.json","diagnostics.jsonl"):
    copy(root/"outputs/depth_exploratory_v03"/file,"depth_exploratory/"+file)
manifests=[]
for folder in ("rehab26/poses","mmfit"):
    manifests.append(json.loads((root/"data/public"/folder/"selected_members_manifest.json").read_text(encoding="utf-8")))
data={"raw_pose_bytes":sum(p.stat().st_size for p in (root/"data/public").rglob("*.npy")),
    "raw_pose_files":len(list((root/"data/public").rglob("*.npy"))),"archives":manifests,
    "video_payload_downloaded":False,"metadata":[],
    "network_accounting":"per successful fetch invocation; excludes failed/retried transport overhead and prior prototype downloads",
    "distribution":"raw poses/annotations/videos excluded; SHA-256 manifests and derived study evidence only"}
for meta in (root/"data/public/rehab26/metadata").glob("*.json"):
    data["metadata"].append(json.loads(meta.read_text(encoding="utf-8")))
(destination/"data_manifest.json").write_text(json.dumps(data,indent=2)+"\n",encoding="utf-8")
# Normalize review links: live output paths are local, review evidence is portable.
report=json.loads((destination/"research/study_report.json").read_text(encoding="utf-8"))
for condition,record in report["conditions"].items(): record["out"]=condition
(destination/"research/study_report.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
manifest={str(p.relative_to(destination)).replace("\\","/"):hashlib.sha256(p.read_bytes()).hexdigest()
          for p in sorted(destination.rglob("*")) if p.is_file() and p.name!="evidence_sha256.json"}
(destination/"evidence_sha256.json").write_text(json.dumps(manifest,indent=2)+"\n",encoding="utf-8")
print(json.dumps({"files":len(manifest),"raw_pose_bytes":data["raw_pose_bytes"],"destination":str(destination)}))
