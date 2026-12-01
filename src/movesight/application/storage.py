"""Local SQLite results and exact source-to-recording frame indexes."""
from dataclasses import asdict
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from threading import RLock

from .target_count import target_decision


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def dumps(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


class Store:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        (self.root / "media").mkdir(exist_ok=True)
        (self.root / "uploads").mkdir(exist_ok=True)
        self.lock = RLock()
        self.db = sqlite3.connect(self.root / "training.sqlite3", check_same_thread=False)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS sessions(id TEXT PRIMARY KEY, created TEXT, status TEXT, data TEXT);
            CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY, session TEXT, event_id TEXT UNIQUE, data TEXT);
            CREATE INDEX IF NOT EXISTS event_session ON events(session,seq);
            CREATE TABLE IF NOT EXISTS poses(session TEXT, t_ms INTEGER, data TEXT, PRIMARY KEY(session,t_ms));
            CREATE TABLE IF NOT EXISTS recording_index(session TEXT, frame_index INTEGER, video_pts_ms INTEGER,
                source_frame_id INTEGER, source_t_ms INTEGER, PRIMARY KEY(session,frame_index));
            CREATE TABLE IF NOT EXISTS uploads(id TEXT PRIMARY KEY, name TEXT, relative_path TEXT);
            CREATE TABLE IF NOT EXISTS diagnostics(session TEXT PRIMARY KEY, data TEXT);
        """)
        # A killed application cannot silently leave a train session 'running'.
        with self.lock, self.db:
            rows = self.db.execute("SELECT id,data FROM sessions WHERE status='running'").fetchall()
            for sid, raw in rows:
                data = json.loads(raw)
                data.update(status="interrupted", detail="上次程序退出前未完成收尾", recording={"status":"failed","reason":"APPLICATION_INTERRUPTED"})
                self.db.execute("UPDATE sessions SET status='interrupted',data=? WHERE id=?", (dumps(data), sid))

    def save_session(self, sid, data):
        with self.lock, self.db:
            self.db.execute("INSERT INTO sessions VALUES(?,?,?,?) ON CONFLICT(id) DO UPDATE SET status=excluded.status,data=excluded.data",
                            (sid, data.get("created_at", utc_now()), data["status"], dumps(data)))

    def events(self, sid, events):
        with self.lock, self.db:
            for event in events:
                self.db.execute("INSERT OR IGNORE INTO events(session,event_id,data) VALUES(?,?,?)",
                                (sid, event.meta.event_id, dumps(asdict(event))))

    def pose(self, sid, pose):
        with self.lock, self.db:
            self.db.execute("INSERT OR REPLACE INTO poses VALUES(?,?,?)", (sid, pose.meta.t_ms, dumps(asdict(pose))))

    def nearest_pose(self, sid, at_ms):
        with self.lock:
            row = self.db.execute("SELECT t_ms,data FROM poses WHERE session=? AND t_ms<=? ORDER BY t_ms DESC LIMIT 1", (sid, at_ms)).fetchone()
        return json.loads(row[1]) if row and at_ms-row[0] <= 250 else None

    def index(self, sid, frame_index, video_pts_ms, frame_id, source_ms):
        with self.lock, self.db:
            self.db.execute("INSERT INTO recording_index VALUES(?,?,?,?,?)", (sid, frame_index, video_pts_ms, frame_id, source_ms))

    def recording_index(self, sid):
        with self.lock:
            rows = self.db.execute("SELECT frame_index,video_pts_ms,source_frame_id,source_t_ms FROM recording_index WHERE session=? ORDER BY frame_index", (sid,)).fetchall()
        return [dict(zip(("video_frame_index","video_pts_ms","source_frame_id","source_t_ms"), row), is_duplicate=False) for row in rows]

    def save_diagnostics(self,sid,data):
        with self.lock,self.db:
            self.db.execute("INSERT OR REPLACE INTO diagnostics VALUES(?,?)",(sid,dumps(data)))

    def diagnostics(self,sid):
        with self.lock:
            row=self.db.execute("SELECT data FROM diagnostics WHERE session=?",(sid,)).fetchone()
        return json.loads(row[0]) if row else None

    def add_upload(self, uid, name, relative):
        with self.lock, self.db:
            self.db.execute("INSERT INTO uploads VALUES(?,?,?)", (uid, name, relative))

    def uploads(self):
        with self.lock:
            rows = self.db.execute("SELECT id,name FROM uploads ORDER BY rowid DESC LIMIT 30").fetchall()
        return [dict(id=uid, name=name) for uid, name in rows]

    def upload_path(self, uid):
        with self.lock:
            row = self.db.execute("SELECT relative_path FROM uploads WHERE id=?", (uid,)).fetchone()
        if not row:
            raise ValueError("未找到视频，请先选择并导入视频")
        return self.safe_path(row[0])

    def safe_path(self, relative):
        path = (self.root / relative).resolve()
        if not path.is_relative_to(self.root) or path == self.root:
            raise ValueError("Invalid local media path")
        return path

    def record(self, sid):
        with self.lock:
            row = self.db.execute("SELECT data FROM sessions WHERE id=?", (sid,)).fetchone()
            if not row:
                return None
            data = json.loads(row[0])
            events = [json.loads(r[0]) for r in self.db.execute("SELECT data FROM events WHERE session=? ORDER BY seq", (sid,))]
        starts = {e['rep_id']:e for e in events if e.get('event_type')=='rep.started'}
        closes = [e for e in events if e.get("event_type") == "rep.closed"]
        closed_ids={e["rep_id"] for e in closes}
        unclosed=[e for e in events if e.get("event_type")=="rep.started" and e["rep_id"] not in closed_ids]
        finals = {e["rep_id"]:e for e in events if e.get("event_type") == "quality.updated" and e["stage"] == "final"}
        reps, attempts = [], []
        for event in closes:
            quality = finals.get(event["rep_id"])
            item = dict(event, quality_event=quality, start_emitted_mono_ns=starts.get(event['rep_id'],{}).get('meta',{}).get('emitted_mono_ns'))
            attempts.append(item)
            if event["status"] == "completed":
                verdict = quality["overall"] if quality else "unknown"
                reasons = list(dict.fromkeys(c["reason_code"] for c in quality["checks"] if c["reason_code"])) if quality else ["QUALITY_PENDING"]
                if "count_mode" in data:
                    decision = target_decision(event["exercise_id"], data["experimental"], quality)
                    override = data["target_overrides"].get(event["rep_id"])
                    item["target_decision"] = dict(decision, override=override,
                        credited=decision["verdict"] == "pass" or bool(override))
                reps.append(dict(exercise=event["exercise_id"], rep_id=event["rep_id"],
                    attempt_index=event["attempt_index"], completed_index=event["completed_index"],
                    state="completed", quality=verdict, reason="；".join(reasons) or "本检查范围内未发现偏离",
                    start_ms=event["start_ms"], end_ms=event["end_ms"], set_id=event["meta"]["set_id"],
                    target_decision=item.get("target_decision"), checks=quality["checks"] if quality else []))
        attempts.extend(dict(e,quality_event=None,audit_status="unclosed") for e in unclosed)
        attempts.sort(key=lambda e:e["start_ms"])
        feedback=[e for e in events if e.get("event_type")=="feedback.requested"]
        acks=[e for e in events if e.get("event_type")=="feedback.delivery"]
        data.update(reps=reps, attempts=attempts, source="live", events_count=len(events),
                    feedback_events=feedback, feedback_acks=acks)
        data["summary"] = dict(completed=len(reps), attempts=len(attempts),
            open=len(unclosed),pending_quality=sum(e["status"]=="completed" and e["rep_id"] not in finals for e in closes),
            aborted=sum(e["status"]=="aborted" for e in closes), incomplete=sum(e["status"]=="incomplete" for e in closes),
            **{v:sum(r["quality"]==v for r in reps) for v in ("pass","fail","unknown")})
        if "count_mode" in data:
            data["summary"]["targets"] = sum(r["target_decision"]["credited"] for r in reps)
        return data

    def records(self):
        with self.lock:
            ids = [r[0] for r in self.db.execute("SELECT id FROM sessions ORDER BY created DESC LIMIT 100")]
        return [self.record(sid) for sid in ids]

    def delete_session(self,sid):
        record=self.record(sid)
        if not record:
            raise ValueError("训练记录不存在")
        relative=record.get("recording",{}).get("video_relative_path") or f"media/{sid}.mp4"
        if relative:
            if not relative.startswith("media/"):
                raise ValueError("Invalid recording path")
            path=self.safe_path(relative)
            if path.parent!=self.root/"media":
                raise ValueError("Invalid recording directory")
            path.unlink(missing_ok=True)
        with self.lock,self.db:
            for table in ("events","poses","recording_index","diagnostics"):
                self.db.execute(f"DELETE FROM {table} WHERE session=?",(sid,))
            self.db.execute("DELETE FROM sessions WHERE id=?",(sid,))

    def delete_upload(self,uid):
        path=self.upload_path(uid)
        if path.parent!=self.root/"uploads":
            raise ValueError("Invalid imported video path")
        path.unlink(missing_ok=True)
        with self.lock,self.db:
            self.db.execute("DELETE FROM uploads WHERE id=?",(uid,))

    def close(self):
        with self.lock:
            self.db.close()
