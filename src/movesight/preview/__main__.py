"""python -m movesight.preview; camera is unopened until Start is clicked."""
import argparse
from dataclasses import asdict, replace
import json
from pathlib import Path
import sys
from time import monotonic

from .session import Options
from .worker import PreviewWorker, Snapshot


def default_model():
    repo = Path(__file__).resolve().parents[3]
    paths = (repo / "models/pose_landmarker_lite.task",
             repo.parent / "work/real-inputs/pose_landmarker_lite.task")
    return next((p for p in paths if p.is_file()), paths[0])


def parser():
    p = argparse.ArgumentParser(description="MoveSight local A/B/C camera acceptance preview")
    p.add_argument("--model", type=Path, default=default_model())
    source = p.add_mutually_exclusive_group()
    source.add_argument("--camera", type=int, default=0)
    source.add_argument("--video", type=Path)
    p.add_argument("--exercise", choices=("squat", "pushup"), default="squat")
    p.add_argument("--view", choices=("unknown", "front", "left_side", "right_side"), default="unknown")
    p.add_argument("--headless", action="store_true", help="Explicit, bounded video QA without a GUI")
    p.add_argument("--max-frames", type=int)
    p.add_argument("--snapshot", type=Path, help="Headless video QA only, never auto-save camera images")
    p.add_argument("--report", type=Path, help="Headless video QA summary")
    return p


def main(argv=None):
    p = parser()
    args = p.parse_args(argv)
    if args.camera < 0 or (args.max_frames is not None and args.max_frames <= 0):
        p.error("camera must be nonnegative and max-frames must be positive")
    if args.headless and (not args.video or not args.max_frames):
        p.error("headless QA requires --video and --max-frames; no camera capture is saved")
    if not args.headless and (args.snapshot or args.report or args.max_frames):
        p.error("snapshot/report/max-frames are for explicit headless video QA only")
    options = Options(args.exercise, args.view)
    if args.headless:
        worker = PreviewWorker(args.model, options, video=args.video,
                               realtime=False, max_frames=args.max_frames)
        worker.start()
        while worker.thread.is_alive():
            worker.thread.join(.1)
        snapshot = worker.poll()
        from .render import render
        if args.snapshot:
            args.snapshot.parent.mkdir(parents=True, exist_ok=True)
            render(snapshot).save(args.snapshot)
        report = {key: getattr(snapshot, key) for key in ("status", "detail", "processed", "completed", "attempts", "fps")}
        report.update(options=asdict(options), input_kind="local_video", recording_enabled=False,
                      observation_reasons=list(snapshot.pose.reason_codes) if snapshot.pose else [],
                      motion_reasons=list(snapshot.motion_reasons),
                      motion_input_view=options.view, experimental_rules=False)
        if args.report:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False))
        if worker.error_trace:
            print(worker.error_trace, file=sys.stderr)
        return 1 if snapshot.status == "error" else 0
    return gui(args, options)


def gui(args, options):
    import cv2
    import numpy as np
    from .render import buttons, render
    title = "MoveSight - A/B/C Camera Preview"
    snapshot = Snapshot(options=options, source_label="本地视频" if args.video else f"摄像头 {args.camera}")
    worker = None
    clicks = []
    cv2.namedWindow(title, cv2.WINDOW_AUTOSIZE)
    cv2.setMouseCallback(title, lambda event, x, y, flags, _: clicks.append((x, y))
                         if event == cv2.EVENT_LBUTTONUP else None)
    last_render = 0
    try:
        while cv2.getWindowProperty(title, cv2.WND_PROP_VISIBLE) >= 1:
            alive = worker is not None and worker.thread.is_alive()
            if worker:
                snapshot = worker.poll()
            for x, y in clicks[:]:
                for button in buttons(snapshot, alive):
                    x1, y1, x2, y2 = button.rect
                    if button.enabled and x1 <= x <= x2 and y1 <= y <= y2:
                        key = button.key
                        if key == "start":
                            worker = PreviewWorker(args.model, options, camera=args.camera, video=args.video)
                            worker.start()
                            alive = True
                        elif key == "stop":
                            worker.command("stop")
                        elif key == "pause":
                            worker.command("resume" if snapshot.status == "paused" else "pause")
                        else:
                            changes = ({"exercise": key} if key in ("squat", "pushup") else
                                       {"experimental": not options.experimental} if key == "experimental" else {"view": key})
                            options = replace(options, **changes)
                            # Clear the previous set's frame/verdict when changing its meaning.
                            worker = None
                            snapshot = Snapshot(options=options, source_label=snapshot.source_label)
                        break
            clicks.clear()
            if monotonic() - last_render >= 1 / 25:
                rgb = np.asarray(render(snapshot, alive=alive))
                cv2.imshow(title, cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))
                last_render = monotonic()
            key = cv2.waitKey(8) & 0xff
            if key in (27, ord("q")):
                break
            if key == 32 and alive and snapshot.status in ("running", "paused"):
                worker.command("resume" if snapshot.status == "paused" else "pause")
    finally:
        if worker:
            worker.command("stop")
            # A platform camera driver can block native read/open. Do not open
            # another worker while it owns the device, or freeze the GUI forever.
            worker.thread.join(3)
        cv2.destroyAllWindows()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
