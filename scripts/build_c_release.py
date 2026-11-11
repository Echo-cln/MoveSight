"""Build a source/evidence release without raw datasets, secrets or local outputs."""
import hashlib
import json
import subprocess
import sys
import zipfile
from pathlib import Path

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/"src"))
from movesight.coaching.version import VERSION
if subprocess.check_output(["git","status","--porcelain"],cwd=root):
    raise ValueError("Commit the reviewed source and evidence before building a formal release")
files=subprocess.check_output(["git","ls-files","--cached","--others","--exclude-standard","-z"],cwd=root).decode("utf-8").split("\0")
files=sorted(set(f for f in files if f))
for name in files:
    path=root/name
    if any(part in (".git","data","outputs","dist","__pycache__") for part in Path(name).parts):
        # Upstream data/* README files are harmless but excluded consistently.
        if path.name=="README.md": continue
        raise ValueError("Unexpected data/build file in release: "+name)
    if path.stat().st_size>5_000_000 or path.suffix.lower() in (".npy",".npz",".mp4",".db",".pem",".key"):
        raise ValueError("Unexpected large/private file: "+name)
files=[name for name in files if "data" not in Path(name).parts]
manifest={"module_version":VERSION,"wire_schema":"2.0.0",
    "source_commit":subprocess.check_output(["git","rev-parse","HEAD"],cwd=root,text=True).strip(),
    "branch":subprocess.check_output(["git","branch","--show-current"],cwd=root,text=True).strip(),
    "raw_data_included":False,"files":{name:hashlib.sha256((root/name).read_bytes()).hexdigest() for name in files}}
directory=root/"dist"; directory.mkdir(exist_ok=True)
archive=directory/f"MoveSight_C_V{VERSION}.zip"
if archive.exists(): raise ValueError("Release archive already exists; do not overwrite a published artifact")
prefix=f"MoveSight_C_V{VERSION}/"
with zipfile.ZipFile(archive,"w",zipfile.ZIP_DEFLATED,compresslevel=9) as package:
    for name in files: package.write(root/name,prefix+name)
    package.writestr(prefix+"RELEASE_MANIFEST.json",json.dumps(manifest,indent=2)+"\n")
digest=hashlib.sha256(archive.read_bytes()).hexdigest()
(directory/f"MoveSight_C_V{VERSION}.sha256").write_text(digest+"  "+archive.name+"\n",encoding="utf-8")
print(json.dumps({"archive":str(archive),"bytes":archive.stat().st_size,"sha256":digest,"files":len(files),"source_commit":manifest["source_commit"]}))
