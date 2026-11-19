"""Make a local, blinded second-reader packet from checksum-verified original floor clips."""

import argparse
import csv
import io
import os
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from study_c_late_floor import LABELS, SOURCES
from study_c_side_pushups import decoded_frames, inventory, locked_inputs, sha256

# Order by opaque source ID so the packet order does not expose the sampling strata.
CLIPS = sorted((
    "06612c4b", "71a66f52", "e6293755", "a450c190", "b833002d",
    "235bcdc2", "9b0fc853", "dae62fcb", "b0cb41b2", "9d38a6e2",
))
REVIEW_FIELDS = ("片段", "支撑", "幅度", "躯干", "塌腰程度", "原片证据帧", "观察依据或遮挡情况")
GUIDE = """请逐条播放 R01 至 R10，在 review.csv 每行填写一次动作的判断。可慢放或逐帧查看。
片段保留原像素尺度，裁掉部分背景和声音。底部标出原片帧号（从 0 开始）与原片时间。
先确认支撑，填「掌趾」「其他」或「不清」。观察近侧肘和肩在最低点的位置。
上臂接近水平或肩达到肘高，可填「足幅」。下探很小、反向时肘仍明显伸展，可填「浅幅」。
机位或遮挡使两者难分时填「不清」。幅度与躯干分别判断。
看下降、最低及起身阶段，记录髋相对肩踝线的位置及是否持续，躯干填「平直」「塌腰」「撅髋」或「不清」。
如判塌腰，程度填「轻度」「明显」或「不清」，并写清可见依据。其他情形的程度栏可留空。
衣物或遮挡使髋中心难以定位时请在观察栏说明。在证据栏填支持判断的原片帧号。
请只根据片段独立填写，再将完成的 CSV 交给项目负责人。质疑原片或无法判断也是有效的复核结果。

片段来源 A Multi-View Raw Video Dataset of Seven Fitness Exercises with Good/Bad Form Labels, v3
作者 Duddela Sai Prashanth, Priya Kamath, Rakshith Bhandary, S Ashlesh Pai, Pratham PN, Advith P, Abhishek Mashetty
https://doi.org/10.17632/kgbb3yn47p.3
授权 CC BY 4.0 https://creativecommons.org/licenses/by/4.0/
"""


def excerpt(source, clip, rep, review_id):
    import av
    from PIL import Image, ImageDraw

    x0, y0, x1, y1 = clip["roi"]
    width, height = x1 - x0, y1 - y0
    ms = Fraction(1, 1000)
    payload = io.BytesIO()
    source_times = []
    with av.open(payload, "w", format="mp4") as out:
        stream = out.add_stream("libx264", rate=15)
        stream.width = width + width % 2
        stream.height = height + height % 2 + 32
        stream.pix_fmt = "yuv420p"
        stream.options = {"crf": "17"}
        stream.codec_context.time_base = ms
        for frame_id, pts, raw in decoded_frames(source, rep["first"], rep["last"]):
            if not (0 <= x0 < x1 <= raw.width and 0 <= y0 < y1 <= raw.height):
                raise ValueError(f"Crop falls outside original frame in {review_id}")
            canvas = Image.new("RGB", (stream.width, stream.height))
            canvas.paste(raw.crop(clip["roi"]), (0, 0))
            caption = f"{review_id}    frame {frame_id}    {pts} ms"
            ImageDraw.Draw(canvas).text((8, height + 5), caption, fill="white", font_size=16)
            source_times.append(pts)
            frame = av.VideoFrame.from_image(canvas)
            frame.time_base, frame.pts = ms, pts - source_times[0]
            for packet in stream.encode(frame):
                out.mux(packet)
        for packet in stream.encode():
            out.mux(packet)
    payload.seek(0)
    with av.open(payload) as verify:
        saved = [round(frame.pts * frame.time_base * 1000) for frame in verify.decode(video=0)]
    if len(saved) != rep["last"] - rep["first"] + 1 or saved != [t - source_times[0] for t in source_times]:
        raise ValueError(f"Export changed frame count or source timing for {review_id}")
    return payload.getvalue(), len(saved)


def prepare(output):
    labels, _ = locked_inputs(LABELS, SOURCES)
    videos = inventory()
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists():
        raise FileExistsError(output)
    sheet = io.StringIO(newline="")
    writer = csv.writer(sheet)
    writer.writerow(REVIEW_FIELDS)
    count = 0
    with TemporaryDirectory(dir=output.parent) as work:
        temp = Path(work) / "review.zip"
        with ZipFile(temp, "x", compression=ZIP_DEFLATED, compresslevel=1) as archive:
            for i, key in enumerate(CLIPS, 1):
                review_id = f"R{i:02d}"
                clip = labels[key]
                source = videos[key][0]
                if sha256(source) != clip["source_sha256"] or len(clip["reps"]) != 1:
                    raise ValueError(f"Source or interval changed for {review_id}")
                data, n = excerpt(source, clip, clip["reps"][0], review_id)
                archive.writestr(f"{review_id}.mp4", data)
                writer.writerow([review_id] + [""] * (len(REVIEW_FIELDS) - 1))
                count += n
            archive.writestr("review.csv", sheet.getvalue().encode("utf-8-sig"))
            archive.writestr("说明.txt", GUIDE.encode("utf-8-sig"))
        with ZipFile(temp) as archive:
            if bad := archive.testzip():
                raise ValueError(f"Damaged archive member {bad}")
        # Publish the complete archive once, without overwriting an existing review packet.
        os.link(temp, output)
    print(f"Verified {len(CLIPS)} silent excerpts, {count} frames, {output.stat().st_size} bytes.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    prepare(parser.parse_args().out)
