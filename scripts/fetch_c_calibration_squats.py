"""Retrieve only the preregistered Kinect squat members from UI-PRMD."""
from argparse import ArgumentParser
from urllib.parse import quote

from fetch_c_symmetry_floor import fetch


def members(incorrect):
    folder = "Incorrect Segmented Movements" if incorrect else "Segmented Movements"
    suffix = "_inc" if incorrect else ""
    return [f"{folder}/Kinect/{kind}/m01_s{subject:02}_e{rep:02}_{kind.lower()}{suffix}.txt"
            for subject in range(1, 5) for rep in range(1, 4 if incorrect else 6)
            for kind in ("Angles", "Positions")]


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("group", choices=("correct", "incorrect"))
    group = parser.parse_args().group
    names = members(group == "incorrect")
    archive = names[0].split("/")[0] + ".zip"
    fetch("ui_" + group, "https://zenodo.org/api/records/23104965/files/" + quote(archive) + "/content",
          213516724 if group == "incorrect" else 206962745, names, 14_000_000)
