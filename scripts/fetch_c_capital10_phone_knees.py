"""Fetch the two authorised Capital 10 phone prefixes using the already cached ZIP index."""

import argparse
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from confirm_c_capital10_phone_knees import PLAN, phone
from screen_c_small_squat_extension import EVIDENCE, SECONDS, RangeBudget
from study_c_side_pushups import read, sha256, write_json

ARCHIVE = "03_markerless_data.zip"


def cached_entries(cache, members):
    ledger = read(EVIDENCE / "capital_four.json")["range_ledger"]
    parts = sorted(
        (v for v in ledger.values() if v["archive"] == ARCHIVE),
        key=lambda v: v["first"],
    )
    if (
        len(parts) != 2
        or parts[0]["last"] + 1 != parts[1]["first"]
        or parts[1]["bytes"] != 22
    ):
        raise ValueError("Missing previously frozen directory")
    packets = []
    for part in parts:
        path = cache / "ranges" / f"{ARCHIVE}-{part['first']}-{part['last']}.bin"
        if sha256(path) != part["sha256"]:
            raise ValueError("Cached public ZIP index changed")
        packets.append(path.read_bytes())
    with ZipFile(BytesIO(b"".join(packets))) as archive:
        result = {}
        for name in members:
            member = archive.getinfo(name)
            if member.compress_type != 8:
                raise ValueError("Unexpected source compression")
            result[name] = (
                member.header_offset + parts[0]["first"],
                member.compress_size,
            )
    return result


def acquire(directory_cache, cache, out):
    if out.exists():
        raise FileExistsError(out)
    plan = read(PLAN)
    members = [f"03_markerless_data/10/{view}/Squat.csv" for view in ("front", "side")]
    if plan["source_members"] != members or (
        plan["person"],
        plan["duration_seconds"],
    ) != ("10", SECONDS):
        raise ValueError("The participant, clips or time interval changed")
    entries = cached_entries(directory_cache, members)
    budget = RangeBudget(cache)
    budget.cap = min(
        plan["optional_phone_budget_bytes"],
        plan["total_cap_bytes"] - plan["existing_source_bytes"],
    )
    files = {}
    for name, view in zip(members, ("front", "side"), strict=True):
        path = budget.prefix(ARCHIVE, name, entries[name])
        if path is None:
            raise ValueError("Remaining approved bytes cannot complete both prefixes")
        raw = phone(path, "10", view, SECONDS)
        if len(raw) != 30 * SECONDS:
            raise ValueError("Wrong phone timeline")
        files[name] = {"sha256": sha256(path), "unpacked_bytes": path.stat().st_size}
    added = sum(v["bytes"] for v in budget.ledger.values())
    write_json(
        out,
        {
            "plan_sha256": sha256(PLAN),
            "source": plan["source_record"],
            "previous_bytes": plan["existing_source_bytes"],
            "additional_unique_source_bytes": added,
            "total_unique_source_bytes": plan["existing_source_bytes"] + added,
            "range_ledger": budget.ledger,
            "input_files": files,
        },
    )
    print(added, "new bytes;", plan["existing_source_bytes"] + added, "cumulative")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory-cache", type=Path, required=True)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    acquire(args.directory_cache, args.cache, args.out)
