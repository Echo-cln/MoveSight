"""Final local C acceptance: tests, canonical fixture, replay, metrics, data hashes."""
import hashlib
import json
import re
import subprocess
import sys
import time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
from movesight.coaching.demo import build_stream,experimental_config
from movesight.coaching.io import write_json,write_jsonl
from movesight.coaching.version import VERSION


def run(*args):
    result=subprocess.run([sys.executable,*map(str,args)],cwd=ROOT,capture_output=True,encoding="utf-8")
    if result.returncode: raise RuntimeError(result.stdout+result.stderr)
    return result.stdout+result.stderr


out=ROOT/"outputs"/("acceptance_"+str(time.time_ns()))
out.mkdir(parents=True)
test_output=run("scripts/run_c_tests.py")
(out/"tests.txt").write_text(test_output,encoding="utf-8")
match=re.search(r"Ran (\d+) tests",test_output)
if not match: raise AssertionError("Missing test count")
categories=json.loads(re.search(r"TEST_COUNTS_JSON=(.+)",test_output)[1])
if sum(categories.values())!=int(match[1]): raise AssertionError("Test category count mismatch")
run("-m","compileall","-q","src","scripts","tests")
run("run_c.py","demo","--scenario","all","--simulate-live","--out",out/"demo")
run("run_c.py","replay","--input",out/"demo/input_stream.jsonl","--out",out/"replay")
same_files=("quality_events.jsonl","feedback_events.jsonl","feedback_delivery.jsonl","rep_events.jsonl","predictions.csv")
for name in same_files:
    if (out/"demo"/name).read_bytes()!=(out/"replay"/name).read_bytes(): raise AssertionError("Replay differs: "+name)
run("run_c.py","evaluate","--predictions",out/"demo/predictions.csv","--labels","examples/synthetic_labels.csv","--out",out/"evaluation")
run("run_c.py","evaluate-feedback","--requests","docs/C/evidence/feedback/policy/speak_gate/requests.jsonl",
    "--acks","docs/C/evidence/feedback/policy/speak_gate/acks.jsonl","--labels","docs/C/evidence/feedback/policy/speak_gate/targets.csv",
    "--tolerance-ms",1000,"--exposure-ms",60000,"--out",out/"feedback_evaluation")
run("run_c.py","evaluate-feedback","--requests",out/"demo/feedback_events.jsonl","--acks",out/"demo/feedback_delivery.jsonl",
    "--quality-events",out/"demo/quality_events.jsonl","--out",out/"evidence_timing")
data=json.loads(run("scripts/fetch_c_data.py","--verify-only"))
write_jsonl(ROOT/"examples/schema2_input_stream.jsonl",build_stream(experimental_config(),"all"))
base="4ca2957e8fcb30792ee4483dfd29d035be01aecb"
subprocess.run(["git","diff","--exit-code",base,"--","src/movesight/contracts","pyproject.toml"],cwd=ROOT,check=True,capture_output=True)
contract_hashes={str(p.relative_to(ROOT)).replace("\\","/"):hashlib.sha256(p.read_bytes()).hexdigest()
    for p in (ROOT/"src/movesight/contracts").glob("*.py")}
summary=json.loads((out/"demo/summary.json").read_text(encoding="utf-8"))
report={"module_version":VERSION,"wire_schema":"2.0.0","base_commit":base,
    "tests_passed":int(match[1]),"test_categories":categories,
    "compileall_passed":True,"replay_byte_equal_files":list(same_files),"synthetic_demo_counts":summary["counts"],
    "data_verification":data,"public_contracts_unchanged":True,"main_dependencies_unchanged":True,
    "public_contracts_sha256":contract_hashes,"python":sys.version,"platform":sys.platform,
    "test_log_sha256":hashlib.sha256((out/"tests.txt").read_bytes()).hexdigest(),
    "remote_ci_run":False,"real_ABD_end_to_end_verified":False,
    "notes":"Real data quality limitations and explicit delivery boundaries are documented separately"}
evidence=ROOT/"docs/C/evidence"/("v"+VERSION.replace(".",""))
write_json(evidence/"verification.json",report)
(evidence/"tests.txt").write_text(test_output,encoding="utf-8")
write_json(evidence/"synthetic_evidence_timing.json",json.loads((out/"evidence_timing/metrics.json").read_text(encoding="utf-8")))
print(json.dumps(report,indent=2))
