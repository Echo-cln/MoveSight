"""Download/verify the locked 7.47 MB projected-GT research subset only."""
import argparse
import hashlib
import json
import urllib.request
from pathlib import Path
from fetch_zip_members import fetch

ROOT=Path(__file__).resolve().parents[1]


def verify_or_fetch(verify_only=False):
    lock=json.loads((ROOT/"configs/c_rehab24_data_lock.json").read_text(encoding="utf-8"))
    root=ROOT/"data/public/rehab24"
    def matches(path,row):
        return path.is_file() and path.stat().st_size==row["bytes"] and hashlib.sha256(path.read_bytes()).hexdigest()==row["sha256"]
    for row in lock["metadata"]:
        path=root/row["path"]
        if matches(path,row): continue
        if path.exists() or verify_only: raise ValueError("Missing/changed annotation: "+str(path))
        req=urllib.request.Request(row["url"],headers={"User-Agent":"MoveSight-research/0.4"})
        with urllib.request.urlopen(req,timeout=45) as response: raw=response.read(100_001)
        if len(raw)!=row["bytes"] or hashlib.sha256(raw).hexdigest()!=row["sha256"]: raise ValueError("Unexpected metadata payload")
        path.parent.mkdir(parents=True,exist_ok=True); path.write_bytes(raw)
    expected=lock["poses"]["files"]
    if not all(matches(root/"poses"/r["path"],r) for r in expected):
        if verify_only: raise ValueError("Missing/changed REHAB24 pose subset")
        pattern=r"^Ex3/PM_(010|011|030|031|044|045|107|108|119)-c17-30fps.npy$"
        fetch(lock["poses"]["source_url"],root/"poses",pattern,max_compressed_mb=7)
    if not all(matches(root/"poses"/r["path"],r) for r in expected): raise ValueError("Frozen pose SHA-256 mismatch")
    return {"verified":True,"raw_pose_bytes":lock["raw_pose_bytes"],"raw_pose_files":len(expected),
        "purpose":"projected motion-capture geometry research, table-supported push-ups"}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify-only",action="store_true")
    print(json.dumps(verify_or_fetch(parser.parse_args().verify_only)))
