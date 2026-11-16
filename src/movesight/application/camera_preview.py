"""Read-only preview of the exact A camera index. No model, events or recording."""
from io import BytesIO
from threading import Event, RLock, Thread
from time import monotonic, monotonic_ns
import base64
from movesight.contracts import SourceSpec

class CameraPreview:
    def __init__(self, source_factory, camera, lease, *, idle_seconds=6):
        self.source_factory,self.camera,self.lease=source_factory,camera,lease
        self.idle_seconds=idle_seconds
        self.lock=RLock()
        self.stop_event=Event()
        self.last_seen=monotonic()
        self.state={"status":"opening","camera":camera,"jpeg":None,"detail":"正在连接摄像头"}
        self.thread=Thread(target=self.run,name="MoveSight-camera-preview",daemon=True)
    def start(self):
        self.thread.start()
    def snapshot(self):
        with self.lock:
            self.last_seen=monotonic()
            return dict(self.state)
    def publish(self,status,detail,jpeg=None):
        with self.lock:
            self.state={"status":status,"camera":self.camera,"jpeg":jpeg,"detail":detail}
    def stop(self):
        self.stop_event.set()
        self.thread.join(3)
        return not self.thread.is_alive()
    def run(self):
        source=None
        terminal=("closed","预览已关闭")
        try:
            from PIL import Image
            source=self.source_factory()
            source.open(SourceSpec("camera",device_index=self.camera),"preview-"+self.lease,monotonic_ns())
            while not self.stop_event.is_set():
                with self.lock:
                    expired=monotonic()-self.last_seen>self.idle_seconds
                if expired: break
                read=source.read()
                if read.status=="waiting":
                    self.publish("waiting","等待摄像头画面")
                    self.stop_event.wait(.05)
                    continue
                if read.status!="frame":
                    terminal=("error","摄像头画面不可用，请检查设备")
                    break
                image=Image.fromarray(read.frame.rgb)
                image.thumbnail((960,540))
                buf=BytesIO()
                image.save(buf,format="JPEG",quality=75)
                self.publish("ready","预览中",base64.b64encode(buf.getvalue()).decode("ascii"))
                self.stop_event.wait(.08)
        except Exception:
            terminal=("error","无法开启摄像头，请检查系统权限、设备编号或占用")
        finally:
            if source is not None:
                try: source.close()
                except Exception: pass
            self.publish(*terminal)
