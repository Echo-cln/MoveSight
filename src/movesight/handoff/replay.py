"""Optional local-only exporter for matched original video frames."""
from __future__ import annotations

from pathlib import Path
import struct
from tempfile import TemporaryDirectory
from time import monotonic_ns
from uuid import uuid4
import zlib

from .io import file_hash, write_json


def _write_png(path, rgb):
    """Serialize a decoded RGB24 frame losslessly, without an imaging dependency."""
    height, width, channels = rgb.shape
    if channels != 3 or rgb.dtype.name != "uint8":
        raise ValueError("Expected RGB24 input")

    def chunk(tag, content):
        return struct.pack(">I", len(content)) + tag + content + struct.pack(">I", zlib.crc32(tag + content))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    raw = b"".join(b"\x00" + row.tobytes() for row in rgb)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
                     + chunk(b"IDAT", zlib.compress(raw, 2)) + chunk(b"IEND", b""))


def _decode_selected(video, expected, rotation, dest, role):
    import numpy as np
    from movesight.contracts.models import SourceSpec
    from movesight.vision.source import RGBFrameSource

    decoder = RGBFrameSource()
    pending = dict(expected)
    try:
        decoder.open(SourceSpec("file", file_path=str(video)), str(uuid4()), monotonic_ns())
        while pending:
            read = decoder.read()
            if read.status != "frame" or not read.frame:
                raise ValueError(f"{role}: required frame not found")
            frame = read.frame
            number = frame.meta.frame_id
            if number not in pending:
                continue
            if pending.pop(number) != frame.meta.t_ms:
                raise ValueError(f"{role}: video timestamp mismatch at frame {number}")
            rgb = np.rot90(frame.rgb, k=-(rotation // 90)) if rotation else frame.rgb
            _write_png(dest / f"{role}-{number}.png", rgb)
    finally:
        decoder.close()


def _pairs(report, top):
    for item in [report, *report.get("series", {}).get("additional_reports", [])]:
        if item["status"] != "compared":
            continue
        selected = item["provenance"].get("user_stages", {}).get("selected", {})
        cycle = selected.get("index", 1)
        for diff in item["differences"][:top]:
            yield cycle, diff["phase_name_zh"], diff["label_zh"], diff["suggestion"], diff["evidence"]
        if not item["differences"]:
            # Use a scored phase's actual paired sample. Do not invent a difference.
            candidates = [p for p in item["phases"] if p["alignment"] and p["metrics"]]
            if candidates:
                phase = candidates[len(candidates) // 2]
                path = phase["alignment"]
                yield cycle, phase["name_zh"], "容差内配对帧", "本次未见超出容差的差异。", path[len(path) // 2]


def export_pairs(report, user_video, reference_video, out, top=1):
    """Re-read both explicit local files, never use an input path from the report."""
    if type(top) is not int or not 1 <= top <= 5:
        raise ValueError("Choose 1..5 matched observations per cycle")
    target = Path(out)
    if target.exists():
        raise FileExistsError("Choose a new replay directory")
    sources = {}
    for role, video in (("user", user_video), ("reference", reference_video)):
        source = report["provenance"][role + "_source"]
        if source.get("kind") != "video" or file_hash(video) != source.get("sha256"):
            raise ValueError(f"{role}: provide the exact source video used for analyze")
        rotation = source.get("rotation_degrees_clockwise_after_metadata_rotation", 0)
        if rotation not in (0, 90, 180, 270):
            raise ValueError("Invalid rotation")
        sources[role] = (Path(video).resolve(), rotation)
    rows = []
    expected = {role: {} for role in sources}
    lines = ["# 动作原帧对照", "", "仅列出证据完整的周期。图片为分析时对应的画面，时序指标请结合原片回看。", ""]
    for cycle, phase, label, cue, evidence in _pairs(report, top):
        row = {"cycle": cycle, "phase": phase, "metric": label, "suggestion": cue}
        lines += [f"## 第 {cycle} 次 · {phase} · {label}", "", cue, ""]
        for role, title in (("user", "用户"), ("reference", "参考")):
            number, time = evidence[role + "_frame_id"], evidence[role + "_t_ms"]
            if type(number) is not int or number < 0 or not isinstance(time, (float, int)) or time < 0:
                raise ValueError("Invalid frame address")
            if expected[role].setdefault(number, time) != time:
                raise ValueError("Conflicting timestamps")
            image = f"{role}-{number}.png"
            row[role] = {"frame_id": number, "t_ms": time, "file": image}
            lines += [f"{title}第 {number} 帧，{time/1000:.3f} 秒", "", f"![{title}]({image})", ""]
        rows.append(row)
    if not rows:
        raise ValueError("No fully compared cycle with a traceable frame pair")
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent) as scratch:
        dest = Path(scratch) / "replay"
        dest.mkdir()
        for role, (video, rotation) in sources.items():
            _decode_selected(video, expected[role], rotation, dest, role)
        write_json(dest / "index.json", {"action_id": report["action_id"], "pairs": rows})
        (dest / "index.md").write_text("\n".join(lines), encoding="utf-8")
        dest.rename(target)
    return {"pairs": len(rows), "out": str(target.resolve())}
