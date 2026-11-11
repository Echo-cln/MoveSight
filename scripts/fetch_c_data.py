"""Fetch/verify ~193 MB poses, optionally ~7.47 MB more projected GT; no whole videos."""
import argparse
import hashlib
import json
import subprocess
import sys
import urllib.request
from pathlib import Path
from fetch_zip_members import fetch

ROOT=Path(__file__).resolve().parents[1]
LABELS={
    "Error_types.csv":"62d5ad6239e24e33c418838d3b652c163b273839065589aae736010472d3d404",
    "Segmentation.csv":"2b431fca60d0f722f47cb5de5844e5ff26203d6881a1cae4991cf79deb40e1e3",
    "Segmentation.txt":"2dd5061bb7a25b9cc947a227559775970630c37ffb044396cf9a67ff49229b34",
    "joint_names.txt":"3ba8a3ffa729cd42091914f81f678edf1fd4959c26822bbeb49dd4e4d84e3e5c"}


def digest(path): return hashlib.sha256(path.read_bytes()).hexdigest()


def verified(folder,expected):
    path=folder/"selected_members_manifest.json"
    if not path.is_file(): return False
    manifest=json.loads(path.read_text(encoding="utf-8")); known={r["path"]:r for r in manifest["files"]}
    return all(name in known and (folder/name).is_file() and digest(folder/name)==known[name]["sha256"] for name in expected)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify-only",action="store_true")
    parser.add_argument("--with-projection-audit",action="store_true",help="Include the REHAB24 subset; total about 200 MB")
    parser.add_argument("--with-hsipu-probe",action="store_true",help="Include two 19 KB HSiPu2 CSV format probes; no quality scoring")
    args=parser.parse_args(); data=ROOT/"data/public"; rehab=data/"rehab26"
    for name,expected in LABELS.items():
        path=rehab/name
        if path.exists():
            if digest(path)!=expected: raise ValueError("Label changed: "+name)
        elif args.verify_only: raise FileNotFoundError(path)
        else:
            with urllib.request.urlopen(f"https://zenodo.org/records/23018128/files/{name}?download=1",timeout=45) as response:
                content=response.read(1_000_001)
            if len(content)>1_000_000 or hashlib.sha256(content).hexdigest()!=expected:
                raise ValueError("Unexpected label size/hash: "+name)
            path.parent.mkdir(parents=True,exist_ok=True); path.write_bytes(content)
    jobs=[(rehab/"poses","https://zenodo.org/records/23018128/files/jointSequences-mediapipe.zip?download=1",
        r"mediapipe/ex6/.*_cam[13]_2d.npy$",80,
        [f"mediapipe/ex6/ex6_{person}_cam{cam}_2d.npy" for person in ("Petra","Terka","Honza","Mima","Vasil") for cam in (1,3)]),
        (data/"mmfit","https://s3.eu-west-2.amazonaws.com/vradu.uk/mm-fit.zip",r"^mm-fit/w0[01]/w0[01]_(pose_2d.npy|labels.csv)$",13,
        [f"mm-fit/{w}/{w}_{suffix}" for w in ("w00","w01") for suffix in ("pose_2d.npy","labels.csv")])]
    for folder,url,pattern,cap,expected in jobs:
        if not verified(folder,expected):
            if args.verify_only: raise ValueError("Missing/corrupt subset: "+str(folder))
            fetch(url,folder,pattern,max_compressed_mb=cap)
            if not verified(folder,expected): raise ValueError("Subset verification failed")
    metadata=[rehab/f"metadata/ex6_{p}_cam{c}.json" for p in ("Petra","Terka","Honza","Mima","Vasil") for c in (1,3)]
    if not all(p.is_file() for p in metadata):
        if args.verify_only: raise ValueError("Missing dimensions metadata")
        subprocess.run([sys.executable,str(ROOT/"scripts/fetch_rehab_metadata.py")],check=True,cwd=ROOT)
    for path in metadata:
        row=json.loads(path.read_text(encoding="utf-8"))
        if row["video_payload_downloaded"] or row["width"]<=0 or row["height"]<=0: raise ValueError("Invalid metadata")
    sources="REHAB26 + MM-Fit"
    if args.with_projection_audit or (data/"rehab24/poses").exists():
        from fetch_rehab24 import verify_or_fetch
        verify_or_fetch(args.verify_only); sources+=" + REHAB24-6 projected GT"
    npy_files=list(data.rglob("*.npy"))
    size=sum(p.stat().st_size for p in npy_files)
    files=len(npy_files)
    if args.with_hsipu_probe or (data/"hsipu2/HSiPu2").exists():
        from audit_hsipu2_probe import verify_or_fetch
        probe=verify_or_fetch(download=not args.verify_only)
        size+=probe["raw_pose_bytes"]; files+=probe["raw_pose_files"]
        sources+=" + HSiPu2 format probe"
    if size>201_000_000: raise ValueError("Raw pose subset exceeds the approximately 200 MB budget")
    print(json.dumps({"verified":True,"raw_pose_bytes":size,"raw_pose_files":files,
        "npy_files":len(npy_files),
        "complete_video_downloaded":False,"source":sources}))


if __name__=="__main__": main()
