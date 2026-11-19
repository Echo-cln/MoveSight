"""Read just the 16 preselected FMS episode trajectories from individual verified RAR members."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fetch_c_fms_keyframes import digest, extract_rar_member
from inventory_c_fms_timed_sources import FILE_ID, SIZE
from study_c_side_pushups import ROOT, read, sha256, write_json

EVIDENCE = ROOT / "docs/C/evidence/effectiveness"
PLAN = ROOT / "configs/c_fms_timed_pilot.json"
INVENTORY = EVIDENCE / "fms_motion_inventory.json"


def selection():
    data = read(INVENTORY)
    enrolled = {
        r["person"] for r in read(EVIDENCE / "fms_confirmed_depth.json")["rows"]
    }
    members = {r["name"]: r for r in data["side_members"]}
    selected = []
    for task in ("squat_expert", "trunk_expert"):
        group = [
            r
            for r in data[task]
            if r["episode"] == 2
            and len(r["side_skeleton_candidates"]) == 1
            and (task == "trunk_expert" or r["person"] in enrolled)
        ]
        part = []
        for truth in ("pass", "fail"):
            ranked = sorted(
                (members[r["side_skeleton_candidates"][0]]["bytes"], r["image"], r)
                for r in group
                if r["reference"] == truth
            )
            for _, _, r in ranked[:4]:
                part.append(
                    {
                        **r,
                        "task": task,
                        "member": members[r["side_skeleton_candidates"][0]],
                    }
                )
        if len({r["person"] for r in part}) != 8:
            raise ValueError("Non-distinct or missing registered people")
        selected.extend(part)
    if sum(r["member"]["bytes"] for r in selected) != 2511834:
        raise ValueError("Registered pilot member sizes changed")
    return selected


def capture(cache, out):
    if out.exists():
        raise FileExistsError(out)
    rows = selection()

    def one(row):
        member = row["member"]
        a, b = member["range"]
        contents, packed_sha = extract_rar_member(
            cache / "skeleton" / f"{a}-{b}.bin",
            FILE_ID,
            SIZE,
            (a, b),
            member["header_sha256"],
            "Skeleton data/Side/" + member["name"],
        )
        path = cache / "trajectories" / member["name"]
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(contents)
        return {**row, "packed_sha256": packed_sha, "json_sha256": digest(contents)}

    with ThreadPoolExecutor(3) as pool:
        captured = list(pool.map(one, rows))
    write_json(
        out,
        {
            "plan_sha256": sha256(PLAN),
            "inventory_sha256": sha256(INVENTORY),
            "new_source_bytes": 2511834,
            "rows": captured,
        },
    )
    print("verified members:", len(captured))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cache", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    capture(args.cache, args.out)
