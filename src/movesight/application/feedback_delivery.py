"""D-owned local delivery ledger. C callbacks are drained only by the analysis worker."""
from dataclasses import asdict
from collections import deque
from threading import RLock
from time import perf_counter_ns
from uuid import uuid4
from movesight.contracts import EventMeta, FeedbackAck, validate

TERMINAL = {"displayed", "completed", "cancelled", "failed"}
MS = 1_000_000

class FeedbackDelivery:
    def __init__(self, store, sid, *, clock=perf_counter_ns, timeout_ms=15000):
        self.store, self.sid, self.clock = store, sid, clock
        self.timeout_ms = timeout_ms
        self.lock = RLock()
        self.rows = {}
        self.retired = {}
        self.callbacks = deque()
        self.context = None

    def open(self, context):
        with self.lock:
            self.context = (context.set_id, context.context_rev)

    def add(self, events, engine):
        with self.lock:
            for e in events:
                validate(e)
                if e.meta.session_id != self.sid or (e.meta.set_id, e.meta.context_rev) != self.context:
                    raise ValueError("Feedback context mismatch")
                if e.feedback_id in self.rows:
                    if self.rows[e.feedback_id]["event"] != e:
                        raise ValueError("Feedback identity conflict")
                    continue
                self.rows[e.feedback_id] = dict(event=e, engine=engine, owner=None,
                    states={c:"pending" for c in e.channels}, started={})

    def _ack(self, row, channel, status, reason=None, now=None):
        e = row["event"]
        now = self.clock() if now is None else now
        ack = FeedbackAck(EventMeta(e.meta.schema_version, str(uuid4()), self.sid,
            e.meta.set_id, e.meta.context_rev, e.meta.source_t_ms, now, "application"),
            e.feedback_id, channel, status, reason, now)
        validate(ack)
        self.store.events(self.sid, (ack,))
        row["states"][channel] = status
        if status == "started":
            row["started"][channel] = now
        self.callbacks.append((row["engine"], ack))

    def _deadline(self, row, channel):
        return (row["started"][channel] + self.timeout_ms*MS if channel in row["started"]
                else row["event"].meta.emitted_mono_ns + row["event"].ttl_ms*MS)

    def _expire(self):
        now = self.clock()
        for row in self.rows.values():
            for channel, state in row["states"].items():
                if state not in TERMINAL and now >= self._deadline(row, channel):
                    self._ack(row, channel, "cancelled", "DELIVERY_TIMEOUT" if state=="started" else "EXPIRED")

    def offers(self):
        with self.lock:
            now = self.clock()
            return [dict(feedback_id=e.feedback_id, priority=e.priority, context_rev=e.meta.context_rev)
                    for row in self.rows.values() if row["owner"] is None
                    and any(v=="pending" and now<self._deadline(row,c) for c,v in row["states"].items())
                    and (e:=row["event"]) and (e.meta.set_id,e.meta.context_rev)==self.context]

    def claim(self, fid, owner, rev):
        with self.lock:
            self._expire()
            row = self.rows.get(fid)
            if not row or row["owner"] is not None:
                raise ValueError("Feedback unavailable or already claimed")
            e = row["event"]
            if type(rev) is not int or rev != e.meta.context_rev or (e.meta.set_id,rev)!=self.context:
                raise ValueError("Feedback context changed")
            if not any(s=="pending" for s in row["states"].values()):
                raise ValueError("Feedback expired")
            row["owner"] = owner
            return dict(event=asdict(e), remaining_ms=max(0,(e.meta.emitted_mono_ns+e.ttl_ms*MS-self.clock())//MS))

    def receive(self, fid, owner, channel, status, reason):
        with self.lock:
            self._expire()
            row = self.rows.get(fid)
            if row is None:
                retired = self.retired.get(fid)
                if retired and retired[0]==owner and retired[1].get(channel)==status:
                    return {"accepted":True,"duplicate":True}
            if not row or row["owner"]!=owner or channel not in row["states"]:
                raise ValueError("Unknown feedback delivery")
            state = row["states"][channel]
            if state==status:
                return {"accepted":True,"duplicate":True}
            if state in TERMINAL:
                raise ValueError("Feedback already closed")
            if status in ("failed","cancelled"):
                if not isinstance(reason,str) or not reason or len(reason)>100:
                    raise ValueError("Feedback reason required")
            elif (channel,status,state) not in {("text","displayed","pending"),("voice","started","pending"),("voice","completed","started")}:
                raise ValueError("Invalid feedback transition")
            else:
                reason=None
            now=self.clock()
            if status in ("started","displayed","completed") and now>=self._deadline(row,channel):
                self._ack(row,channel,"cancelled","EXPIRED" if state=="pending" else "DELIVERY_TIMEOUT",now)
                raise ValueError("Feedback expired")
            self._ack(row,channel,status,reason,now)
            return {"accepted":True}

    def active_ids(self):
        with self.lock:
            now=self.clock()
            return [fid for fid,row in self.rows.items() if any(s not in TERMINAL and now<self._deadline(row,c) for c,s in row['states'].items())]

    def active(self, fid, owner):
        with self.lock:
            row=self.rows.get(fid)
            return bool(row and row["owner"]==owner and any(s not in TERMINAL and self.clock()<self._deadline(row,c) for c,s in row["states"].items()))

    def drain(self):
        with self.lock:
            self._expire()
            while self.callbacks:
                engine, ack = self.callbacks.popleft()
                engine.on_feedback_ack(ack)
            # Durable history lives in SQLite; retire finished requests.
            for fid in tuple(self.rows):
                if all(s in TERMINAL for s in self.rows[fid]["states"].values()):
                    row=self.rows.pop(fid)
                    self.retired[fid]=(row["owner"],dict(row["states"]))
                    if len(self.retired)>128:
                        del self.retired[next(iter(self.retired))]

    def cancel(self, reason):
        with self.lock:
            self.context=None
            for row in self.rows.values():
                for channel,state in row["states"].items():
                    if state not in TERMINAL:
                        self._ack(row,channel,"cancelled",reason)
            self.drain()
