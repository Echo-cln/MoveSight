"""Search preselected six-second optical intervals and pair only the planned positive subjects."""

from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path

import numpy as np
from fetch_c_dual_prefixes import CACHE, EVIDENCE, ROOT, fetch_prefix
from study_c_dual_squat import optical, paired_study, smooth, valleys_and_cycles
from study_c_rotation_order import band
from study_c_side_pushups import load_config, read, write_json


def sources(people, seconds, both):
    lock = read(EVIDENCE / "dual_scout_inventory.json")
    jobs = [
        (archive, n, v["bytes"], entry)
        for archive, v in lock.items()
        for n, entry in v["members"].items()
        if n.split("/")[1] in people and (both or n.endswith(".trc"))
    ]
    root = CACHE / f"first_{seconds}s"
    with ThreadPoolExecutor(3) as pool:
        hashes = dict(pool.map(partial(fetch_prefix, seconds=seconds, cache=root), jobs))
    return root, hashes


def study(out):
    plan = read(ROOT / "configs/c_dual_error_screen.json")
    seconds = plan["window_s"]
    cfg = load_config(ROOT / "configs/experimental_shoulder_travel.json")
    root, hashes = sources(plan["people"], seconds, False)
    cases = []
    for person in plan["people"]:
        height, signals = optical(root / f"02_markerbased_data/{person}/Squat.trc", seconds)
        time = np.arange(len(height)) * 1000 / 120
        bands = {k: band(s, time, cfg.rules) for k, s in signals.items()}
        _, cycles = valleys_and_cycles(smooth(height[::4]))
        cases.append(
            {
                "person": person,
                "measurement": bands,
                "complete_cycles": [
                    {
                        "first": a * 4,
                        "turn": t * 4,
                        "last": (b + 1) * 4 - 1,
                        "midpoint": band(
                            signals["midpoint"][a * 4 : (b + 1) * 4], time[a * 4 : (b + 1) * 4], cfg.rules
                        ),
                    }
                    for a, t, b in cycles
                ],
            }
        )
    selected = [r["person"] for r in cases if r["measurement"]["midpoint"]["verdict"] == "fail"][:2]
    details = None
    more = {}
    if selected:
        later, more = sources(selected, 12, True)
        details = paired_study(selected, later, 12)
    expected = EVIDENCE / "dual_error_screen.json"
    if expected.exists():
        old = read(expected)
        if old["screening_sha"] != hashes or old["confirmation_sha"] != more:
            raise ValueError("Published optical screening sources changed")
    write_json(
        out,
        {
            "screening_sha": hashes,
            "confirmation_sha": more,
            "screen": cases,
            "selected": selected,
            "confirmation": details,
        },
    )
    print([(r["person"], r["measurement"]["midpoint"]) for r in cases], selected, flush=True)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    if a.out.exists():
        p.error("Use a new output file")
    study(a.out)
