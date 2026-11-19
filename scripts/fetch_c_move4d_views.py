"""Select two calibrated Move4D virtual cameras from the first squat and read bounded JSON byte ranges."""

import argparse
import hashlib
import json
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import requests
from fetch_c_move4d import CATALOG

HEADER = re.compile(rb'\{\s*"frame":\s*(\d+),\s*"camera":\s*(\d+)')
CAM_IDS = sorted(range(48), key=str)


def selected_views(rows, kp):
    up = np.array([0.0, 1.0, 0.0])
    standing = np.mean(kp[:, 23:25, 1] - kp[:, 27:29, 1], axis=1)
    stable = np.isfinite(standing) & (standing >= np.nanquantile(standing, 0.8))
    lateral = np.median((kp[:, 11] - kp[:, 12])[stable], axis=0)
    lateral[1] = 0
    lateral /= np.linalg.norm(lateral)
    forward = np.cross(lateral, up)
    toes = np.median((kp[:, 31:33] - kp[:, 29:31])[stable].mean(axis=1), axis=0)
    forward *= np.sign(forward @ toes)
    if not np.isclose(np.linalg.norm(forward), 1):
        raise ValueError("Unresolved forward axis")
    dirs = {}
    for cam, row in rows.items():
        mat = np.asarray(row["proj_matrix"]).reshape(3, 4)
        # Resolve homogeneous sign by the depth of the observed participant.
        point = np.r_[np.median(kp[stable, 23:25].mean(axis=1), axis=0), 1.0]
        view = -np.sign(mat[2] @ point) * mat[2, :3]
        dirs[cam] = view / np.linalg.norm(view)
    return {
        "front": min(rows, key=lambda c: (-round(float(dirs[c] @ forward), 7), c)),
        "side": min(rows, key=lambda c: (-round(abs(float(dirs[c] @ lateral)), 7), c)),
    }


def fetch(root, person, selection, align=False):
    catalog = requests.get(CATALOG, timeout=45)
    catalog.raise_for_status()
    trc = next(root.glob(f"TDB_{person}_*__SQUATS__KP3D.trc"))
    expected = json.loads((root / "manifest.json").read_text(encoding="utf-8"))[
        trc.name
    ]
    if hashlib.sha256(trc.read_bytes()).hexdigest() != expected["sha256"]:
        raise ValueError("Changed source orientation trajectory")
    filename = trc.name.replace("__KP3D.trc", "__KP2D.json")
    release = catalog.json()
    if release["version"] != 2:
        raise ValueError("Unexpected Move4D release")
    spec = next(f for f in release["files"] if f["filename"] == filename)[
        "content_details"
    ]
    size = spec["size"]
    samples = np.loadtxt(trc, skiprows=6)
    kp = samples[:, 2:].reshape(-1, 33, 3)
    kp[(kp == -1).all(axis=2)] = np.nan
    cache = root / ("ranges" if person == "001" else "ranges_" + person)
    cache.mkdir(exist_ok=True)
    with requests.get(
        spec["download_url"], headers={"Range": "bytes=0-0"}, stream=True, timeout=60
    ) as r:
        if (
            r.status_code != 206
            or r.headers.get("Content-Range") != f"bytes 0-0/{size}"
        ):
            raise ValueError("Source does not support bounded reads")
        url, etag = r.url, r.headers["ETag"]
    thread = threading.local()

    def read_range(bounds):
        a, b = bounds
        target = cache / f"{a}_{b}.partial"
        if target.is_file() and target.stat().st_size == b - a + 1:
            return
        if not hasattr(thread, "session"):
            thread.session = requests.Session()
        for attempt in range(3):
            try:
                with thread.session.get(
                    url,
                    params={"selection": f"{a}-{b}"},
                    headers={
                        "Range": f"bytes={a}-{b}",
                        "If-Match": etag,
                        "Accept-Encoding": "identity",
                    },
                    stream=True,
                    timeout=25,
                ) as r:
                    if (
                        r.status_code != 206
                        or r.headers.get("Content-Range") != f"bytes {a}-{b}/{size}"
                        or r.headers.get("ETag") != etag
                    ):
                        raise ValueError("Changed source or ignored range")
                    data = r.content
                if len(data) != b + 1 - a:
                    raise ValueError("Incomplete range")
                target.write_bytes(data)
                return
            except requests.RequestException:
                if attempt == 2:
                    raise

    step = size / (len(samples) * 48)
    anchors = {}
    records = {}

    def parse():
        for path in cache.glob("*.partial"):
            start = int(path.stem.split("_")[0])
            raw = path.read_bytes()
            for match in HEADER.finditer(raw):
                frame, cam = map(int, match.groups())
                rank = frame * 48 + CAM_IDS.index(cam)
                anchors[rank] = start + match.start()
                right = raw.find(b"}", match.end())
                if right >= 0:
                    row = json.loads(raw[match.start() : right + 1])
                    records[frame, cam] = row

    read_range((0, 163999))
    parse()
    orientations = {cam: records[0, cam] for cam in CAM_IDS if (0, cam) in records}
    if len(orientations) != len(CAM_IDS):
        # A source frame can omit an image; use other early calibration rows for its direction.
        read_range((164000, min(size - 1, 327999)))
        parse()
        for (frame, cam), row in sorted(records.items()):
            orientations.setdefault(cam, row)
    if not orientations:
        raise ValueError("No measured camera orientations in the early source frames")
    selected = selected_views(orientations, kp)
    frames = range(len(samples))
    if selection:
        registered = json.loads(selection.read_text(encoding="utf-8"))["rows"]
        frames = sorted(
            {
                i
                for r in registered
                if r["person"] == person and r["truth"]["torso"] in ("pass", "fail")
                for i in range(r["first"], r["last"] + 1)
            }
        )
        if not frames:
            raise ValueError(
                "No definite registered torso reference for this participant"
            )
        selected = {"side": selected["side"]}
    target_rows = {(frame, c) for frame in frames for c in selected.values()}
    wanted = set(target_rows)
    if align:
        wanted.update((frame, CAM_IDS.index(cam)) for frame, cam in target_rows)
    for attempt in range(4):
        missing = sorted(wanted - records.keys())
        if not missing:
            break
        anchor = np.array(
            sorted(anchors.items()) + [(len(samples) * 48, size)], dtype=float
        )
        widths = (2200, 3200, 5000, 7200)
        half = widths[attempt]
        spans = set()
        for frame, cam in missing:
            rank = frame * 48 + CAM_IDS.index(cam)
            pos = round(np.interp(rank, anchor[:, 0], anchor[:, 1]))
            spans.add((max(0, pos - half), min(size - 1, pos + int(step) + half)))
        with ThreadPoolExecutor(10) as pool:
            list(pool.map(read_range, sorted(spans)))
        parse()
    absence = {}
    for frame, cam in sorted(wanted - records.keys()):
        rank = frame * 48 + CAM_IDS.index(cam)
        lower = max((i for i in anchors if i < rank), default=None)
        upper = min((i for i in anchors if i > rank), default=None)
        if lower is None or upper is None:
            raise ValueError(
                "Cannot distinguish missing source data from an incomplete range"
            )
        a, b = anchors[lower], min(size - 1, anchors[upper] + 96)
        read_range((a, b))
        raw = (cache / f"{a}_{b}.partial").read_bytes()
        seen = [int(m[1]) * 48 + CAM_IDS.index(int(m[2])) for m in HEADER.finditer(raw)]
        if not seen or seen != sorted(seen) or seen[0] != lower or seen[-1] != upper:
            raise ValueError("Incomplete or unordered source-row bracket")
        if rank not in seen:
            absence[frame, cam] = {
                "missing_row": cam,
                "bracket_bytes": [a, b],
                "bracket_sha256": hashlib.sha256(raw).hexdigest(),
            }
    parse()
    if wanted - records.keys() - absence.keys():
        raise ValueError("Unrecovered source data without proof of absence")
    extracted = []
    for frame, cam in sorted(target_rows):
        row = records.get(
            (frame, cam),
            {
                "frame": frame,
                "camera": cam,
                "proj_matrix": None,
                "keypoints_scores": None,
            },
        )
        if align:
            image_id = CAM_IDS.index(cam)
            image = records.get((frame, image_id), {})
            row = {
                **row,
                "keypoints_scores": image.get("keypoints_scores"),
                "source_image_row_id": image_id,
            }
        missing = [
            absence[frame, i]
            for i in {cam, CAM_IDS.index(cam) if align else cam}
            if (frame, i) in absence
        ]
        if missing:
            row = {
                **row,
                "source_absence": sorted(missing, key=lambda x: x["missing_row"]),
            }
        extracted.append(row)
    output = {
        "filename": filename,
        "file_sha256": spec["sha256_hash"],
        "etag": etag,
        "views": selected,
        "records": extracted,
    }
    if len(orientations) != len(CAM_IDS):
        output["missing_orientation_ids"] = sorted(set(CAM_IDS) - set(orientations))
    target = root / (
        "views_aligned_" + person + ".json"
        if align
        else "views.json"
        if person == "001"
        else f"views_{person}.json"
    )
    target.write_text(
        json.dumps(output, separators=(",", ":"), allow_nan=False), encoding="utf-8"
    )
    intervals = sorted(
        tuple(map(int, p.stem.split("_"))) for p in cache.glob("*.partial")
    )
    end = -1
    count = 0
    for a, b in intervals:
        count += max(0, b - max(end + 1, a) + 1)
        end = max(end, b)
    print(
        selected,
        len(wanted),
        "distinct source bytes",
        count,
        "saved SHA-256",
        hashlib.sha256(target.read_bytes()).hexdigest(),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cache", type=Path, required=True)
    p.add_argument(
        "--person", choices=("001", "002", "006", "007", "011", "012"), default="001"
    )
    p.add_argument(
        "--selection",
        type=Path,
        help="Published reference table for the participant's registered block",
    )
    p.add_argument(
        "--align",
        action="store_true",
        help="Use the camera-to-observation mapping verified independently by frame-zero reprojection",
    )
    args = p.parse_args()
    if (args.person == "001") != (args.selection is None):
        p.error(
            "The first participant uses full views; the registered follow-up uses selected source intervals"
        )
    fetch(args.cache, args.person, args.selection, args.align)
