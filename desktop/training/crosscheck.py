"""Leave-one-person-out sensitivity check. Does not modify product weights."""
from pathlib import Path
import numpy as np,sys,json
from depth_fit import fit,evaluate
out=Path(sys.argv[1])
data=[json.loads(line) for line in (out/'depth.jsonl').read_text().splitlines()]
report={}
for held in range(5):
 train=[r for r in data if r[0]!=held and r[4]]
 trained=fit(train)
 for cam in [1,3]:
  candidates=[r for r in data if r[0]==held and r[1]==cam]
  report.setdefault('cam'+str(cam),[]).append(evaluate(trained,candidates))
for view,rows in report.items():
 print(view,'LOPO F1',np.round([r['F1']for r in rows],3),'avg',round(np.mean([r['F1']for r in rows]),4))
(out/'crosscheck.json').write_text(json.dumps(report,indent=2),encoding='utf8')
