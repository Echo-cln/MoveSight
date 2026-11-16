import argparse
import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from movesight.coaching.research import run_study

parser=argparse.ArgumentParser(description="Frozen multi-person REHAB26 C study")
parser.add_argument("--data",type=Path,default=Path("data/public/rehab26"))
parser.add_argument("--plan",type=Path,default=Path("configs/c_research_plan.json"))
parser.add_argument("--out",type=Path,required=True)
args=parser.parse_args()
report=run_study(args.data,args.plan,args.out)
print(json.dumps({"out":str(args.out.resolve()),"config_hash":report["selected_config_hash"]}))
