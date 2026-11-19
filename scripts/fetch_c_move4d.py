"""Fetch only the prospectively selected Move4D squat landmark tables."""

import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CATALOG = "https://data.mendeley.com/public-api/datasets/493s6f753v"
PLAN = ROOT / "configs/c_move4d_transfer.json"


def fetch(out, plan=PLAN):
    import requests

    out.mkdir(parents=True, exist_ok=True)
    response = requests.get(CATALOG, timeout=45)
    response.raise_for_status()
    catalog = response.json()
    if catalog["version"] != 2:
        raise ValueError("Review the source release before fetching")
    people = json.loads(plan.read_text(encoding="utf-8"))["participants"]
    selected = sorted(
        (
            f
            for f in catalog["files"]
            if "__SQUATS__" in f["filename"]
            and f["filename"].endswith(("__AL.trc", "__KP3D.trc"))
            and f["filename"].split("_")[1] in people
        ),
        key=lambda f: f["filename"],
    )
    if len(selected) != 2 * len(people):
        raise ValueError("Expected both landmark tables for each selected participant")
    manifest = {}
    for f in selected:
        target = out / f["filename"]
        spec = f["content_details"]
        if target.exists():
            data = target.read_bytes()
        else:
            r = requests.get(spec["download_url"], timeout=60)
            r.raise_for_status()
            data = r.content
        digest = hashlib.sha256(data).hexdigest()
        if len(data) != spec["size"] or digest != spec["sha256_hash"]:
            raise ValueError(f"Source mismatch: {target.name}")
        if not target.exists():
            target.write_bytes(data)
        manifest[f["filename"]] = {
            "bytes": len(data),
            "sha256": digest,
            "file_id": f["id"],
        }
    (out / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    print(len(manifest), sum(f["bytes"] for f in manifest.values()))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--plan", type=Path, default=PLAN)
    args = p.parse_args()
    fetch(args.out, args.plan)
