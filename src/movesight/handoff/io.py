"""Strict JSON and non-destructive output helpers shared by CLI and local API."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile


def load_json(path: str | Path):
    def reject_constant(value):
        raise ValueError(f"Non-finite JSON constant: {value}")

    return json.loads(Path(path).read_text(encoding="utf-8-sig"), parse_constant=reject_constant)


def write_json(path: str | Path, data, *, overwrite: bool = False) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    # Exclusive creation is the default, including under concurrent API requests.
    if not overwrite:
        with target.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(payload)
        return target
    with NamedTemporaryFile("w", encoding="utf-8", dir=target.parent, delete=False) as stream:
        temp = Path(stream.name)
        stream.write(payload)
    try:
        os.replace(temp, target)
    finally:
        temp.unlink(missing_ok=True)
    return target


def file_hash(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def phases_from_file(path: str | Path) -> list[dict]:
    value = load_json(path)
    if isinstance(value, dict):
        value = value.get("phases")
    if not isinstance(value, list):
        raise ValueError("Phase file must be an array or an object with a phases array")
    for phase in value:
        if not isinstance(phase, dict) or any(type(phase.get(k)) is not int for k in ("start_frame", "end_frame")):
            raise ValueError("Fill every phase start_frame/end_frame with ORIGINAL decoded integer frame IDs")
    return value
