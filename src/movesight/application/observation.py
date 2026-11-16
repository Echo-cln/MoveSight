"""D diagnostics: read-only A/B evidence, never a second motion engine."""
from collections import deque
from threading import RLock
from movesight.motion.geometry import signal_for_side

class ObservationTrace:
    """Bounded samples of actual geometry and decisions; no raw landmarks or media."""
    def __init__(self, limit=600):
        self.rows=deque(maxlen=limit)
        self.lock=RLock()
        self.last_t=None
        self.last_sample=None
        self.last_signature=None

    def observe(self, pose, motion, config, exercise, context_rev, status):
        t=pose.meta.t_ms
        gap=None if self.last_t is None else t-self.last_t
        self.last_t=t
        reasons=list(dict.fromkeys((*pose.reason_codes, *(motion.reason_codes if motion else ()))))
        signature=(context_rev,status,pose.tracking_status,pose.view,
                   motion.phase if motion else None,tuple(reasons),motion.completed_reps if motion else None)
        if self.last_sample is not None and t-self.last_sample<100 and signature==self.last_signature:
            return
        angles={}
        for side in ("left","right"):
            value=signal_for_side(pose,exercise,side,config.visibility_min,config.presence_min,config.min_segment_ratio)
            angles[side]=None if value is None else round(value[0],1)
        row=dict(frame_id=pose.meta.frame_id,source_t_ms=t,frame_gap_ms=gap,
                 exercise=exercise,context_rev=context_rev,status=status,
                 tracking_status=pose.tracking_status,view=pose.view,angles_deg=angles,
                 phase=motion.phase if motion else None,
                 can_count=motion.can_count if motion else None,
                 completed_reps=motion.completed_reps if motion else None,
                 candidate=motion.candidate_exercise_id if motion else None,
                 reasons=reasons)
        with self.lock:
            self.rows.append(row)
            self.last_sample=t
            self.last_signature=signature

    def latest(self):
        with self.lock:
            return dict(self.rows[-1]) if self.rows else None

    def export(self):
        with self.lock:
            return {"schema_version":"1.0","purpose":"read_only_observation_diagnostics",
                    "note":"Angles are 2-D projections from B geometry, not a second count or quality decision.",
                    "sample_policy":"100ms or state change, last 600 samples","rows":list(self.rows)}
