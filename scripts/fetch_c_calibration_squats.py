"""Retrieve only the preregistered Kinect squat members from UI-PRMD."""
from argparse import ArgumentParser
from urllib.parse import quote

from fetch_c_symmetry_floor import fetch


def members(incorrect, *, transfer=False):
    folder = "Incorrect Segmented Movements" if incorrect else "Segmented Movements"
    suffix = "_inc" if incorrect else ""
    people = range(5, 9) if transfer else range(1, 5)
    reps = range(1, 4) if incorrect else range(3 if transfer else 1, 6)
    return [f"{folder}/Kinect/{kind}/m01_s{subject:02}_e{rep:02}_{kind.lower()}{suffix}.txt"
            for subject in people for rep in reps
            for kind in ("Angles", "Positions")]


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("group", choices=("correct", "incorrect"))
    parser.add_argument("--transfer", action="store_true", help="Untouched s05-s08 query members")
    args = parser.parse_args()
    group = args.group
    names = members(group == "incorrect", transfer=args.transfer)
    archive = names[0].split("/")[0] + ".zip"
    fetch(("ui_transfer_" if args.transfer else "ui_") + group,
          "https://zenodo.org/api/records/23104965/files/" + quote(archive) + "/content",
          213516724 if group == "incorrect" else 206962745, names, 14_000_000)
