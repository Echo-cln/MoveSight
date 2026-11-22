"""Select Penn Action clips from their original action/view tags and recover the source JPEGs."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from fetch_c_camera_evidence import publish
from study_c_side_pushups import ROOT, read, sha256, write_json

PLAN = ROOT / "configs/c_penn_floor_confirmation.json"
GRID = range(1150,1801,50)


def acquire(root, names, bound, cap):
    """Reserve a full response bound for each in-flight request before sending it."""
    cfg = read(PLAN)
    def transfer(name):
        dest=root/name
        u="https://www.kaggle.com/api/v1/datasets/download/"+cfg["mirror"]+"?"+urlencode(
            {"datasetVersionNumber":cfg["version"],"filename":"Penn_Action/"+name})
        errors = []
        for _ in range(2):
            try:
                with urlopen(Request(u,headers={"Accept-Encoding":"identity","User-Agent":"MoveSight-C-research",
                                                "Range":f"bytes=0-{bound-1}"}),
                             timeout=15) as res:
                    if int(res.headers.get("Content-Length",0)) > bound:
                        raise ValueError("Individual Penn member exceeds allocation")
                    payload=res.read(bound)
                    if len(payload) >= bound:
                        raise ValueError("Unbounded Penn member")
                if name.endswith(".mat"):
                    if not payload.startswith(b"MATLAB 5.0"):
                        raise ValueError("Expected Penn joint annotation")
                elif not payload.startswith(b"\xff\xd8") or not payload.endswith(b"\xff\xd9"):
                    raise ValueError("Expected a complete original JPEG")
                publish(dest,payload)
                return
            except OSError as exc:
                errors.append(str(exc))
        raise OSError("Cannot read "+name+": "+" | ".join(errors))

    pending=[s for s in names if not (root/s).exists()]
    spent=sum(f.stat().st_size for f in root.glob("**/*") if f.is_file() and f.suffix in {".mat",".jpg"})
    with ThreadPoolExecutor(8) as pool:
        while pending:
            n=min(len(pending),8,(cap-spent)//bound)
            if n<=0:
                return
            batch,pending=pending[:n],pending[n:]
            list(pool.map(transfer,batch))
            spent+=sum((root/s).stat().st_size for s in batch)


def label(root,i):
    from scipy.io import loadmat
    file=root/f"labels/{i:04}.mat"
    data=loadmat(file,variable_names=("action","pose","nframes","train"),squeeze_me=True)
    return dict(action=str(data["action"]),view=str(data["pose"]),nframes=int(data["nframes"]),
                train=int(data["train"]),sha256=sha256(file),bytes=file.stat().st_size)


def pushup(data):
    return str(data["action"]).lower().replace("_","").replace(" ","") in {"pushup","pushups"}


def roster(root,out):
    cap=read(PLAN)["max_bytes"]
    def inspect(ids):
        ids=sorted(set(ids))
        acquire(root,[f"labels/{i:04}.mat" for i in ids],128000,cap)
        return {i:label(root,i) for i in ids}
    index=inspect(GRID)
    if not any(pushup(x) for x in index.values()):
        index.update(inspect(range(50,2327,50)))
    hits=[i for i,d in index.items() if pushup(d)]
    if hits:
        lo,hi=max(1,min(hits)-50),min(2326,max(hits)+50)
        index.update(inspect(range(lo,hi+1,5)))
    cases=[i for i,d in sorted(index.items()) if pushup(d) and not d["train"]]
    side=[i for i in cases if index[i]["view"].lower() in {"left","right","side","left_side","right_side"}]
    choices=side or cases
    size=min(8,len(choices))
    selected = [choices[round(j*(len(choices)-1)/max(1,size-1))] for j in range(size)]
    write_json(out,dict(plan_sha256=sha256(PLAN),index={f"{i:04}":d for i,d in index.items()},
                        selected=[f"{i:04}" for i in selected],labels_bytes=sum(d["bytes"] for d in index.values())))
    print([(i,index[i]["view"],index[i]["nframes"]) for i in selected],flush=True)


def frames(root,manifest,out):
    cfg=read(PLAN)
    m=read(manifest)
    if m["plan_sha256"]!=sha256(PLAN):
        raise ValueError("Sampling plan changed")
    results={}
    for key in m["selected"]:
        last=min(120,m["index"][key]["nframes"])
        files=[f"frames/{key}/{i:06}.jpg" for i in range(1,last+1)]
        acquire(root,files,192000,cfg["max_bytes"])
        rows=[dict(frame=i+1,sha256=sha256(root/f),bytes=(root/f).stat().st_size)
              for i,f in enumerate(files) if (root/f).exists()]
        if [r["frame"] for r in rows]!=list(range(1,len(rows)+1)):
            raise ValueError("Non-contiguous acquired JPEGs")
        results[key]=rows
        print(key,len(rows),"/",last,flush=True)
    write_json(out,dict(plan_sha256=sha256(PLAN),roster_sha256=sha256(manifest),frames=results,
                        unique_source_bytes=m["labels_bytes"]+sum(r["bytes"] for rows in results.values() for r in rows)))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("task",choices=("roster","frames"))
    p.add_argument("--cache",type=Path,required=True)
    p.add_argument("--manifest",type=Path)
    p.add_argument("--out",type=Path,required=True)
    args=p.parse_args()
    if args.out.exists():
        raise FileExistsError(args.out)
    if args.task=="roster":
        roster(args.cache,args.out)
    else:
        frames(args.cache,args.manifest,args.out)
