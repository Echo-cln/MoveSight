"""Inspect the source measurements for the six unresolved V0.6 examples.

RGB reads only the necessary portions of four public MP4 members. Crops stay
in the specified local output directory. The 3D comparison uses the original
2D decision's exact evidence frames, without choosing another turning point.
"""
import argparse
from collections import defaultdict
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from fetch_zip_members import RemoteZip
from movesight.coaching.public_sample import sha256

EVIDENCE = ROOT / "docs/C/evidence/v060"
TARGETS = EVIDENCE / "next_evidence_targets.json"
RGB_URL = "https://zenodo.org/api/records/23018128/files/videos.zip/content"
JOINTS_URL = "https://zenodo.org/api/records/13305826/files/3d_joints.zip/content"
PM031_3D_SHA256 = "334d73ec41da573833c7a2371e3c67577bd2d0fffd504e887ce6840e10d62c98"


class CurlZip(RemoteZip):
    """Same checked ZIP ranges, using curl's connection fallback on dual-stack hosts."""
    def _request(self, range_header):
        match = re.fullmatch(r"bytes=(\d+)-(\d+)", range_header)
        if not match:
            raise ValueError("Expected an explicit bounded range")
        first, last = map(int, match.groups())
        length = last - first + 1
        with tempfile.TemporaryDirectory() as directory:
            headers = Path(directory) / "headers"
            for _ in range(3):
                if length > self.max_transfer_bytes - self.transferred_bytes:
                    raise ValueError("Network download budget exhausted")
                process = subprocess.run(["curl", "--silent", "--show-error", "--fail", "--connect-timeout", "8",
                        "--max-time", "30", "--max-filesize", str(length), "--range", f"{first}-{last}",
                        "--dump-header", str(headers), self.url], capture_output=True, check=False)
                self.transferred_bytes += len(process.stdout)
                if process.returncode:
                    continue
                raw = headers.read_bytes()
                statuses = re.findall(rb"(?m)^HTTP/\S+ (\d+)", raw)
                ranges = re.findall(rb"(?im)^Content-Range:\s*(bytes \d+-\d+/\d+)\s*$", raw)
                if not statuses or statuses[-1] != b"206" or not ranges or len(process.stdout) != length:
                    raise OSError("Partial ZIP response did not match the requested interval")
                return ranges[-1].decode("ascii"), process.stdout
        raise OSError("Bounded curl reads failed: " + process.stderr.decode(errors="replace").strip())


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def scan_pushup(out, cached_3d=None):
    import numpy as np

    target = load_json(TARGETS)["projection_ambiguity"]
    first, last = target["first"], target["last"]
    member = "Ex3/PM_031-30fps.npy"
    if cached_3d:
        provenance = load_json(cached_3d / "manifest.json")
        path = cached_3d / Path(member).name
        if (provenance["member"] != member or provenance["source_url"] != JOINTS_URL
                or sha256(path) != provenance["stored_sha256"]):
            raise ValueError("Cached 3D input does not match its source manifest")
    else:
        path = out / Path(member).name
        with RemoteZip(JOINTS_URL, max_transfer_bytes=1_800_000, expected_archive_bytes=551298977) as remote:
            with zipfile.ZipFile(remote) as archive:
                entry = archive.getinfo(member)
                path.write_bytes(archive.read(entry))  # zipfile checks this member's CRC
                provenance = {"source_url": JOINTS_URL, "member": member, "member_bytes": entry.file_size,
                              "stored_sha256": sha256(path), "member_zip_crc32": f"{entry.CRC:08x}",
                              "archive_bytes": remote.size, "network_bytes_this_extraction": remote.transferred_bytes}
        save_json(out / "manifest.json", provenance)
    if provenance["member_zip_crc32"] != "418e8e3e" or sha256(path) != PM031_3D_SHA256:
        raise ValueError("3D input differs from the reviewed archive member")
    projected = ROOT / target["pose_file"]
    original = load_json(ROOT / "docs/C/evidence/v050/model_annotations_verified/review_manifest.json")
    clip = next(c for c in original["clips"] if c["clip_id"] == target["clip_id"])
    if (sha256(projected) != clip["pose_sha256"] or clip["pose_file"] != target["pose_file"]
            or (clip["first"], clip["last"], clip["camera"]) != (first, last, 17)):
        raise ValueError("2D source, camera or interval differs from the frozen review")
    two_d = np.load(projected, allow_pickle=False)
    three_d = np.load(path, allow_pickle=False)
    if three_d.shape == (len(two_d), 26, 4) and np.all(three_d[first:last + 1, :, 3] == 1):
        # The released 30 FPS array appends a constant homogeneous coordinate.
        three_d = three_d[:, :, :3]
    if (two_d.ndim != 3 or two_d.shape[1:] != (26, 2)
            or three_d.shape != (len(two_d), 26, 3) or not 0 <= first <= last < len(two_d)):
        raise ValueError("Expected synchronized 30 FPS joint arrays")
    with (EVIDENCE / "model_comparison/predictions.jsonl").open(encoding="utf-8") as source:
        prediction, = (r for r in map(json.loads, source) if r["clip_id"] == target["clip_id"]
                       and r["check_id"] == "pushup_range" and r["variant"] == "observable_0.25")
    rows = {}
    for side, (arm, forearm, hand) in {"left": (7, 8, 9), "right": (12, 13, 14)}.items():
        verdict = prediction["detail"]["sides"][side]
        start, end = verdict["first_evidence_frame"], verdict["last_evidence_frame"]
        if not first <= start <= end <= last:
            raise ValueError("Decision evidence outside the repetition")
        pairs = []
        for frame in range(start, end + 1):
            result = {"frame": frame}
            for key, array in (("projected_deg", two_d), ("mocap_3d_deg", three_d)):
                upper = array[frame, arm] - array[frame, forearm]
                lower = array[frame, hand] - array[frame, forearm]
                length = np.linalg.norm(upper) * np.linalg.norm(lower)
                if not np.isfinite(length) or length < 1e-9:
                    raise ValueError(f"Unresolved source segment at frame {frame}")
                cosine = np.clip(np.dot(upper, lower) / length, -1.0, 1.0)
                result[key] = float(np.degrees(np.arccos(cosine)))
            pairs.append(result)
        rows[side] = pairs
    save_json(out / "pushup.json", {"clip_id": target["clip_id"], "first": first, "last": last,
              "input_3d": provenance, "input_2d_sha256": clip["pose_sha256"], "fps": 30,
              "reference": "synchronized motion-capture joint geometry", "rule_prediction": prediction["prediction"],
              "frozen_model_reference": prediction["reference"], "sides": rows})


def review_pixels(container, stream, target, out):
    import numpy as np
    from PIL import Image, ImageDraw

    first, last = target["first"], target["last"]
    source = ROOT / target["pose_file"]
    if sha256(source) != target["pose_sha256"]:
        raise ValueError("Pose hash differs from the locked target")
    points = np.load(source, allow_pickle=False, mmap_mode="r")[first:last + 1]
    width, height = stream.codec_context.width, stream.codec_context.height
    # Use one fixed crop throughout the repetition. The RGB is not overlaid
    # with pose predictions, so detector drift remains visible to the reviewer.
    sample_ids = sorted({first + round((last - first) * n / 8) for n in range(9)})
    sheet = Image.new("RGB", (3 * 270, 3 * 290), "white")
    draw = ImageDraw.Draw(sheet)
    lower_body = points[:, 23:33, :2].reshape(-1, 2)
    if len(points) != last - first + 1 or not np.all(np.isfinite(lower_body)):
        raise ValueError("Invalid crop coordinates")
    low, high = np.min(lower_body, axis=0), np.max(lower_body, axis=0)
    lower = np.floor((low - [.055, .03]) * [width, height]).astype(int)
    upper = np.ceil((high + [.055, .025]) * [width, height]).astype(int)
    box = tuple(map(int, [max(0, lower[0]), max(0, lower[1]), min(width, upper[0]), min(height, upper[1])]))
    if box[0] >= box[2] or box[1] >= box[3]:
        raise ValueError("Empty crop")
    fps = Fraction(stream.average_rate)
    origin = stream.start_time
    if fps != 30 or origin is None:
        raise ValueError("Expected a 30 FPS recording with a known timestamp origin")
    container.seek(origin + int(Fraction(first, 30) / stream.time_base), stream=stream)
    seen = []
    selected = []
    for frame in container.decode(stream):
        frame_number = (frame.pts * frame.time_base - origin * stream.time_base) * fps
        if frame_number.denominator != 1:
            raise ValueError("Decoded timestamp is off the source frame grid")
        index = int(frame_number)
        if index < first:
            continue
        if index > last:
            break
        seen.append(index)
        if index in sample_ids:
            pixels = frame.to_image().convert("RGB")
            if pixels.size != (width, height):
                raise ValueError("Decoder dimensions changed")
            selected.append({"frame": index, "pts": frame.pts, "time_base": str(frame.time_base),
                             "rgb24_sha256": hashlib.sha256(pixels.tobytes()).hexdigest()})
            crop = pixels.crop(box)
            crop.thumbnail((266, 258))
            y, x = divmod(sample_ids.index(index), 3)
            sheet.paste(crop, (270 * x + (270 - crop.width) // 2, 290 * y + 22))
            draw.text((270 * x + 6, 290 * y + 4), f"{target['clip_id']}   frame {index}", fill="black")
        if index == last:
            break
    if seen != list(range(first, last + 1)) or [row["frame"] for row in selected] != sample_ids:
        raise ValueError("Decoded frames do not exactly cover the annotated interval")
    image = out / (target["clip_id"] + ".jpg")
    sheet.save(image, quality=93)
    return {"clip_id": target["clip_id"], "person": target["person"], "camera": target["camera"],
            "first": first, "last": last, "decoded_frames": len(seen), "sampled_frames": selected,
            "crop_xyxy": box, "image_sha256": sha256(image), "pose_sha256": target["pose_sha256"]}


def review_knees(out, *, resume=False, transport=RemoteZip):
    import av
    from audit_video_dimensions import MemberView

    groups = defaultdict(list)
    for row in load_json(TARGETS)["priority_knee_clips"]:
        groups[(row["person"], row["camera"])].append(row)
    manifest = out / "knees.json"
    result = load_json(manifest) if resume and manifest.exists() else {
        "source_url": RGB_URL, "archive_bytes": 8433934055, "samples_per_interval": 9, "movies": []}
    if result["source_url"] != RGB_URL or result["archive_bytes"] != 8433934055:
        raise ValueError("Resume directory belongs to another source")
    completed = set()
    all_targets = {t["clip_id"]: t for items in groups.values() for t in items}
    for movie in result["movies"]:
        for clip in movie["clips"]:
            target = all_targets[clip["clip_id"]]
            if (clip["clip_id"] in completed
                    or any(clip[k] != target[k] for k in ("person", "camera", "first", "last", "pose_sha256"))
                    or sha256(out / (clip["clip_id"] + ".jpg")) != clip["image_sha256"]):
                raise ValueError("Previously decoded review page or clip identity changed")
            completed.add(clip["clip_id"])
    if completed == set(all_targets):
        return
    previous_bytes = result.get("range_response_bytes", 0)
    with transport(RGB_URL, max_transfer_bytes=32_000_000 - previous_bytes,
                   expected_archive_bytes=result["archive_bytes"]) as remote:
        with zipfile.ZipFile(remote) as archive:
            for (person, camera), targets in groups.items():
                targets = [t for t in targets if t["clip_id"] not in completed]
                if not targets:
                    continue
                stem = f"ex6_{person}_cam{camera}"
                meta = load_json(ROOT / "data/public/rehab26/metadata" / (stem + ".json"))
                entry = archive.getinfo(meta["member"])
                if entry.compress_type != zipfile.ZIP_STORED:
                    raise ValueError("Random access requires a stored video member")
                remote.seek(entry.header_offset)
                head = remote.read(30)
                if head[:4] != b"PK\x03\x04":
                    raise ValueError("Unexpected ZIP local header")
                name_bytes, extra_bytes = struct.unpack_from("<HH", head, 26)
                base = entry.header_offset + 30 + name_bytes + extra_bytes
                with av.open(MemberView(remote, base, entry.file_size), format="mov", buffer_size=192 * 1024,
                             options={"probesize": "32768", "analyzeduration": "0"}) as container:
                    stream, = container.streams.video
                    if (stream.codec_context.width, stream.codec_context.height) != (meta["width"], meta["height"]):
                        raise ValueError("Video dimensions differ from the same-camera pose metadata")
                    clips = [review_pixels(container, stream, target, out) for target in targets]
                result["movies"].append({"member": meta["member"], "uncompressed_member_bytes": entry.file_size,
                                         "source_zip_crc32": f"{entry.CRC:08x}", "clips": clips})
                result["range_response_bytes"] = previous_bytes + remote.transferred_bytes
                staged = manifest.with_suffix(".tmp")
                save_json(staged, result)
                staged.replace(manifest)
                print(stem, result["range_response_bytes"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study", choices=("knees", "pushup"))
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--cached-3d", type=Path, help="Local 3D member and its extraction manifest")
    parser.add_argument("--resume", action="store_true", help="Continue a partial RGB extraction from verified pages")
    parser.add_argument("--curl", action="store_true", help="Use curl for bounded RGB reads")
    args = parser.parse_args()
    if (args.resume or args.curl) and args.study != "knees":
        parser.error("--resume and --curl apply only to RGB review")
    args.out.mkdir(parents=True, exist_ok=args.resume)
    if args.study == "knees":
        review_knees(args.out, resume=args.resume, transport=CurlZip if args.curl else RemoteZip)
    else:
        scan_pushup(args.out, args.cached_3d)
