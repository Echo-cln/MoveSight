import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from movesight.coaching.mmfit_sample import run_mmfit
if len(sys.argv)!=2: raise SystemExit("Usage: py -3.13 scripts/run_mmfit_smoke.py OUTPUT_DIR")
report=run_mmfit("data/public/mmfit",sys.argv[1])
print(json.dumps({k:v for k,v in report.items() if k not in ("recordings","segments")},indent=2))
