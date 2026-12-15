"""Small loopback-only HTTP backend for the handoff, implemented with stdlib.

Files are uploaded to opaque asset IDs. The API never reads an arbitrary path
from a request. Existing MoveSight's 8877 server remains a separate application.
"""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
from pathlib import Path
import re
import secrets
import threading
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

from .catalog import describe_action, list_actions, load_action
from .io import load_json, write_json, file_hash
from .workflow import compare_inputs, detect_trace
from . import __version__


class Store:
    def __init__(self, directory):
        self.root = Path(directory).resolve()
        self.assets = self.root / "assets"
        self.reports = self.root / "reports"
        self.assets.mkdir(parents=True, exist_ok=True)
        self.reports.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def check_id(value):
        if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{32}", value):
            raise ValueError("Expected opaque 32-character asset/report ID")
        return value

    def asset(self, asset_id):
        self.check_id(asset_id)
        meta = load_json(self.assets / (asset_id + ".metadata.json"))
        return self.assets / meta["stored_name"], meta

    def save_json_asset(self, value, name="trace.json"):
        asset_id = uuid4().hex
        path = self.assets / (asset_id + ".json")
        write_json(path, value)
        meta = {"asset_id": asset_id, "filename": name, "stored_name": path.name,
                "bytes": path.stat().st_size, "sha256": file_hash(path), "kind": "trace"}
        write_json(self.assets / (asset_id + ".metadata.json"), meta)
        return meta

    def save_report(self, report, user, reference):
        from .report import report_markdown, evidence_svg
        report_id = uuid4().hex
        write_json(self.reports / (report_id + ".json"), report)
        (self.reports / (report_id + ".md")).write_text(report_markdown(report), encoding="utf-8")
        (self.reports / (report_id + ".svg")).write_text(evidence_svg(report, user, reference), encoding="utf-8")
        return report_id


def make_server(directory, *, port=8878, token=None, max_upload_mb=1024):
    if type(port) is not int or not 0 <= port <= 65535:
        raise ValueError("Invalid TCP port")
    if type(max_upload_mb) is not int or max_upload_mb < 1:
        raise ValueError("max_upload_mb must be positive")
    if token is not None and (not isinstance(token, str) or len(token) < 16):
        raise ValueError("An explicit API token must contain at least 16 characters")
    auth_token = token or secrets.token_urlsafe(32)
    store = Store(directory)
    processing = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.0"

        def log_message(self, fmt, *args):
            # Keep tokens and input bodies out of logs; standard path/status only.
            super().log_message(fmt, *args)

        def reply(self, status, value, content_type="application/json; charset=utf-8"):
            data = json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8") if content_type.startswith("application/json") else value
            if isinstance(data, str):
                data = data.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)
            # On Windows, closing a socket with unread POST bytes can discard
            # the error response. Drain only small, length-delimited rejections.
            if status >= 400 and self.command == "POST" and not getattr(self, "body_started", False):
                timeout = self.connection.gettimeout()
                try:
                    length = self.body_length(1024 * 1024)
                    self.connection.settimeout(.2)
                    self.rfile.read(length)
                except (OSError, ValueError):
                    pass
                finally:
                    self.connection.settimeout(timeout)

        def allowed(self):
            host = self.headers.get("Host", "").split(":", 1)[0].lower()
            if host not in ("127.0.0.1", "localhost") or self.headers.get("Origin") is not None:
                self.reply(403, {"error": "LOCAL_API_ONLY", "message": "Use a local API client without a browser Origin header"})
                return False
            if urlparse(self.path).path == "/health":
                return True
            provided = self.headers.get("Authorization", "")
            if not secrets.compare_digest(provided.encode("utf-8"), ("Bearer " + auth_token).encode("utf-8")):
                self.reply(401, {"error": "AUTH_REQUIRED"})
                return False
            return True

        def body_length(self, limit):
            if self.headers.get("Transfer-Encoding"):
                raise ValueError("Chunked requests unsupported; supply Content-Length")
            raw = self.headers.get("Content-Length")
            if raw is None:
                raise ValueError("Content-Length required")
            length = int(raw)
            if not 0 < length <= limit:
                raise ValueError(f"Body length must be 1..{limit} bytes")
            return length

        def json_body(self):
            length = self.body_length(64 * 1024 * 1024)
            self.body_started = True
            data = self.rfile.read(length)
            if len(data) != length:
                raise ValueError("Incomplete request body")
            def bad(value):
                raise ValueError(f"Non-finite JSON: {value}")
            result = json.loads(data, parse_constant=bad)
            if not isinstance(result, dict):
                raise ValueError("JSON body must be an object")
            return result

        def trace_input(self, body, side):
            if side in body and side + "_asset_id" in body:
                raise ValueError("Use either inline trace or asset ID, not both")
            if side in body:
                return body[side]
            path, meta = store.asset(body[side + "_asset_id"])
            if path.suffix != ".json":
                raise ValueError("Compare requires an annotated trace JSON asset")
            return load_json(path)

        def do_GET(self):
            if not self.allowed():
                return
            try:
                path = urlparse(self.path).path
                if path == "/health":
                    self.reply(200, {"service": "MoveSightHandoff42", "version": __version__, "teacher_tasks": [2, 3, 4]})
                elif path == "/api/v2/actions":
                    self.reply(200, {"actions": [describe_action(a, summary=True) for a in list_actions()]})
                elif path.startswith("/api/v2/actions/"):
                    self.reply(200, describe_action(load_action(path.rsplit("/", 1)[1])))
                elif path.startswith("/api/v2/reports/"):
                    name = path.rsplit("/", 1)[1]
                    parts = name.rsplit(".", 1)
                    rid, ext = (parts[0], parts[1]) if len(parts) == 2 else (name, "json")
                    store.check_id(rid)
                    if ext not in ("json", "md", "svg"):
                        raise ValueError("Report format must be json, md or svg")
                    target = store.reports / (rid + "." + ext)
                    if ext == "json":
                        self.reply(200, load_json(target))
                    else:
                        self.reply(200, target.read_bytes(), "image/svg+xml; charset=utf-8" if ext == "svg" else "text/markdown; charset=utf-8")
                elif path.startswith("/api/v2/assets/"):
                    target, meta = store.asset(path.rsplit("/", 1)[1])
                    # Return metadata, not a general file-server endpoint.
                    self.reply(200, {k:v for k,v in meta.items() if k != "stored_name"})
                else:
                    self.reply(404, {"error": "NOT_FOUND"})
            except FileNotFoundError:
                self.reply(404, {"error": "NOT_FOUND"})
            except (ValueError, KeyError, TypeError) as exc:
                self.reply(400, {"error": "INVALID_REQUEST", "message": str(exc)})

        def do_POST(self):
            if not self.allowed():
                return
            acquired = False
            try:
                parsed = urlparse(self.path)
                if parsed.path == "/api/v2/assets":
                    name = parse_qs(parsed.query).get("filename", [""])[0]
                    if not name or "/" in name or "\\" in name or "\x00" in name:
                        raise ValueError("filename must be a basename")
                    suffix = Path(name).suffix.lower()
                    if suffix not in (".mp4", ".mov", ".mkv", ".avi", ".webm", ".json", ".jsonl"):
                        raise ValueError("Unsupported video/trace extension")
                    remaining = length = self.body_length(max_upload_mb * 1024 * 1024)
                    self.body_started = True
                    aid = uuid4().hex
                    target = store.assets / (aid + suffix)
                    temp = target.with_suffix(suffix + ".part")
                    try:
                        with temp.open("xb") as stream:
                            while remaining:
                                chunk = self.rfile.read(min(1024*1024, remaining))
                                if not chunk:
                                    raise ValueError("Incomplete upload")
                                stream.write(chunk)
                                remaining -= len(chunk)
                        temp.replace(target)
                    finally:
                        temp.unlink(missing_ok=True)
                    meta = {"asset_id": aid, "filename": name, "stored_name": target.name,
                            "bytes": length, "sha256": file_hash(target), "kind": "trace" if suffix == ".json" else "input"}
                    write_json(store.assets / (aid + ".metadata.json"), meta)
                    self.reply(201, {k:v for k,v in meta.items() if k != "stored_name"})
                    return
                body = self.json_body()
                if parsed.path not in ("/api/v2/compare", "/api/v2/extract", "/api/v2/analyze", "/api/v2/stages"):
                    self.reply(404, {"error": "NOT_FOUND"})
                    return
                acquired = processing.acquire(blocking=False)
                if not acquired:
                    self.reply(409, {"error": "PROCESSOR_BUSY", "message": "This local prototype processes one analysis at a time"})
                    return
                action = load_action(body["action_id"])
                auto = body.get("auto_phases", False)
                if type(auto) is not bool:
                    raise ValueError("auto_phases must be a JSON boolean")
                cycle = body.get("cycle", 1)
                if parsed.path == "/api/v2/stages":
                    trace = detect_trace(action, self.trace_input(body, "trace"), cycle=cycle)
                    meta = store.save_json_asset(trace)
                    self.reply(200, {"trace_asset_id": meta["asset_id"], "trace": trace})
                    return
                options = dict(auto_phases=auto, cycle=cycle, reference_cycle=body.get("reference_cycle", 1),
                               all_cycles=body.get("all_cycles", False),
                               allow_provisional=body.get("allow_provisional", False))
                if parsed.path == "/api/v2/compare":
                    user, reference = self.trace_input(body, "user"), self.trace_input(body, "reference")
                    report, user, reference = compare_inputs(action, user, reference, **options)
                    rid = store.save_report(report, user, reference)
                    self.reply(200, {"report_id": rid, "report": report})
                else:
                    from .video import extract_video
                    def extract(spec):
                        video, _ = store.asset(spec["asset_id"])
                        if video.suffix not in (".mp4", ".mov", ".mkv", ".avi", ".webm"):
                            raise ValueError("Expected a video asset")
                        trace, stats = extract_video(video, action, view=spec["view"], facing=spec["facing"],
                            visible_side=spec["visible_side"], phases=spec.get("phases", []),
                            max_frames=spec.get("max_frames", 18000), stride=spec.get("stride", 1),
                            rotation_degrees=spec.get("rotation_degrees", 0))
                        if "working_side" in spec:
                            trace["working_side"] = spec["working_side"]
                        return trace, stats
                    if parsed.path == "/api/v2/extract":
                        trace, stats = extract(body)
                        from .trace import validate_trace
                        validate_trace(trace)
                        if auto:
                            if trace["phases"]:
                                raise ValueError("Choose reviewed phases or auto_phases")
                            trace = detect_trace(action, trace, cycle=cycle)
                        elif cycle != 1:
                            raise ValueError("Cycle selection requires auto_phases")
                        asset = store.save_json_asset(trace)
                        self.reply(200, {"trace_asset_id": asset["asset_id"], "trace": trace, "vision_stats": stats})
                    else:
                        if type(options["allow_provisional"]) is not bool:
                            raise ValueError("allow_provisional must be a JSON boolean")
                        user, us = extract(body["user_video"])
                        reference, rs = extract(body["reference_video"])
                        report, user, reference = compare_inputs(action, user, reference, **options)
                        ua, ra = store.save_json_asset(user), store.save_json_asset(reference)
                        rid = store.save_report(report, user, reference)
                        self.reply(200, {"report_id": rid, "user_trace_asset_id": ua["asset_id"],
                            "reference_trace_asset_id": ra["asset_id"], "report": report,
                            "vision_stats": {"user": us, "reference": rs}})
            except FileNotFoundError:
                self.reply(404, {"error": "ASSET_OR_MODEL_NOT_FOUND"})
            except (ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
                self.reply(400, {"error": "INVALID_REQUEST", "message": str(exc)})
            except (RuntimeError, ImportError, OSError) as exc:
                self.reply(503, {"error": "PROCESSING_UNAVAILABLE", "message": str(exc)})
            finally:
                if acquired:
                    processing.release()

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    server.auth_token = auth_token
    server.store = store
    return server


def serve(directory, *, port=8878, token=None, max_upload_mb=1024):
    server = make_server(directory, port=port, token=token, max_upload_mb=max_upload_mb)
    print(f"MoveSightHandoff42: http://127.0.0.1:{server.server_port}", flush=True)
    print(f"Authorization: Bearer {server.auth_token}", flush=True)
    print("GET /health; authenticated GET /api/v2/actions; Ctrl+C stops the service.", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
