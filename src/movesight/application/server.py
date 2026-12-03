"""Loopback-only, same-origin bridge. No cloud service or external bind."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
from pathlib import Path
import re
import secrets
from urllib.parse import parse_qs, unquote, urlsplit
from uuid import uuid4

from .browser_source import BrowserFrameSource
from .runtime import TrainingController
from .storage import Store, dumps
from .voice import cue_audio

MAX_UPLOAD = 1024 * 1024 * 1024
STATIC_FILES = {"/": "index.html"}
STATIC_FILES.update({"/" + name: name for name in (
    "index.html", "bridge.js", "bridge.css", "voice.js", "css/app.css", "js/app.js",
    "js/backend.js", "js/camera.js", "js/pose-preview.js", "js/pose-coach.mjs",
    "assets/hero.jpg", "assets/squat.png", "assets/pushup.png", "assets/movesight-run.png",
    "models/pose_landmarker_lite.task",
    "vendor/fflate/browser.mjs", "vendor/mediapipe/vision_bundle.mjs",
    "js/pose-backup.mjs", "vendor/movenet/runtime.mjs", "vendor/movenet/model.json",
    "vendor/movenet/group1-shard1of2.bin", "vendor/movenet/group1-shard2of2.bin",
    "vendor/movenet/tfjs-backend-wasm.wasm", "vendor/movenet/tfjs-backend-wasm-simd.wasm",
    "vendor/movenet/tfjs-backend-wasm-threaded-simd.wasm",
    "vendor/mediapipe/wasm/vision_wasm_internal.js",
    "vendor/mediapipe/wasm/vision_wasm_internal.wasm.bin",
    "vendor/mediapipe/wasm/vision_wasm_module_internal.js",
    "vendor/mediapipe/wasm/vision_wasm_module_internal.wasm.bin",
)})
VOICE_CLIP = re.compile(r"/assets/voice/[a-z0-9_-]+\.mp3")
MODULE_TYPES = {".mjs": "text/javascript", ".task": "application/octet-stream", ".bin": "application/octet-stream"}


class LocalServer(ThreadingHTTPServer):
    daemon_threads=True
    allow_reuse_address=True
    def __init__(self, address, store, model, web_root, *, public_host=None, **runtime_options):
        if address[0]!="127.0.0.1":
            raise ValueError("MoveSight must bind only to 127.0.0.1")
        self.public_host=public_host
        if public_host:
            runtime_options["source_factory"]=BrowserFrameSource
        self.store=store
        self.controller=TrainingController(store,model,**runtime_options)
        self.web_root=Path(web_root).resolve()
        self.token=secrets.token_urlsafe(32)
        super().__init__(address,Handler)

    def close(self):
        self.controller.close()
        self.server_close()


class Handler(BaseHTTPRequestHandler):
    server_version="MoveSightLocal/1.0"
    def log_message(self,*args):
        pass  # no camera frames, tokens, local paths or query text in logs

    def _trusted(self, mutation=False):
        port=self.server.server_port
        hosts={f"127.0.0.1:{port}",f"localhost:{port}"}
        if self.server.public_host:
            hosts={self.server.public_host}
        if self.headers.get("Host") not in hosts:
            self._reject("Invalid local host")
            return False
        origin=self.headers.get("Origin")
        if origin and origin not in {("https://" if self.server.public_host else "http://")+host for host in hosts}:
            self._reject("Cross-origin requests are not allowed")
            return False
        if mutation:
            token=self.headers.get("X-MoveSight-Token", "")
            if not token.isascii() or not secrets.compare_digest(token,self.server.token):
                self._reject("本地服务连接已过期，请刷新页面后重试。",code="CONTROL_TOKEN_EXPIRED")
                return False
        return True

    def _reject(self,message,code=None):
        # Drain only small, bounded bodies before closing. On Windows an unread
        # request body can reset the socket before the client receives the 403.
        try:
            size=int(self.headers.get("Content-Length","0"))
            if 0<size<=65536:
                previous=self.connection.gettimeout()
                self.connection.settimeout(.5)
                try:
                    self.rfile.read(size)
                finally:
                    self.connection.settimeout(previous)
        except (ValueError,OSError):
            pass
        if code:
            self._json({"error":message,"code":code},403)
        else:
            self.send_error(403,message)

    def _headers(self,status,ctype,size):
        self.send_response(status)
        self.send_header("Content-Type",ctype)
        self.send_header("Content-Length",str(size))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Cross-Origin-Resource-Policy","same-origin")
        self.send_header("Content-Security-Policy","default-src 'self' data: blob:; script-src 'self' 'unsafe-inline' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' blob:; connect-src 'self' blob:; frame-ancestors 'none'")

    def _json(self,value,status=200):
        data=dumps(value).encode("utf-8")
        self._headers(status,"application/json; charset=utf-8",len(data))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if not self._trusted():
            return
        try:
            url=urlsplit(self.path)
            path=unquote(url.path)
            if path=="/api/bootstrap":
                self._json(dict(service="MoveSightLocal",version="1.0",token=self.server.token,
                    active=self.server.controller.snapshot(),uploads=self.server.store.uploads(),
                    synthetic_fixture=self.server.controller.run_options.get("synthetic",False),
                    browser_camera=bool(self.server.public_host),supported_exercises=["squat","pushup"],recording_available=True))
            elif path=="/api/state":
                self._json(self.server.controller.snapshot())
            elif path=="/api/v1/capabilities":
                self._json(dict(service="movesight-d",schema_version="2.0.0",live=True,recording=True,persistence=True,
                    voice_delivery=True,diagnostics=["bc_synthetic"],exercise_ids=["squat","pushup"],candidate_experimental=True))
            elif path=="/api/sessions":
                self._json(self.server.store.records())
            elif match:=re.fullmatch(r"/api/voice/([A-Za-z0-9_-]{1,64})\.wav",path):
                audio=cue_audio(match[1])
                if audio:
                    self._headers(200,"audio/wav",len(audio))
                    self.end_headers()
                    self.wfile.write(audio)
                else:
                    self._json({"error":"本机中文语音不可用"},404)
            elif path.startswith("/api/sessions/"):
                parts=path.split("/")
                sid=parts[3]
                record=self.server.store.record(sid)
                if not record:
                    self._json({"error":"训练记录不存在"},404)
                elif len(parts)==4:
                    self._json(record)
                elif len(parts)==5 and parts[4]=="pose":
                    time=int(parse_qs(url.query).get("t",["0"])[0])
                    self._json({"pose":self.server.store.nearest_pose(sid,max(0,time))})
                elif len(parts)==5 and parts[4]=="index":
                    self._json(self.server.store.recording_index(sid))
                elif len(parts)==5 and parts[4]=="export":
                    data=dumps(record).encode("utf-8")
                    self._headers(200,"application/json; charset=utf-8",len(data))
                    self.send_header("Content-Disposition",f'attachment; filename="movesight-{sid}.json"')
                    self.end_headers()
                    self.wfile.write(data)
                elif len(parts)==5 and parts[4]=="media.mp4" and record.get("recording",{}).get("status")=="ready":
                    self._file(self.server.store.safe_path(record["recording"]["video_relative_path"]),"video/mp4",ranges=True)
                else:
                    self._json({"error":"此训练未生成可用录像"},404)
            elif path in STATIC_FILES or VOICE_CLIP.fullmatch(path):
                asset = self.server.web_root / STATIC_FILES.get(path, path.lstrip("/"))
                content_type = MODULE_TYPES.get(asset.suffix) or mimetypes.guess_type(asset.name)[0]
                self._file(asset, content_type or "application/octet-stream")
            elif path=="/favicon.ico":
                self.send_response(204)
                self.end_headers()
            else:
                self._json({"error":"Not found"},404)
        except (ValueError,KeyError,TypeError) as exc:
            self._json({"error":str(exc)},400)
        except (BrokenPipeError,ConnectionResetError):
            pass

    def _file(self,path,ctype,ranges=False):
        if not path.is_file():
            self._json({"error":"本地文件不存在"},404)
            return
        size=path.stat().st_size
        start,end=0,size-1
        range_header=self.headers.get("Range") if ranges else None
        if range_header:
            match=re.fullmatch(r"bytes=(\d*)-(\d*)",range_header)
            if not match or not any(match.groups()):
                self._range_error(size)
                return
            if not match[1]:
                start=max(0,size-int(match[2]))
            else:
                start=int(match[1])
                end=min(end,int(match[2])) if match[2] else end
            if start>end or start>=size:
                self._range_error(size)
                return
        self._headers(206 if range_header else 200,ctype,end-start+1)
        if ranges:
            self.send_header("Accept-Ranges","bytes")
        if range_header:
            self.send_header("Content-Range",f"bytes {start}-{end}/{size}")
        self.end_headers()
        with path.open("rb") as source:
            source.seek(start)
            remaining=end-start+1
            while remaining:
                chunk=source.read(min(65536,remaining))
                if not chunk:
                    break
                self.wfile.write(chunk)
                remaining-=len(chunk)

    def _range_error(self,size):
        self.send_response(416)
        self.send_header("Content-Range",f"bytes */{size}")
        self.send_header("Content-Length","0")
        self.end_headers()

    def _body(self):
        if self.headers.get("Content-Type","").split(";")[0]!="application/json":
            raise ValueError("Expected JSON")
        length=int(self.headers.get("Content-Length","0"))
        if not 0<length<=65536:
            raise ValueError("Invalid request size")
        return json.loads(self.rfile.read(length))

    def do_POST(self):
        if not self._trusted(mutation=True):
            return
        try:
            path=urlsplit(self.path).path
            if self.server.public_host and (match:=re.fullmatch(r"/api/sessions/([a-f0-9-]+)/frames",path)):
                run=self.server.controller.current
                source=getattr(run,"source",None)
                if not run or run.sid!=match[1] or not isinstance(source,BrowserFrameSource):
                    self._json({"error":"摄像头会话尚未就绪"},409)
                    return
                size=int(self.headers.get("Content-Length","0"))
                timestamp=int(self.headers.get("X-Frame-Time","-1"))
                if self.headers.get("Content-Type")!="image/jpeg" or not 0<size<=262144 or not 0<=timestamp<=86400000:
                    raise ValueError("无效的摄像头帧")
                self.connection.settimeout(5)
                payload=self.rfile.read(size)
                if len(payload)!=size:
                    raise ValueError("摄像头帧传输不完整")
                source.submit(match[1],timestamp,payload)
                self._json({"accepted":True},202)
            elif path=="/api/uploads":
                self._upload()
            elif path=="/api/sessions/start":
                self._json(self.server.controller.start(self._body()),201)
            elif path=="/api/v1/diagnostics/bc":
                from .web_api import DiagnosticRequest,run_bc_diagnostic
                self._json(run_bc_diagnostic(DiagnosticRequest(**self._body())))
            elif re.fullmatch(r"/api/sessions/[^/]+/control",path):
                self._json(self.server.controller.command(path.split("/")[3],self._body()),202)
            elif re.fullmatch(r"/api/sessions/[^/]+/feedback",path):
                self._json(self.server.controller.feedback_ack(path.split("/")[3],self._body()),202)
            else:
                self._json({"error":"Not found"},404)
        except (ValueError,KeyError,TypeError,json.JSONDecodeError) as exc:
            self._json({"error":str(exc)},400)
        except (BrokenPipeError,ConnectionResetError):
            pass

    def do_DELETE(self):
        if not self._trusted(mutation=True):
            return
        try:
            parts=urlsplit(self.path).path.split("/")
            active=self.server.controller.current
            if len(parts)!=4 or parts[1]!="api":
                self._json({"error":"Not found"},404)
                return
            if parts[2]=="sessions":
                if active and active.sid==parts[3] and active.thread.is_alive():
                    raise ValueError("请先结束当前训练")
                self.server.store.delete_session(parts[3])
            elif parts[2]=="uploads":
                if active and active.thread.is_alive() and active.config["upload_id"]==parts[3]:
                    raise ValueError("此视频正在使用，请先结束训练")
                self.server.store.delete_upload(parts[3])
            else:
                raise ValueError("Not found")
            self._json({"deleted":True})
        except (ValueError,OSError) as exc:
            self._json({"error":str(exc)},400)

    def _upload(self):
        length=int(self.headers.get("Content-Length","0"))
        if not 0<length<=MAX_UPLOAD:
            raise ValueError("请选择不超过 1GB 的本地视频")
        name=unquote(self.headers.get("X-File-Name","video.mp4")).replace("\\","/").split("/")[-1][:120]
        ext=Path(name).suffix.lower()
        if ext not in (".mp4",".mov",".mkv",".avi",".webm"):
            raise ValueError("不支持的视频类型")
        uid=str(uuid4())
        relative=f"uploads/{uid}{ext}"
        path=self.server.store.safe_path(relative)
        try:
            with path.open("xb") as out:
                remaining=length
                while remaining:
                    chunk=self.rfile.read(min(65536,remaining))
                    if not chunk:
                        raise ValueError("视频导入未完成")
                    out.write(chunk)
                    remaining-=len(chunk)
            import av
            with av.open(str(path)) as media:
                if not media.streams.video:
                    raise ValueError("文件没有视频轨道")
                next(media.decode(video=0))  # validate actual media, not filename
            self.server.store.add_upload(uid,name,relative)
        except Exception as exc:
            path.unlink(missing_ok=True)  # only this request's new, server-owned file
            raise ValueError("无法读取此视频："+str(exc)) from exc
        self._json({"id":uid,"name":name},201)
