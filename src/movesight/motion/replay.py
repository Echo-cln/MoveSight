"""Produce C's schema-2 replay stream without importing or modifying C code."""
from dataclasses import asdict, replace
from hashlib import sha256
import json
from uuid import NAMESPACE_URL, uuid5

from movesight.contracts import Boundary
from movesight.contracts.validation import validate_pair, validate
from movesight.contracts import AnalysisContext
from .engine import BaselineMotionEngine, MotionConfig


def replay_rows(poses, context, coaching_config, *, synthetic, config=None):
    """Rebase runtime clocks explicitly; never reinterpret source media time.

    The original capture clock is archived alongside each public PoseFrame.
    now_ns is a simulated receive clock, NOT measured camera/TTS latency.
    UUIDs are deterministic for this session/config and suitable for retry.
    """
    config = config or MotionConfig()
    if context.mode != "offline":
        raise ValueError("C replay requires an explicitly offline SetContext")
    fingerprint = sha256(json.dumps({"context": asdict(context), "motion": asdict(config)},
                                   sort_keys=True).encode()).hexdigest()
    counter = 0
    now = 0
    def new_id():
        nonlocal counter
        counter += 1
        return str(uuid5(NAMESPACE_URL, f"movesight-b-v0.4:{fingerprint}:{counter}"))
    engine = BaselineMotionEngine(config, clock_ns=lambda: now, id_factory=new_id)
    engine.reset(context)
    yield {"kind": "header", "schema_version": "2.0.0", "synthetic": synthetic,
           "coaching_config": coaching_config, "session_config_hash": context.config_hash,
            "motion_version": "0.4.0", "motion_config": asdict(config),
           "clock_policy": "rebased_offline_simulated_not_latency_measurement",
           "id_prefix": f"b-{fingerprint[:12]}"}
    yield {"kind": "context", "now_ns": 0, "context": asdict(context)}
    last = None
    for original in poses:
        validate(original)
        # Raw frame/time identity is unchanged; only the process-local clock is
        # mapped into this explicitly declared offline execution clock domain.
        capture = 1_000_000_000 + original.meta.t_ms * 1_000_000
        now = capture + 1_000
        pose = replace(original, meta=replace(original.meta, captured_mono_ns=capture))
        result = engine.process(pose, context)
        validate_pair(pose, result, AnalysisContext(context.context_rev, context))
        yield {"kind": "frame", "now_ns": now + 1_000,
               "original_captured_mono_ns": original.meta.captured_mono_ns,
               "pose": asdict(pose), "motion": asdict(result)}
        last = pose.meta
    if last is None:
        raise ValueError("SOURCE_EMPTY: no PoseFrame records")
    now += 3_000
    boundary = Boundary(context.context_rev, context.set_id, last.t_ms, last.frame_id, "stop")
    events = engine.flush(boundary, context)
    yield {"kind": "boundary", "now_ns": now + 1_000,
           "boundary": asdict(boundary), "rep_events": [asdict(e) for e in events]}
