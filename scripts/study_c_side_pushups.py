"""Review real side-view floor push-ups from original RGB, then run C offline."""
import argparse
from collections import Counter
from contextlib import contextmanager
import csv
from fractions import Fraction
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
from statistics import median
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from movesight.coaching._core.contracts.reference import (
    AnalysisContext, EventMeta, FrameMeta, Landmark, MotionFrame, PoseFrame, RepEvent, SetContext,
)
from movesight.coaching._core.rules import evaluate_checks
from movesight.coaching.config import load_config
from movesight.coaching.geometry import angle_degrees
from movesight.coaching.io import write_json, write_jsonl
from movesight.coaching.public_sample import sha256
from fetch_c_symmetry_floor import CACHE, positive_reps

EVIDENCE = ROOT / "docs/C/evidence/v080"
LABELS = EVIDENCE / "floor_labels.json"
SOURCES = EVIDENCE / "floor_sources.json"
POSES = EVIDENCE / "floor_poses.jsonl.gz"
MODEL_SHA = "59929e1d1ee95287735ddd833b19cf4ac46d29bc7afddbbf6753c459690d574a"
JOINTS = (11, 12, 13, 14, 15, 16, 23, 24, 27, 28)
CHECKS = ("pushup_range", "pushup_trunk_control")
SIDES = ("left_side", "right_side")


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def semantic_hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def lock_sources(clips):
    """Connect author IDs linked by identical media before counting people."""
    rows = {}
    parent = {}

    def group(person):
        while person != parent[person]:
            person = parent[person]
        return person

    for key, (_, member, metadata) in clips.items():
        match = re.search(r"subject_(\d+)_push_up_(good|bad)_side", member)
        person = int(match[1])
        parent[person] = person
        rows[key] = dict(member=member, subject=person, author_clip_form=match[2], **metadata)
    seen = {}
    for key in sorted(rows, key=lambda k: (rows[k]["subject"], k)):
        row = rows[key]
        representative = seen.setdefault(row["sha256"], key)
        groups = sorted([group(row["subject"]), group(rows[representative]["subject"])])
        parent[groups[1]] = groups[0]
        row["representative"] = representative
    for row in rows.values():
        row["person_group"] = group(row["subject"])
        row["panel"] = "initial" if row["subject"] <= 13 else "continuation"
    return rows


def locked_inputs(labels_path=LABELS, sources_path=SOURCES):
    labels, sources = read(labels_path)["clips"], read(sources_path)
    if {key for key, row in sources.items() if key == row["representative"]} != set(labels):
        raise ValueError("Frozen labels do not cover every unique source")
    for key, clip in labels.items():
        if clip["source_sha256"] != sources[key]["sha256"] or clip["head_side"] not in ("left", "right"):
            raise ValueError("Invalid clip identity or viewing direction: " + key)
        previous = -1
        for rep in clip["reps"]:
            start, bottom, end = (rep[k] for k in ("first", "bottom", "last"))
            if not previous < start < bottom < end:
                raise ValueError("Overlapping or invalid source frames: " + key)
            if (rep["range"] not in ("pass", "shallow", "unknown") or
                    rep["trunk"] not in ("straight", "sag", "pike", "unknown")):
                raise ValueError("Invalid subtype: " + key)
            for field in ("range_frames", "trunk_frames"):
                if not rep[field] or not all(start <= i <= end for i in rep[field]):
                    raise ValueError("Visual evidence outside the repetition")
            previous = end
    return labels, sources


@contextmanager
def pose_output(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raise FileExistsError(path)
    with TemporaryDirectory(dir=path.parent, prefix=".pose-capture-") as directory:
        partial = Path(directory) / "poses.gz"
        with partial.open("xb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as out:
            yield out
        # Publish only a complete closed gzip. A concurrent winner keeps its own file.
        os.link(partial, path)


def capture(args, *, labels_path=LABELS, sources_path=SOURCES, clip_paths=None, frame_reader=None):
    import mediapipe as mp
    import numpy as np
    if sha256(args.model) != MODEL_SHA:
        raise ValueError("Unexpected MediaPipe Lite model")
    labels, sources = locked_inputs(labels_path, sources_path)
    if clip_paths is None:
        clip_paths = {k: v[0] for k, v in inventory().items()}
    if frame_reader is None:
        frame_reader = decoded_frames
    options = mp.tasks.vision.PoseLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=str(args.model)),
        running_mode=mp.tasks.vision.RunningMode.VIDEO, num_poses=1)
    with pose_output(args.out) as out:
        def emit(value):
            out.write((json.dumps(value, allow_nan=False, separators=(",", ":")) + "\n").encode())

        emit(dict(version=1, model=MODEL_SHA, joints=JOINTS, labels=semantic_hash(labels),
                  sources=semantic_hash(sources), mediapipe=mp.__version__))
        for key, clip in sorted(labels.items()):
            source = clip_paths[key]
            if sha256(source) != clip["source_sha256"]:
                raise ValueError("Source changed: " + key)
            x0, y0, x1, y1 = clip["roi"]
            last = max(rep["last"] for rep in clip["reps"]) + 1
            with mp.tasks.vision.PoseLandmarker.create_from_options(options) as model:
                for i, pts, image in frame_reader(source, 0, last):
                    w, h = image.size
                    if not (0 <= x0 < x1 <= w and 0 <= y0 < y1 <= h):
                        raise ValueError("Crop outside source: " + key)
                    crop = np.ascontiguousarray(image.crop((x0, y0, x1, y1)).convert("RGB"))
                    result = model.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=crop), pts)
                    values = []
                    if result.pose_landmarks:
                        for j in JOINTS:
                            p = result.pose_landmarks[0][j]
                            values.append([round((x0 + p.x*(x1-x0))/w, 7), round((y0 + p.y*(y1-y0))/h, 7),
                                           round(p.visibility, 7), round(p.presence, 7)])
                    emit([key, i, pts, w, h, values])
            if i != last:
                raise ValueError("Source ended before the requested exclusive boundary")
            print(key, last+1, flush=True)


def load_poses(path, labels, sources):
    clips = {key: [] for key in labels}
    with gzip.open(path, "rt", encoding="utf8") as stream:
        header = json.loads(next(stream))
        if (header["version"], header["model"], header["labels"], header["sources"], header["joints"]) != (
                1, MODEL_SHA, semantic_hash(labels), semantic_hash(sources), list(JOINTS)):
            raise ValueError("Pose fixture and locked inputs do not match")
        for line in stream:
            key, i, pts, w, h, points = json.loads(line)
            frames = clips[key]
            if i != len(frames) or (frames and pts <= frames[-1][1]) or len(points) not in (0, len(JOINTS)):
                raise ValueError("Invalid pose timeline: " + key)
            frames.append((i, pts, w, h, dict(zip(JOINTS, points))))
    for key, frames in clips.items():
        if len(frames) != max(r["last"] for r in labels[key]["reps"]) + 2:
            raise ValueError("Pose fixture ends at the wrong frame")
    return clips


def foreground(frame, clip):
    _, _, width, _, points = frame
    x0, _, x1, _ = clip["roi"]
    direction = 1 if clip["head_side"] == "left" else -1
    for side in (0, 1):
        if 11 + side in points:
            shoulder, ankle = points[11+side], points[27+side]
            if (min(shoulder[2:]) >= .5 and min(ankle[2:]) >= .5
                    and direction*(ankle[0]-shoulder[0])*width >= .3*(x1-x0)):
                return points
    return {}


def side_and_turn(frames, clip, settings):
    observations = [foreground(f, clip) for f in frames]
    sides = []
    for offset in (0, 1):
        ids = (11+offset, 13+offset, 15+offset, 23+offset, 27+offset)
        quality = [min(min(points[j][2:]) for j in ids) if points else 0. for points in observations]
        sides.append(median(quality))
    side = int(sides[1] > sides[0])
    arm = (11+side, 13+side, 15+side)
    angles = []
    for frame, points in zip(frames, observations):
        _, _, w, h, _ = frame
        if points and all(0 <= points[j][0] <= 1 and 0 <= points[j][1] <= 1
                          and points[j][2] >= settings.min_visibility and points[j][3] >= settings.min_presence
                          for j in arm):
            angles.append(angle_degrees(*[(points[j][0]*w, points[j][1]*h) for j in arm]))
        else:
            angles.append(None)
    candidates = []
    for k, angle in enumerate(angles):
        window = [v for v in angles[max(0,k-3):k+4] if v is not None]
        if angle is not None and len(window) >= 3:
            candidates.append((median(window), frames[k][0]))
    return side, min(candidates)[1] if candidates else None, observations


def rep_inputs(frames, clip, first, last, context, cfg, index):
    selected = frames[first:last+1]
    side, turn, observed = side_and_turn(selected, clip, cfg.rules)
    analysis = AnalysisContext(context)
    rep_id = f"{context.session_id}-rep-{index}"
    samples = []
    phase = None
    for (i, pts, w, h, _), points in zip(selected, observed):
        current = "unknown" if turn is None else (
            "lowering" if i < turn-3 else "rising" if i > turn+3 else "turning")
        if phase != current:
            phase, onset = current, pts
        meta = FrameMeta("1.0.1", context.session_id, i, pts, w, h, pts*1_000_000)
        landmarks = [None]*33
        for joint, (x,y,visibility,presence) in points.items():
            landmarks[joint] = Landmark(x, y, 0., visibility, presence)
        pose = PoseFrame(meta, tuple(landmarks), "tracked" if points else "no_person", SIDES[side],
                         "manual", None, (), analysis)
        motion = MotionFrame(meta, context.set_id, "pushup", phase, onset, rep_id, index-1,
                             True, (), None, None, analysis)
        samples.append((pose, motion))
    end = frames[last+1][1]
    meta = EventMeta("1.0.1", rep_id+"-end", context.session_id, context.set_id, 1, end, end*1_000_000, "motion")
    rep = RepEvent(meta, "rep.closed", rep_id, "pushup", index, "completed", selected[0][1], end, first, last+1, index, None)
    return {"side":SIDES[side], "measured_turn_frame":turn, "start_end_ms":[selected[0][1],end],
            "associated_frames":sum(bool(p) for p in observed), "frames":len(selected)}, samples, rep


def score_rep(frames, clip, first, last, context, cfg, index):
    detail, samples, rep = rep_inputs(frames, clip, first, last, context, cfg, index)
    checks = evaluate_checks(samples, rep, context, cfg.rules)
    return dict(detail, checks={c.check_id: {"verdict":c.verdict,"reason":c.reason_code,"evidence_ms":[c.start_ms,c.end_ms],
                                 "metrics":{m.code:m.value for m in c.metrics}} for c in checks})


def summarize(rows):
    tables = {}
    for name, classes, check in (("range", ("pass","shallow","unknown"), CHECKS[0]),
                                 ("trunk", ("straight","sag","pike","unknown"), CHECKS[1])):
        table = {}
        for kind in classes:
            subset = [r for r in rows if r["reference"][name] == kind]
            counts = Counter(r["checks"][check]["verdict"] for r in subset)
            table[kind] = {"reps":len(subset), "person_groups":sorted({r["person_group"] for r in subset}),
                           "predictions":{v:counts[v] for v in ("pass","fail","unknown")}}
        tables[name] = table
    return {"reps":len(rows), "person_groups": sorted({r["person_group"] for r in rows}), **tables}


def score_rows(labels, sources, poses, cfg):
    rows = []
    for key, clip in sorted(labels.items()):
        src = sources[key]
        context = SetContext(key, "set", 1, "pushup", "manual", "pushup_side_v1", CHECKS, cfg.digest(), "offline")
        for index, rep in enumerate(clip["reps"], 1):
            result = score_rep(poses[key], clip, rep["first"], rep["last"], context, cfg, index)
            rows.append(dict(clip=key, person_group=src["person_group"], source_subject=src["subject"],
                             variant=clip["variant"], panel=src["panel"], rep=index, first=rep["first"], last=rep["last"],
                             reference={k:rep[k] for k in ("bottom","range","trunk")}, **result))
    return rows


def score(args):
    labels, sources = locked_inputs()
    poses = load_poses(args.poses, labels, sources)
    cfg = load_config(ROOT/"configs/experimental_trunk_view.json")
    rows = score_rows(labels, sources, poses, cfg)
    ordinary = [r for r in rows if r["variant"] == "palms_toes_floor"]
    report = {"source_members":len(sources), "unique_clips":len(labels), "config_hash":cfg.digest(),
              "pose_fixture_sha256":sha256(args.poses), "all_unique":summarize(rows), "ordinary_floor":summarize(ordinary),
              "other_support":summarize([r for r in rows if r["variant"] != "palms_toes_floor"]),
              "ordinary_by_panel":{p:summarize([r for r in ordinary if r["panel"]==p]) for p in ("initial","continuation")}}
    args.out.mkdir(parents=True, exist_ok=False)
    write_jsonl(args.out/"repetitions.jsonl", rows)
    write_json(args.out/"report.json", report)
    print(json.dumps(report["ordinary_floor"]))


def association_pages(args, *, labels_path=LABELS, sources_path=SOURCES):
    """Show the tracked shoulder/arm/hip/ankle on the RGB subject at both ends and the bottom."""
    from PIL import Image, ImageDraw
    labels, sources = locked_inputs(labels_path, sources_path)
    poses = load_poses(args.poses, labels, sources)
    clips = inventory()
    args.out.mkdir(parents=True, exist_ok=False)
    slots = []
    for key, clip in sorted(labels.items()):
        if sha256(clips[key][0]) != clip["source_sha256"]:
            raise ValueError("Original video changed")
        anchors = [rep[k] for rep in clip["reps"] for k in ("first","bottom","last")]
        selected = {}
        for i, _, raw in decoded_frames(clips[key][0], min(anchors), max(anchors)):
            if i not in anchors:
                continue
            frame = poses[key][i]
            points = foreground(frame, clip)
            mark = ImageDraw.Draw(raw)
            w, h = raw.size
            for side, color in ((0, "lime"), (1, "cyan")):
                for a, b in ((11,13), (13,15), (11,23), (23,27)):
                    if not points or min(*points[a+side][2:], *points[b+side][2:]) < .5:
                        continue
                    ends = [(points[j+side][0]*w,points[j+side][1]*h) for j in (a,b)]
                    mark.line(ends,fill=color,width=max(3,w//200))
            raw = raw.crop(clip["roi"])
            raw.thumbnail((150,87))
            selected[i] = raw, bool(points)
        band = Image.new("RGB",(6*152,107),"white")
        draw = ImageDraw.Draw(band)
        for n,i in enumerate(anchors):
            img, associated = selected[i]
            band.paste(img,(n*152,0))
            draw.text((n*152,87),f"{key} {i} {'ok' if associated else 'missing'}",fill="black")
        slots.append(band)
    for start in range(0,len(slots),6):
        batch = slots[start:start+6]
        page = Image.new("RGB",(912,107*len(batch)),"white")
        for i,band in enumerate(batch):
            page.paste(band,(0,107*i))
        page.save(args.out / f"association_{start//6+1:02d}.jpg",quality=88)


def examples(args, *, labels_path=LABELS, sources_path=SOURCES):
    """Export the frozen positive instances as individually playable, silent RGB excerpts."""
    import av
    labels, sources = locked_inputs(labels_path, sources_path)
    clips = inventory()
    rows = []
    selected = list(positive_reps(labels))
    for key in {k for k,_,_ in selected}:
        if key not in clips or sha256(clips[key][0]) != labels[key]["source_sha256"]:
            raise ValueError("Download the verified originals with fetch_c_symmetry_floor.py floor-examples first")
    args.out.mkdir(parents=True, exist_ok=False)
    for key, index, rep in selected:
        src = sources[key]
        subtype = "shallow" if rep["range"] == "shallow" else "sag"
        name = f"{subtype}_{src['subject']:03d}_{key}_{rep['first']}-{rep['last']}.mp4"
        path = args.out / name
        frames = list(decoded_frames(clips[key][0], rep["first"], rep["last"]+1))
        if len(frames) != rep["last"]-rep["first"]+2:
            raise ValueError("Invalid original interval")
        # All frozen sources are 15 FPS. Preserve every decoded frame and its media time.
        start = frames[0][1]
        with av.open(str(path), "w") as out:
            stream = out.add_stream("libx264", rate=15)
            stream.pix_fmt = "yuv420p"
            stream.codec_context.time_base = Fraction(1, 1000)
            for i, pts, image in frames[:-1]:
                crop = image.crop(labels[key]["roi"])
                if i == rep["first"]:
                    scale = min(720/crop.width, 450/crop.height, 1.)
                    stream.width = 2*max(1, round(crop.width*scale/2))
                    stream.height = 2*max(1, round(crop.height*scale/2))
                frame = av.VideoFrame.from_image(crop.resize((stream.width,stream.height)))
                frame.pts, frame.time_base = pts-start, Fraction(1,1000)
                for packet in stream.encode(frame):
                    out.mux(packet)
            for packet in stream.encode():
                out.mux(packet)
        with av.open(str(path)) as saved:
            times = [round(float(f.time_base*f.pts)*1000) for f in saved.decode(video=0)]
        if times != [pts-start for _,pts,_ in frames[:-1]]:
            raise ValueError("Export changed source-frame timing")
        rows.append(dict(file=name, subject=src["subject"], person_group=src["person_group"], clip=key, rep=index,
                         first=rep["first"], bottom=rep["bottom"], last=rep["last"], start_ms=start,
                         end_exclusive_ms=frames[-1][1], range_label=rep["range"], trunk_label=rep["trunk"],
                         source_sha256=src["sha256"], file_sha256=sha256(path)))
    with (args.out/"index.csv").open("x",encoding="utf-8-sig",newline="") as file:
        writer = csv.DictWriter(file,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    (args.out/"ATTRIBUTION.txt").write_text(
        "Cropped and resized silent excerpts from A Multi-View Raw Video Dataset of Seven Fitness Exercises "
        "with Good/Bad Form Labels v3 (Duddela Sai Prashanth, Priya Kamath, Rakshith Bhandary, S Ashlesh Pai, "
        "Pratham PN, Advith P, Abhishek Mashetty). https://doi.org/10.17632/kgbb3yn47p.3\n"
        "CC BY 4.0 https://creativecommons.org/licenses/by/4.0/\n"
        "Range and trunk subtypes are MoveSight model visual review labels. See index.csv for original frame indices.\n",
        encoding="utf8")
    print(f"Exported and decoded {len(rows)} excerpts.")


def inventory():
    folder = CACHE / "floor"
    sources = json.loads((folder / "members.json").read_text(encoding="utf8"))["members"]
    by_id = {}
    for member, meta in sources.items():
        key = hashlib.sha256(("v080-floor/" + member).encode()).hexdigest()[:8]
        if key in by_id:
            raise ValueError("Anonymous clip ID collision")
        by_id[key] = (folder / member, member, meta)
    return dict(sorted(by_id.items()))


def decoded_frames(path, first=0, last=None):
    import av
    with av.open(str(path)) as container:
        for i, frame in enumerate(container.decode(video=0)):
            if last is not None and i > last:
                break
            if i < first:
                continue
            if frame.pts is None:
                raise ValueError("Source frame has no presentation timestamp")
            image = frame.to_image()
            if frame.rotation:
                image = image.rotate(frame.rotation, expand=True)
            yield i, round(float(frame.pts * frame.time_base) * 1000), image


def pages(args):
    from PIL import Image, ImageDraw
    clips = inventory()
    args.out.mkdir(parents=True, exist_ok=False)
    selected = sorted(args.clips or clips)
    manifest = {}
    for key in selected:
        path, _, meta = clips[key]
        if sha256(path) != meta["sha256"]:
            raise ValueError("RGB source changed")
        selected_frames = []
        for i, t, image in decoded_frames(path, args.first, args.last):
            if (i-args.first) % args.stride:
                continue
            if args.crop:
                image = image.crop(args.crop)
            image.thumbnail((270, 153))
            selected_frames.append((i, t, image))
        summary = []
        for start in range(0, len(selected_frames), 36):
            items = selected_frames[start:start+36]
            sheet = Image.new("RGB", (6*272, ((len(items)+5)//6)*173+22), "white")
            draw = ImageDraw.Draw(sheet)
            draw.text((4, 3), "Clip " + key + "   source frame / PTS milliseconds", fill="black")
            for j, (i, t, image) in enumerate(items):
                x, y = (j%6)*272, (j//6)*173+22
                sheet.paste(image, (x, y))
                draw.text((x+3,y+153), f"{i} / {t}", fill="black")
            out = args.out / f"{key}_{items[0][0]:04d}_{items[-1][0]:04d}.jpg"
            sheet.save(out, quality=92)
            summary.append({"file": out.name, "first": items[0][0], "last": items[-1][0], "sha256": sha256(out)})
        manifest[key] = {"source_sha256": meta["sha256"], "pages": summary}
    write_json(args.out / "pages.json", {"stride": args.stride, "crop": args.crop, "clips": manifest})
    print("Rendered", len(manifest), "opaque clips into", args.out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    review = sub.add_parser("pages")
    review.add_argument("--clips", nargs="+")
    review.add_argument("--first", type=int, default=0)
    review.add_argument("--last", type=int, default=175)
    review.add_argument("--stride", type=int, default=5)
    review.add_argument("--crop", nargs=4, type=int)
    review.add_argument("--out", type=Path, required=True)
    extract = sub.add_parser("capture")
    extract.add_argument("--model", type=Path, required=True)
    extract.add_argument("--out", type=Path, required=True)
    compare = sub.add_parser("score")
    compare.add_argument("--poses", type=Path, default=POSES)
    compare.add_argument("--out", type=Path, required=True)
    review_pose = sub.add_parser("association-pages")
    review_pose.add_argument("--poses", type=Path, default=POSES)
    review_pose.add_argument("--out", type=Path, required=True)
    export = sub.add_parser("examples")
    export.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    {"pages":pages,"capture":capture,"score":score,"association-pages":association_pages,
     "examples":examples}[args.command](args)
