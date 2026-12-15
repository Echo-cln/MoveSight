"""Verify or prepare the ignored MediaPipe Pose Landmarker Lite model locally.

Use an existing models/ or web/models/ copy, --source FILE, or opt in to
downloading Google's float16/1 model with --download. Never replace a user file.
"""
from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from urllib.request import urlopen


ROOT = Path(__file__).resolve().parents[1]
NAME = "pose_landmarker_lite.task"
SHA256 = "59929e1d1ee95287735ddd833b19cf4ac46d29bc7afddbbf6753c459690d574a"
SIZE = 5_777_746
URL = ("https://storage.googleapis.com/mediapipe-models/pose_landmarker/"
       "pose_landmarker_lite/float16/1/" + NAME)


def verified_bytes(stream) -> bytes:
    data = stream.read(SIZE + 1)
    if len(data) != SIZE or hashlib.sha256(data).hexdigest() != SHA256:
        raise ValueError(f"Expected {NAME} ({SIZE} bytes, SHA-256 {SHA256}). "
                         "Check the source. No existing file was changed.")
    return data


def prepare(source: Path | None = None, *, download: bool = False) -> Path:
    target = ROOT / "models" / NAME
    if source is not None and download:
        raise ValueError("Select only one input: --source or --download.")
    if target.exists():
        with target.open("rb") as stream:
            verified_bytes(stream)
        return target
    if download:
        with urlopen(URL, timeout=60) as stream:
            data = verified_bytes(stream)
    else:
        source = source or ROOT / "web" / "models" / NAME
        if not source.is_file():
            raise FileNotFoundError(f"No local model at {source}. Pass --source FILE "
                                    "or --download to fetch Google's pinned model.")
        with source.open("rb") as stream:
            data = verified_bytes(stream)
    target.parent.mkdir(parents=True, exist_ok=True)
    # Publish the fully verified file without overwriting a concurrent install.
    with TemporaryDirectory(dir=target.parent) as scratch:
        temp = Path(scratch) / NAME
        temp.write_bytes(data)
        if os.name == "nt":
            temp.rename(target)  # Windows refuses to replace an existing file.
        else:
            os.link(temp, target)
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument("--source", type=Path, metavar="FILE",
                        help="Local pose_landmarker_lite.task from an existing installation")
    inputs.add_argument("--download", action="store_true",
                        help="Download the pinned Google model if the local model is absent")
    args = parser.parse_args()
    try:
        target = prepare(args.source, download=args.download)
    except (ValueError, OSError) as exc:
        print(f"Model preparation failed: {exc}", file=sys.stderr)
        return 1
    print(f"Verified {target}\nSHA-256 {SHA256}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
