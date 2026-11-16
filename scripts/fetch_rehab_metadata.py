"""Fetch MP4 headers only, for the ten selected research recordings."""
import json
from pathlib import Path
from read_remote_video_metadata import read

root=Path(__file__).resolve().parents[1]/"data/public/rehab26/metadata"
root.mkdir(parents=True,exist_ok=True)
for person in ("Petra","Terka","Honza","Mima","Vasil"):
    for cam in (1,3):
        name=f"ex6_{person}_cam{cam}"
        dest=root/(name+".json")
        if dest.exists():
            continue
        for attempt in range(3):
            try:
                value=read("https://zenodo.org/records/23018128/files/videos.zip?download=1",f"videos/ex6/{name}.mp4")
                dest.write_text(json.dumps(value,indent=2)+"\n",encoding="utf-8")
                print(name,value["width"],value["height"],value["metadata_bytes"],flush=True)
                break
            except OSError:
                if attempt==2:
                    raise
