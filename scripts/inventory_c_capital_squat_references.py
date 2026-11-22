"""Count all optical squat references available locally, including cycles across old prefix boundaries."""

import argparse
import re
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from confirm_c_external_squat import optical_data
from confirm_c_knee_cached_tail import recover, screen
from fetch_c_external_motion import EVIDENCE, OPTICAL, PHONE, capital_entries
from study_c_frontal_knee_alignment import RULES
from study_c_side_pushups import ROOT, load_config, read, sha256, write_json

PREFIXES = ROOT / "docs/C/evidence/camera_followup/dual_prefixes.json"
TAIL = EVIDENCE / "knee_cached_tail.json"
MATCHED = EVIDENCE / "knee_matched_controls.json"


def squat_members(extension, archive):
    entries = capital_entries(extension, archive)
    pattern = (
        r"02_markerbased_data/(\d+)/Squat\.trc"
        if archive == OPTICAL
        else r"03_markerless_data/(\d+)/front/Squat\.csv"
    )
    return {m[1]: n for n in entries if (m := re.fullmatch(pattern, n))}


def run(cache, extension, phones, dual, out):
    old = read(PREFIXES)
    paired = read(MATCHED)["rows"]
    old_donors = {r["person"] for r in paired}
    positive_donors = {r["person"] for r in paired if r["reference"] == "fail"}
    rules = load_config(RULES).rules
    optical, frontal = (
        squat_members(extension, OPTICAL),
        squat_members(extension, PHONE),
    )
    people = {}
    counts = Counter()
    with TemporaryDirectory() as directory:
        work = Path(directory)
        actual = recover(cache, extension, phones, work)
        if actual != read(TAIL)["archives"]:
            raise ValueError(
                "Cached member reconstruction differs from the previous receipts"
            )
        for person, member in sorted(optical.items()):
            if person in actual[OPTICAL]:
                root, meta = work, actual[OPTICAL][person]
            elif member in old:
                root, meta = dual, {"member": member, "seconds": 30, **old[member]}
            else:
                people[person] = {"status": "no verified local optical prefix"}
                continue
            signals, height = optical_data(root, meta, meta["seconds"])
            rows = screen(signals, height, 0, rules)
            by_label = Counter(v["verdict"] for v in rows)
            counts.update(by_label)
            camera = frontal.get(person)
            camera_info = actual[PHONE].get(person)
            if camera in old:
                if sha256(dual / camera) != old[camera]["sha256"]:
                    raise ValueError("Archived front phone changed")
                if camera_info is None or camera_info["seconds"] < 30:
                    camera_info = {"seconds": 30, "member": camera, **old[camera]}
            for_trial = "Capital/" + person
            people[person] = {
                "status": "screened",
                "optical": {k: meta[k] for k in ("seconds", "member", "sha256")},
                "confirmed_front": None
                if camera_info is None
                else {k: camera_info[k] for k in ("seconds", "member", "sha256")},
                "trained_panel_seen": for_trial in old_donors,
                "positive_in_trained_panel": for_trial in positive_donors,
                "counts": dict(by_label),
                "rows": rows,
            }
    missing = sorted(frontal.keys() - optical.keys())
    positive = [p for p, v in people.items() if v.get("counts", {}).get("fail", 0)]
    unpaired = [p for p in positive if not people[p]["positive_in_trained_panel"]]
    write_json(
        out,
        {
            "source_bytes_added": 0,
            "archive": "Capital official TRC and COCO front squat members",
            "rule": "Same pelvic centers, sustained thresholds and whole-cycle segmentation as the cached tail study, with no minimum prior cutoff. One longest verified local optical prefix per available participant.",
            "compressed_receipts_sha256": sha256(TAIL),
            "earlier_prefix_receipts_sha256": sha256(PREFIXES),
            "prior_panel_sha256": sha256(MATCHED),
            "catalog_front_people": sorted(frontal),
            "catalog_optical_people": sorted(optical),
            "front_people_without_an_optical_squat_member": missing,
            "optical_counts": dict(counts),
            "positive_people": positive,
            "positive_people_without_prior_paired_positive": unpaired,
            "people": people,
        },
    )
    print(
        "all local optical cycles",
        counts,
        "positive people",
        positive,
        "without a prior paired positive",
        unpaired,
        "phone present but squat TRC absent from official optical archive",
        missing,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("cache", "previous-optical", "previous-phones", "out"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument(
        "--dual", type=Path, default=ROOT / "data/public/c_camera_followup/dual"
    )
    a = parser.parse_args()
    if a.out.exists():
        raise FileExistsError(a.out)
    run(a.cache, a.previous_optical, a.previous_phones, a.dual, a.out)
