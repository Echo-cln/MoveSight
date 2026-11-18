"""Extract only planned MM-Fit RGB windows at original presentation timestamps."""

import io
import json
from argparse import ArgumentParser
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile

from fetch_c_optical_transfer import ROOT, ranged, urls_for

MANIFEST = ROOT / "docs/C/evidence/stance_followup/mmfit_sources.json"


class MovieRanges(io.RawIOBase):
    """Seekable, bounded public MP4 blocks with a repeatable local cache."""

    BLOCK = 512 * 1024

    def __init__(self, session, size, cache):
        self.urls = urls_for(7672767, session + "_rgb.mp4")
        self.size, self.pos = size, 0
        self.folder = cache / (session + "_ranges")
        self.folder.mkdir(parents=True, exist_ok=True)
        self.used = {}

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, offset, whence=0):
        new = (0, self.pos, self.size)[whence] + offset
        if not 0 <= new <= self.size:
            raise ValueError("Seek outside source")
        self.pos = new
        return new

    def read(self, size=-1):
        length = min(self.size - self.pos, size if size >= 0 else self.size)
        if length > 2_000_000:
            raise ValueError("Decoder requested an unexpectedly large buffer")
        chunks = []
        while length:
            first = self.pos // self.BLOCK * self.BLOCK
            last = min(self.size, first + self.BLOCK) - 1
            path = self.folder / f"{first}-{last}.bin"
            if (
                first not in self.used
                and sum(x["bytes"] for x in self.used.values()) + last - first + 1 > 18_000_000
            ):
                raise ValueError("Per-recording small-sample read budget exceeded")
            if not path.is_file():
                data = ranged(self.urls, first, last, self.size)
                with NamedTemporaryFile(dir=self.folder, delete=False) as f:
                    f.write(data)
                Path(f.name).replace(path)
            block = path.read_bytes()
            if len(block) != last - first + 1:
                raise ValueError("Incomplete cached movie block")
            if first not in self.used:
                self.used[first] = {"bytes": len(block), "sha256": sha256(block).hexdigest()}
            count = min(length, last + 1 - self.pos)
            chunks.append(block[self.pos - first : self.pos - first + count])
            self.pos += count
            length -= count
        return b"".join(chunks)


def extract(session, size, intervals, cache):
    import av

    frames_dir = cache / session
    frames_dir.mkdir(parents=True, exist_ok=True)
    windows = []
    with (
        MovieRanges(session, size, cache) as reader,
        av.open(
            reader, format="mov", buffer_size=65536, options={"probesize": "32768", "analyzeduration": "0"}
        ) as container,
    ):
        (stream,) = container.streams.video
        rate, origin = Fraction(stream.average_rate), stream.start_time
        if origin is None or rate <= 0:
            raise ValueError("No known RGB timestamp origin or rate")
        for first, last in intervals:
            container.seek(origin + int(Fraction(first, 1) / rate / stream.time_base), stream=stream)
            pixels = sha256()
            seen = []
            for frame in container.decode(stream):
                ordinal = (frame.pts * frame.time_base - origin * stream.time_base) * rate
                if ordinal.denominator != 1:
                    raise ValueError("Movie is not on a constant presentation grid")
                number = int(ordinal)
                if number < first:
                    continue
                if number > last:
                    break
                image = frame.to_image().convert("RGB")
                pixels.update(image.tobytes())
                image.save(frames_dir / f"{number}.png", compress_level=1)
                seen.append(number)
            if seen != list(range(first, last + 1)):
                raise ValueError("Decoded window has missing or repeated frames")
            windows.append({"first": first, "last": last, "decoded_rgb24_sha256": pixels.hexdigest()})
        record = {
            "session": session,
            "record": "7672767",
            "source_bytes": size,
            "rate": str(rate),
            "time_base": str(stream.time_base),
            "start_pts": origin,
            "source_frames": stream.frames,
            "width": stream.width,
            "height": stream.height,
            "windows": windows,
            "range_blocks": {str(k): v for k, v in sorted(reader.used.items())},
        }
    destination = cache / (session + "_windows.json")
    if destination.exists():
        saved = json.loads(destination.read_text(encoding="utf8"))
        for field in (
            "session",
            "record",
            "source_bytes",
            "rate",
            "time_base",
            "start_pts",
            "source_frames",
            "width",
            "height",
        ):
            if record[field] != saved[field]:
                raise ValueError("Cached movie metadata changed: " + field)
        by_interval = {(v["first"], v["last"]): v for v in saved["windows"]}
        for v in windows:
            key = v["first"], v["last"]
            if v != by_interval.setdefault(key, v):
                raise ValueError("Cached decoded RGB changed")
        for offset, item in saved["range_blocks"].items():
            if item != record["range_blocks"].setdefault(offset, item):
                raise ValueError("Cached source block changed")
        record["windows"] = [by_interval[k] for k in sorted(by_interval)]
    with NamedTemporaryFile(mode="w", encoding="utf8", dir=cache, delete=False) as tmp:
        json.dump(record, tmp, indent=2)
        tmp.write("\n")
    Path(tmp.name).replace(destination)
    return record


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--session", required=True)
    parser.add_argument("--cache", type=Path, default=ROOT / "data/public/c_mmfit_windows")
    args = parser.parse_args()
    sources = json.loads(MANIFEST.read_text(encoding="utf8"))["sessions"]
    if args.session not in sources:
        parser.error("Choose a session in the source manifest")
    source = sources[args.session]
    expected = {(v["first"], v["last"]): v["decoded_rgb24_sha256"] for v in source["windows"]}
    if len(expected) not in (1, 2) or any(not 0 < hi - lo <= 155 for lo, hi in expected):
        parser.error("Unexpected source window size")
    decoded = extract(args.session, source["source_bytes"], list(expected), args.cache)
    got = {(v["first"], v["last"]): v["decoded_rgb24_sha256"] for v in decoded["windows"]}
    if not all(got[key] == digest for key, digest in expected.items()):
        raise ValueError("Decoded source differs from the published RGB hashes")
    print(json.dumps(decoded["windows"]))
