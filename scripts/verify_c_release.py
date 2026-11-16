"""Extract our release to a fresh workspace directory and test it independently."""
import hashlib
import json
import subprocess
import sys
import uuid
import zipfile
from pathlib import Path

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/"src"))
from movesight.coaching.version import VERSION
archive=root/f"dist/MoveSight_C_V{VERSION}.zip"
dest=(root/"outputs"/("release_check_"+uuid.uuid4().hex)).resolve()
dest.relative_to(root.resolve()); dest.mkdir(parents=True)
with zipfile.ZipFile(archive) as package:
    bad=package.testzip()
    if bad: raise ValueError("Archive CRC failure: "+bad)
    for member in package.infolist(): (dest/member.filename).resolve().relative_to(dest)
    package.extractall(dest)
project=dest/f"MoveSight_C_V{VERSION}"
manifest=json.loads((project/"RELEASE_MANIFEST.json").read_text(encoding="utf-8"))
for name,expected in manifest["files"].items():
    if hashlib.sha256((project/name).read_bytes()).hexdigest()!=expected: raise ValueError("Content hash mismatch: "+name)
commands=[["scripts/run_c_tests.py"],["run_c.py","demo","--scenario","all","--out","outputs/release_demo"],
          ["run_c.py","replay","--input","outputs/release_demo/input_stream.jsonl","--out","outputs/release_replay"]]
logs=[]
for args in commands:
    result=subprocess.run([sys.executable,*args],cwd=project,capture_output=True,encoding="utf-8")
    logs.append({"command":args,"returncode":result.returncode,"output":result.stdout+result.stderr})
    if result.returncode: raise RuntimeError(result.stdout+result.stderr)
report={"archive":archive.name,"archive_sha256":hashlib.sha256(archive.read_bytes()).hexdigest(),
    "verified_files":len(manifest["files"]),"source_commit":manifest["source_commit"],
    "isolated_tests_demo_replay_passed":True,"raw_data_required_for_smoke":False,"commands":logs}
(root/f"dist/release_verification_{VERSION}.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
print(json.dumps({k:v for k,v in report.items() if k!="commands"},indent=2))
