"""Accept browser frames through the existing training input contract."""
from io import BytesIO
from threading import Lock
from time import monotonic_ns

from movesight.contracts.models import SCHEMA_VERSION, FrameMeta, FramePacket, ReadResult
from movesight.vision import RGBFrameSource


class BrowserFrameSource:
    def __init__(self):
        self.file_source = RGBFrameSource()
        self.lock = Lock()
        self.pending = None
        self.session_id = None

    def open(self, spec, session_id, media_origin_mono_ns):
        if spec.kind == "file":
            self.file_source.open(spec, session_id, media_origin_mono_ns)
            return
        with self.lock:
            self.session_id = session_id
            self.index = 0
            self.last_ms = -1
            self.first_ms = None

    def submit(self, session_id, timestamp, payload):
        from PIL import Image, UnidentifiedImageError
        import numpy as np

        with self.lock:
            if session_id != self.session_id or timestamp <= self.last_ms:
                raise ValueError("训练会话或画面时间已失效")
            try:
                with Image.open(BytesIO(payload), formats=["JPEG"]) as image:
                    if not 1 <= image.width <= 640 or not 1 <= image.height <= 640:
                        raise ValueError("画面尺寸超出限制")
                    pixels = np.frombuffer(image.convert("RGB").tobytes(), dtype=np.uint8)
                    pixels = pixels.reshape(image.height, image.width, 3)
            except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
                raise ValueError("无法读取摄像头画面") from exc
            self.last_ms = timestamp
            if self.first_ms is None:
                self.first_ms = timestamp
            self.pending = (pixels, timestamp - self.first_ms, monotonic_ns())

    def read(self):
        with self.lock:
            if self.session_id:
                if self.pending is None:
                    return ReadResult("waiting", None)
                pixels, timestamp, observed = self.pending
                self.pending = None
                height, width, _ = pixels.shape
                meta = FrameMeta(SCHEMA_VERSION, self.session_id, self.index,
                                 timestamp, width, height, observed)
                self.index += 1
                return ReadResult("frame", FramePacket(meta, pixels))
        return self.file_source.read()

    def close(self):
        with self.lock:
            self.session_id = None
            self.pending = None
        self.file_source.close()
