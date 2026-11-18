"""Review the three floor push-ups in B's locked video, then replay that same video through A/B/C."""
import argparse
from contextlib import ExitStack
from dataclasses import asdict
from math import dist
from pathlib import Path
from statistics import median
from time import monotonic_ns
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from movesight.coaching.public_sample import sha256
from review_c_source_windows import load_json, save_json

B_RECORD = ROOT / "docs/B/evidence/real-motion-reference-20261117.json"
MODEL_SHA = "59929e1d1ee95287735ddd833b19cf4ac46d29bc7afddbbf6753c459690d574a"
CHECKS = ("pushup_range", "pushup_trunk_control")


def render(video, case, out):
    import av
    from PIL import Image, ImageDraw

    cells = [[] for _ in case["reps"]]
    with av.open(str(video)) as source:
        stream, = source.streams.video
        origin = stream.start_time
        if origin is None:
            raise ValueError("A source timestamp origin is required")
        for frame_id, frame in enumerate(source.decode(stream)):
            t_ms = round(1000 * (frame.pts * frame.time_base - origin * stream.time_base))
            for i, (first, last) in enumerate(case["reps"]):
                if first <= t_ms <= last:
                    pixels = frame.to_image().convert("RGB")
                    pixels.thumbnail((264, 153))
                    cells[i].append((frame_id, t_ms, pixels))
    reviews = []
    for index, items in enumerate(cells):
        first, last = case["reps"][index]
        if not items or (items[0][1], items[-1][1]) != (first, last):
            raise ValueError("Review interval differs from the source timestamps")
        if any(b[0] != a[0]+1 or b[1] <= a[1] for a, b in zip(items, items[1:])):
            raise ValueError("Missing or misordered review frame")
        pages = []
        for start in range(0, len(items), 20):
            subset = items[start:start+20]
            sheet = Image.new("RGB", (4*268, ((len(subset)+3)//4)*175), "white")
            draw = ImageDraw.Draw(sheet)
            for pos, (frame_id, t_ms, pixels) in enumerate(subset):
                y, x = divmod(pos, 4)
                sheet.paste(pixels, (268*x + (268-pixels.width)//2, 175*y+18))
                draw.text((268*x+2, 175*y+2), f"f{frame_id}   {t_ms} ms", fill="black")
            image = out / f"rep-{index+1}-{len(pages)+1}.jpg"
            sheet.save(image, quality=92)
            pages.append({"file": image.name, "sha256": sha256(image),
                          "first_frame": subset[0][0], "last_frame": subset[-1][0]})
        reviews.append({"rep": index+1, "interval_ms": [first, last], "frames": len(items), "pages": pages})
    save_json(out / "floor_pages.json", {"source_url": case["source_url"], "video_sha256": case["video_sha256"],
              "selection": "all source frames in all three B visual count intervals", "reps": reviews})


def trunk_projection(poses, check):
    """Describe the actual C evidence window, without using these ratios to classify."""
    if check.start_ms is None or check.end_ms is None:
        return None
    ratios, far_visibility, frames = [], [], []
    for pose in poses:
        meta, points = pose["meta"], pose["landmarks"]
        if not check.start_ms <= meta["t_ms"] < check.end_ms:
            continue
        if any(points[j] is None for j in (11, 12, 23, 24, 27)):
            continue
        def pixel(j):
            return (points[j]["x"]*meta["width"], points[j]["y"]*meta["height"])
        torso = dist(pixel(12), pixel(24))
        visibility = [points[j]["visibility"] for j in (11, 23, 27)]
        if torso > 0 and all(v is not None for v in visibility):
            frames.append(meta["frame_id"])
            ratios.append(dist(pixel(11), pixel(12)) / torso)
            far_visibility.append(min(visibility))
    if not frames:
        return None
    return {"frames": frames, "shoulder_span_over_right_torso_median": median(ratios),
            "far_left_shoulder_hip_ankle_min_visibility_range": [min(far_visibility), max(far_visibility)]}


def replay(video, model, case, labels_path, out):
    from movesight.contracts.models import SetContext, SourceSpec
    from movesight.coaching.config import PROFILES, load_config
    from movesight.coaching.demo import execute_stream
    from movesight.motion.evaluate import match_cycles
    from movesight.motion.replay import replay_rows
    from movesight.vision import MediaPipePoseEngine, PoseSettings, RGBFrameSource

    labels = load_json(labels_path)
    refs = labels["reps"]
    if (sha256(model) != MODEL_SHA or labels["video_sha256"] != case["video_sha256"]
            or [r["interval_ms"] for r in refs] != case["reps"]
            or any(set(ref["checks"]) != set(CHECKS) for ref in refs)):
        raise ValueError("Unexpected detector, video or visual reference intervals/checks")
    session = "c-floor-" + case["video_sha256"][:16]
    config = load_config(ROOT / "configs/experimental_projection_research.json")
    profile = "pushup_side_v1"
    ctx = SetContext(session, session+"-set", 1, "pushup", "manual", profile, PROFILES[profile][1],
                     config.digest(), "offline")
    source = RGBFrameSource()
    settings = PoseSettings(exercise="pushup", view=case["view"])
    with ExitStack() as stack:
        source.open(SourceSpec("file", file_path=str(video)), session, monotonic_ns())
        stack.callback(source.close)
        detector = MediaPipePoseEngine(model, settings)
        stack.callback(detector.close)

        def poses():
            while True:
                read = source.read()
                if read.status == "eof":
                    return
                if read.status != "frame" or read.frame is None:
                    raise ValueError(f"Video read failed: {read.status}, {read.reason_code}")
                yield detector.process(read.frame)

        # Locally archive the strictly paired wire stream. Only digests and
        # per-rep evidence leave this ignored directory.
        wire = out / "paired.jsonl"
        with wire.open("w", encoding="utf-8", newline="\n") as sink:
            for row in replay_rows(poses(), ctx, config.to_dict(), synthetic=False):
                sink.write(json.dumps(row, separators=(",", ":"), allow_nan=False)+"\n")
        sdk_version = detector.sdk_version
    rows = [json.loads(line) for line in wire.read_text(encoding="utf-8").splitlines()]
    frames = [r["pose"] for r in rows if r["kind"] == "frame"]
    result = execute_stream(rows, fake_delivery=False)
    final = {q.rep_id: q for q in result["qualities"] if q.stage == "final"}
    closed = [r for r in result["reps"] if r.event_type == "rep.closed" and r.status == "completed"]
    if (sum(q.stage == "final" for q in result["qualities"]) != len(closed)
            or len(final) != len(closed) or set(final) != {r.rep_id for r in closed}):
        raise ValueError("B completion and C final identities differ")
    matches = dict(match_cycles([(r.start_ms, r.end_ms) for r in closed], case["reps"]))
    events = []
    for i, rep in enumerate(closed):
        ref = refs[matches[i]] if i in matches else None
        q = final[rep.rep_id]
        trunk, = (c for c in q.checks if c.check_id == "pushup_trunk_control")
        events.append({"rep_id": rep.rep_id, "b_frames": [rep.start_frame_id, rep.end_frame_id],
                       "b_interval_ms": [rep.start_ms, rep.end_ms], "overall": q.overall,
                       "reference_rep": ref["rep"] if ref else None,
                       "trunk_evidence_projection": trunk_projection(frames, trunk),
                       "checks": [{**asdict(c), "model_reference": ref["checks"][c.check_id]["verdict"] if ref else None}
                                  for c in q.checks]})
    save_json(out / "floor_replay.json", {
        "source_url": case["source_url"], "video_sha256": case["video_sha256"],
        "model_sha256": MODEL_SHA, "mediapipe": sdk_version, "pose_settings": asdict(settings),
        "labels_sha256": sha256(labels_path), "config_sha256": config.digest(),
        "execution": "Local A video inference, real B and C, offline clocks, no D executor",
        "paired_jsonl_sha256_this_run": sha256(wire), "frames": len(frames),
        "matching": "B match_cycles, one-to-one using interval IoU >= 0.3",
        "unmatched_reference_reps": [r["rep"] for i, r in enumerate(refs) if i not in matches.values()],
        "events": events})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("pages", "score"))
    parser.add_argument("--video", type=Path, required=True)
    parser.add_argument("--model", type=Path)
    parser.add_argument("--labels", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    case, = (c for c in load_json(B_RECORD)["clips"] if c["id"] == "stock-pushup")
    if sha256(args.video) != case["video_sha256"]:
        parser.error("The video must match B's published SHA-256")
    if args.mode == "score" and (not args.model or not args.labels):
        parser.error("Scoring requires A's model and previously written review labels")
    args.out.mkdir(parents=True, exist_ok=False)
    if args.mode == "pages":
        render(args.video, case, args.out)
    else:
        replay(args.video, args.model, case, args.labels, args.out)
