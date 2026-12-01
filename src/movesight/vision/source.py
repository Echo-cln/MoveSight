"""Camera and decoded-video adapters for the public frame contract."""
from fractions import Fraction
from pathlib import Path
from time import monotonic_ns

from movesight.contracts.models import (
    SCHEMA_VERSION,
    FrameMeta,
    FramePacket,
    ReadResult,
    SourceSpec,
)


class SourceError(RuntimeError):
    def __init__(self, code: str, detail: str):
        self.code = code
        super().__init__(f"{code}: {detail}")


class RGBFrameSource:
    """One input per session. A new source object is used after interruption."""

    def __init__(self):
        self._capture = None
        self._container = None
        self._decoder = None
        self._terminal = None

    def open(self, spec: SourceSpec, session_id: str, media_origin_mono_ns: int) -> None:
        if self._capture is not None or self._container is not None:
            raise RuntimeError("Close the current input before opening another one")
        if not session_id or media_origin_mono_ns < 0:
            raise ValueError("Invalid session or monotonic origin")
        self._terminal = None
        self._session_id = session_id
        self._media_origin_ns = media_origin_mono_ns
        self._first_pts = None
        self._last_t_ms = -1
        self._frame_id = 0
        self._camera_wait_since_ns = None
        if spec.kind == "camera" and spec.device_index is not None and spec.device_index >= 0:
            import cv2

            capture = cv2.VideoCapture(spec.device_index)
            if not capture.isOpened():
                capture.release()
                raise SourceError("CAMERA_OPEN_FAILED", str(spec.device_index))
            self._capture = capture
        elif spec.kind == "file" and spec.file_path:
            import av

            path = Path(spec.file_path).expanduser()
            try:
                if not path.is_file():
                    raise ValueError("Expected a local video file")
                container = av.open(str(path))
            except (ValueError, OSError, av.FFmpegError) as exc:
                raise SourceError("FILE_OPEN_FAILED", str(exc)) from exc
            if not container.streams.video:
                container.close()
                raise SourceError("FILE_OPEN_FAILED", "Input has no video stream")
            self._container = container
            self._decoder = container.decode(video=0)
        else:
            raise ValueError("Expected a local video path or a nonnegative camera index")

    def _finish(self, result: ReadResult) -> ReadResult:
        self.close()
        self._terminal = result
        return result

    def read(self) -> ReadResult:
        if self._terminal is not None:
            return self._terminal
        if self._capture is None and self._decoder is None:
            raise RuntimeError("Open the source before reading")
        if self._capture is not None:
            import cv2

            try:
                ok, bgr = self._capture.read()
                observed_ns = monotonic_ns()
                if not ok or bgr is None:
                    if self._camera_wait_since_ns is None:
                        self._camera_wait_since_ns = observed_ns
                    if observed_ns - self._camera_wait_since_ns < 500_000_000:
                        return ReadResult("waiting", None)
                    return self._finish(ReadResult("failed", None, "SOURCE_LOST"))
                self._camera_wait_since_ns = None
                # The driver can deliver buffered frames inside one millisecond.
                # Preserve their exact capture times and order the inference timestamps.
                t_ms = max((observed_ns - self._media_origin_ns) // 1_000_000, self._last_t_ms + 1)
                rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            except cv2.error:
                return self._finish(ReadResult("failed", None, "SOURCE_LOST"))
        else:
            import av
            import numpy as np

            try:
                decoded = next(self._decoder)
                observed_ns = monotonic_ns()
                if decoded.pts is None or not decoded.time_base or decoded.time_base <= 0:
                    return self._finish(ReadResult("failed", None, "TIMESTAMP_INVALID"))
                pts = Fraction(decoded.pts) * decoded.time_base
                if self._first_pts is None:
                    self._first_pts = pts
                t_ms = int((pts - self._first_pts) * 1000)
                rgb = decoded.to_ndarray(format="rgb24")
                rotation = getattr(decoded, "rotation", 0)
                if rotation:
                    if rotation % 90:
                        return self._finish(ReadResult("failed", None, "UNSUPPORTED_ROTATION"))
                    rgb = np.rot90(rgb, k=int(rotation // 90) % 4)
            except StopIteration:
                return self._finish(ReadResult("eof", None))
            except (ValueError, OSError, av.FFmpegError):
                return self._finish(ReadResult("failed", None, "SOURCE_DECODE_FAILED"))

        if t_ms <= self._last_t_ms:
            return self._finish(ReadResult("failed", None, "TIMESTAMP_INVALID"))

        import numpy as np

        height, width, _ = rgb.shape
        # Bytes own the buffer across decoder/capture calls and cannot be made writable.
        immutable_rgb = np.frombuffer(rgb.tobytes(), dtype=np.uint8).reshape(height, width, 3)
        meta = FrameMeta(
            SCHEMA_VERSION, self._session_id, self._frame_id, t_ms, width, height, observed_ns
        )
        self._frame_id += 1
        self._last_t_ms = t_ms
        return ReadResult("frame", FramePacket(meta, immutable_rgb))

    def close(self) -> None:
        if self._capture is not None:
            self._capture.release()
            self._capture = None
        if self._container is not None:
            self._container.close()
            self._container = None
        self._decoder = None
