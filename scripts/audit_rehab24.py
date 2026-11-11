import argparse
import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from movesight.coaching.projection_audit import run_projection_audit

parser=argparse.ArgumentParser(description="REHAB24 projected-GT geometry research only")
parser.add_argument("--data",type=Path,default=Path("data/public/rehab24"))
parser.add_argument("--plan",type=Path,default=Path("configs/c_rehab24_audit_plan.json"))
parser.add_argument("--out",type=Path,required=True)
args=parser.parse_args()
report=run_projection_audit(args.data,args.plan,args.out)
print(json.dumps({k:report[k] for k in ("participants","repetitions","screening_metrics","canonical_C_evaluated")},indent=2))
