"""One worker owns the camera, A inference, B lifecycle and C evidence."""
from dataclasses import dataclass, field
from queue import Empty, Queue
from threading import Event, Thread
from time import monotonic, monotonic_ns
from uuid import uuid4
import traceback

from movesight.contracts import SourceSpec
from movesight.vision import RGBFrameSource, MediaPipePoseEngine, PoseSettings
from .session import Options, PreviewSession


@dataclass(frozen=True)
class Snapshot:
    status: str = "idle"
    detail: str = "点击开始预览；摄像头尚未打开"
    options: Options = field(default_factory=Options)
    source_label: str = "摄像头 0"
    frame: object = None
    pose: object = None
    motion: object = None
    completed: int = 0
    attempts: int = 0
    last_closed: object = None
    last_quality: object = None
    quality_counts: tuple = (0, 0, 0, 0)
    fps: float = 0.0
    processed: int = 0
    motion_reasons: tuple = ()


class PreviewWorker:
    def __init__(self, model, options, *, camera=0, video=None, realtime=True,
                 max_frames=None, source_factory=RGBFrameSource,
                 pose_factory=MediaPipePoseEngine):
        self.model, self.options = model, options
        self.camera, self.video = camera, video
        self.realtime, self.max_frames = realtime, max_frames
        self.source_factory, self.pose_factory = source_factory, pose_factory
        self.snapshots = Queue(maxsize=1)
        self.commands = Queue(maxsize=8)
        self.stop_event = Event()
        self.thread = Thread(target=self._run, name="MoveSight-ABC", daemon=True)
        self.error_trace = None
        self.latest = Snapshot(options=options, source_label=("本地视频" if video else f"摄像头 {camera}"))
        self._current = self.latest  # worker-owned; polling cannot roll it back

    def start(self):
        self.thread.start()

    def command(self, command):
        if command == "stop":
            self.stop_event.set()
        elif command in ("pause", "resume"):
            # No repeated mouse/key events can allocate unbounded commands.
            from queue import Full
            try:
                self.commands.put_nowait(command)
            except Full:
                pass

    def poll(self):
        try:
            self.latest = self.snapshots.get_nowait()
        except Empty:
            pass
        return self.latest

    def _publish(self, **changes):
        from dataclasses import replace
        snapshot = replace(self._current, **changes)
        self._current = snapshot
        try:
            self.snapshots.get_nowait()
        except Empty:
            pass
        self.snapshots.put_nowait(snapshot)

    def _run(self):
        source = pose_engine = session = None
        frame = pose = None
        count = 0
        began = monotonic()
        terminal, detail = "stopped", "已停止；摄像头已释放"
        try:
            self._publish(status="starting", detail="正在加载姿态模型…")
            pose_engine = self.pose_factory(self.model, PoseSettings(
                exercise=self.options.exercise, view=self.options.view))
            if self.stop_event.is_set():
                return
            sid = str(uuid4())
            session = PreviewSession(sid, self.options, mode="offline" if self.video else "live")
            source = self.source_factory()
            source.open(SourceSpec("file", file_path=str(self.video)) if self.video
                        else SourceSpec("camera", device_index=self.camera), sid, monotonic_ns())
            began = monotonic()
            while not self.stop_event.is_set():
                while True:
                    try:
                        command = self.commands.get_nowait()
                    except Empty:
                        break
                    if command == "pause":
                        session.pause()
                    else:
                        session.resume()
                read = source.read()
                if read.status == "waiting":
                    self._publish(status="waiting", detail="等待摄像头画面；当前无法判断", motion=None)
                    self.stop_event.wait(.02)
                    continue
                if read.status != "frame":
                    terminal = "ended" if read.status == "eof" else "error"
                    detail = "视频播放结束" if terminal == "ended" else (read.reason_code or "SOURCE_LOST")
                    break
                frame = read.frame
                if self.video and self.realtime:
                    # Video PTS drives playback; live input uses its native capture clock.
                    delay = began + frame.meta.t_ms / 1000 - monotonic()
                    if delay > 0 and self.stop_event.wait(delay):
                        break
                pose = pose_engine.process(frame)
                session.process(pose)
                count += 1
                self._publish(status="paused" if session.paused else "running",
                              detail="已暂停分析；骨架继续预览" if session.paused else "正在本地分析",
                              frame=frame, pose=pose, motion=session.state,
                              completed=session.completed, attempts=session.attempts,
                              last_closed=session.last_closed, last_quality=session.last_quality,
                              motion_reasons=session.state.reason_codes if session.state else (),
                              quality_counts=tuple(session.quality_counts.values()),
                              processed=count, fps=count / max(.001, monotonic() - began))
                if self.max_frames and count >= self.max_frames:
                    detail = "已处理指定帧数"
                    break
        except Exception as exc:
            self.error_trace = traceback.format_exc()
            terminal, detail = "error", str(exc)
        finally:
            try:
                if session:
                    session.close("source_lost" if terminal == "error" else "stop")
            except Exception as exc:
                self.error_trace = traceback.format_exc()
                terminal, detail = "error", f"收尾失败：{exc}"
            finally:
                # Both resources are released even if flush or one close raises.
                for resource in (source, pose_engine):
                    if resource:
                        try:
                            resource.close()
                        except Exception as exc:
                            terminal, detail = "error", f"释放资源失败：{exc}"
            changes = dict(status=terminal, detail=detail, motion=None)
            if session:
                changes.update(completed=session.completed, attempts=session.attempts,
                               last_closed=session.last_closed, last_quality=session.last_quality,
                               quality_counts=tuple(session.quality_counts.values()))
            self._publish(**changes)
