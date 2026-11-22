"""Copy only push-up windows, losslessly, from the research benchmark on its native clock."""

import argparse
import hashlib
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import Request, urlopen

from fetch_c_camera_evidence import publish
from fetch_c_external_motion import CachedRanges, ledger
from study_c_side_pushups import ROOT, read, sha256, write_json

PLAN = ROOT / "configs/c_qevd_external_floor.json"


def windows(samples):
    planned = {}
    for row in samples:
        transitions = sorted(
            row["transitions"]["detections"], key=lambda t: t["support"][0]
        )
        for j, event in enumerate(transitions):
            if "push" not in event["label"].lower():
                continue
            who = row["video_id"]
            if (
                who in planned
                or j + 1 >= len(transitions)
                or row["metadata"]["frame_rate"] != 30
            ):
                raise ValueError("Unsupported native benchmark transition sequence")
            a = event["support"][0] - 1
            b = transitions[j + 1]["support"][0] - 2
            if not 0 <= a < b < row["metadata"]["total_frame_count"]:
                raise ValueError("Invalid native source window")
            planned[who] = (a, b, row)
    return planned


def copy_window(remote, path, a, b):
    import av

    pixel_hash = hashlib.sha256()
    with TemporaryDirectory(dir=path.parent) as tmp:
        partial = Path(tmp) / "window.nut"
        with (
            av.open(remote) as source,
            av.open(str(partial), "w", format="nut") as dest,
        ):
            v = source.streams.video[0]
            if v.average_rate != 30:
                raise ValueError("Native frame rate changed")
            start = v.start_time or 0
            source.seek(start + int(Fraction(a, 30) / v.time_base), stream=v)
            target = dest.add_stream("ffv1", rate=30)
            target.width, target.height, target.pix_fmt = (
                v.width,
                v.height,
                v.format.name,
            )
            count = 0
            for frame in source.decode(v):
                pos = (frame.pts - start) * v.time_base * 30
                if pos < a:
                    continue
                if pos > b:
                    break
                if pos != a + count:
                    raise ValueError("Missing or mistimed original video frame")
                pixel_hash.update(frame.to_ndarray(format="rgb24").tobytes())
                frame.pts, frame.time_base = count, Fraction(1, 30)
                for packet in target.encode(frame):
                    dest.mux(packet)
                count += 1
            for packet in target.encode():
                dest.mux(packet)
        if count != b - a + 1:
            raise ValueError("Incomplete original exercise window")
        decoded = hashlib.sha256()
        with av.open(str(partial)) as check:
            frames = 0
            for f in check.decode(video=0):
                if f.pts * f.time_base != Fraction(frames, 30):
                    raise ValueError("Lossless cache changed a time stamp")
                decoded.update(f.to_ndarray(format="rgb24").tobytes())
                frames += 1
        if frames != count or decoded.digest() != pixel_hash.digest():
            raise ValueError("Lossless cache changed decoded RGB pixels")
        publish(path, partial.read_bytes())
    return pixel_hash.hexdigest()


def run(cache, metadata, out):
    plan = read(PLAN)
    if not metadata.exists():
        request = Request(
            plan["mirror"] + "samples.json", headers={"Accept-Encoding": "identity"}
        )
        with urlopen(request, timeout=20) as response:
            data = response.read(plan["metadata_bytes"] + 1)
        if len(data) != plan["metadata_bytes"]:
            raise ValueError("Unexpected metadata size")
        publish(metadata, data)
    candidates = windows(read(metadata)["samples"])
    if set(candidates) != set(plan["order"]):
        raise ValueError("Source transitions and registered sessions disagree")
    cache.mkdir(parents=True, exist_ok=True)
    acquired = {}
    for key in plan["order"]:
        a, b, row = candidates[key]
        url = plan["mirror"] + row["filepath"]
        archive = CachedRanges(
            [url],
            row["metadata"]["size_bytes"],
            cache / "ranges" / key,
            plan["max_range_bytes"],
        )
        path = cache / (key + ".nut")
        try:
            digest = copy_window(archive, path, a, b)
        except (ValueError, OSError) as exc:
            if "budget exhausted" not in str(exc):
                raise
            break
        acquired[key] = dict(
            source=row["filepath"],
            original_zero_based_frames=[a, b],
            rgb_sha256=digest,
            local_sha256=sha256(path),
            frames=b - a + 1,
        )
        print(key, a, b, archive.added, flush=True)
    blocks = ledger(cache / "ranges")
    write_json(
        out,
        dict(
            plan_sha256=sha256(PLAN),
            metadata_sha256=sha256(metadata),
            members=acquired,
            not_acquired=[k for k in plan["order"] if k not in acquired],
            blocks=blocks,
            unique_source_bytes=sum(r["bytes"] for r in blocks.values()),
        ),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cache", type=Path, required=True)
    p.add_argument("--metadata", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    if args.out.exists():
        raise FileExistsError(args.out)
    run(args.cache, args.metadata, args.out)
