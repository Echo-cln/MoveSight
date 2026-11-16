"""Optional VFR H.264 recording. Each encoded frame retains its source index."""
from fractions import Fraction


class LocalRecording:
    def __init__(self, store, sid, enabled):
        self.store, self.sid, self.enabled = store, sid, enabled
        self.container = self.stream = None
        self.count = 0
        self.origin_ms = None
        self.error = None
        self.relative = f"media/{sid}.mp4"
        self.pending = {}

    def submit(self, frame):
        if not self.enabled or self.error:
            return
        try:
            import av
            import numpy as np
            if self.container is None:
                self.container = av.open(str(self.store.safe_path(self.relative)), mode="w")
                self.stream = self.container.add_stream("libx264", rate=30)
                self.stream.width = frame.meta.width + frame.meta.width % 2
                self.stream.height = frame.meta.height + frame.meta.height % 2
                self.stream.pix_fmt = "yuv420p"
                self.stream.time_base = Fraction(1, 1000)
                self.stream.codec_context.time_base = Fraction(1, 1000)
                self.stream.codec_context.max_b_frames = 0
                self.stream.options = {"preset":"ultrafast", "crf":"23", "tune":"zerolatency"}
                self.origin_ms = frame.meta.t_ms
            rgb = frame.rgb
            if rgb.shape[:2] != (self.stream.height, self.stream.width):
                rgb = np.pad(rgb, ((0,self.stream.height-rgb.shape[0]),(0,self.stream.width-rgb.shape[1]),(0,0)))
            pts = frame.meta.t_ms - self.origin_ms
            video = av.VideoFrame.from_ndarray(rgb, format="rgb24")
            video.pts, video.time_base = pts, Fraction(1, 1000)
            self.pending[pts] = frame.meta
            for packet in self.stream.encode(video):
                self._mux(packet)
        except Exception as exc:
            self.error = str(exc)

    def _mux(self, packet):
        pts = round(packet.pts * packet.time_base * 1000)
        meta = self.pending.pop(pts)
        self.container.mux(packet)
        self.store.index(self.sid, self.count, pts, meta.frame_id, meta.t_ms)
        self.count += 1

    def close(self):
        if self.container:
            try:
                if not self.error:
                    for packet in self.stream.encode():
                        self._mux(packet)
                self.container.close()
            except Exception as exc:
                self.error = str(exc)
        status = "disabled" if not self.enabled else "failed" if self.error or not self.count else "ready"
        return dict(status=status, reason=self.error, encoded_frames=self.count,
                    video_relative_path=self.relative if status == "ready" else None,
                    source_origin_ms=self.origin_ms, index_available=bool(self.count))
