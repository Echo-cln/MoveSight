"""Experimental two-action suggestions; never chooses the executing strategy."""
from collections import deque
import math

from .geometry import select_signal


class ActionCandidateDetector:
    """Action-specific evidence + torso orientation, with spaced stable votes.

    Values are engineering starting points, not trained/calibrated probabilities.
    A squat does not require visible wrists/elbows. A push-up does not require
    measurable knee ROM. Missing required observations always clear a stale
    suggestion. Slow cycles retain up to four seconds of actual observations.
    """
    VERSION = "experimental-two-action-0.2"

    def __init__(self, visibility_min=.5, presence_min=.5, min_segment_ratio=.02):
        self.visibility_min = visibility_min
        self.presence_min = presence_min
        self.min_segment_ratio = min_segment_ratio
        self.reset()

    def reset(self):
        self.samples = deque()
        self.votes = deque(maxlen=3)
        self.next_vote_ms = 0
        self.last_ms = None
        self.candidate = None
        self.status = "collecting"
        self.reason_codes = ["CANDIDATE_MORE_OBSERVATIONS"]
        self.features = {}
        self.last_pose_identity = None
        self.last_motion_ms = None
        self.motion_anchor = None
        self.identity = None

    def snapshot(self):
        """JSON-safe evidence; confidence is intentionally uncalibrated/None."""
        return dict(version=self.VERSION,status=self.status,candidate_exercise_id=self.candidate,
                    confidence=None,reason_codes=list(self.reason_codes),features=dict(self.features),
                    source_frame=dict(self.last_pose_identity) if self.last_pose_identity else None,votes=list(self.votes))

    def _unobservable(self, reason):
        identity=self.last_pose_identity
        self.reset()
        self.last_pose_identity=identity
        self.status="unobservable"
        self.reason_codes=[reason]
        return None

    def observe(self, pose):
        t = pose.meta.t_ms
        identity=(pose.meta.session_id,pose.view)
        if self.identity not in (None,identity):
            self.reset()
        if self.last_ms is not None and (t <= self.last_ms or t-self.last_ms > 500):
            self.reset()
        self.identity=identity
        self.last_ms = t
        self.last_pose_identity=dict(session_id=pose.meta.session_id,frame_id=pose.meta.frame_id,t_ms=t)
        if pose.tracking_status == 'no_person':
            return self._unobservable("NO_PERSON")
        if pose.tracking_status=='low_quality' and (not pose.reason_codes or
                not set(pose.reason_codes)<={"LOW_VISIBILITY","OUT_OF_FRAME","SMALL_SUBJECT","LOW_LIGHT"}):
            return self._unobservable("CANDIDATE_OBSERVATION_REJECTED")
        if pose.view not in ('left_side','right_side'):
            return self._unobservable("CANDIDATE_SIDE_VIEW_REQUIRED")
        indices = (11, 23) if pose.view == 'left_side' else (12, 24)
        shoulder, hip = (pose.landmarks[i] for i in indices)
        if any(p is None or p.visibility<self.visibility_min or
               (p.presence is not None and p.presence<self.presence_min) or
               not(0<=p.x<=1 and 0<=p.y<=1) for p in (shoulder,hip)):
            return self._unobservable("CANDIDATE_TORSO_UNOBSERVABLE")
        dx = (shoulder.x-hip.x)*pose.meta.width
        dy = (shoulder.y-hip.y)*pose.meta.height
        if math.hypot(dx, dy) < self.min_segment_ratio*max(pose.meta.width, pose.meta.height):
            return self._unobservable("CANDIDATE_TORSO_UNOBSERVABLE")
        inclination = math.degrees(math.atan2(abs(dx), abs(dy)))
        ankle=pose.landmarks[27 if pose.view=='left_side' else 28]
        body_inclination=None
        if (ankle and ankle.visibility>=self.visibility_min and
                (ankle.presence is None or ankle.presence>=self.presence_min) and
                0<=ankle.x<=1 and 0<=ankle.y<=1):
            bx=(shoulder.x-ankle.x)*pose.meta.width
            by=(shoulder.y-ankle.y)*pose.meta.height
            if math.hypot(bx,by)>=self.min_segment_ratio*max(pose.meta.width,pose.meta.height):
                body_inclination=math.degrees(math.atan2(abs(bx),abs(by)))
        # An oblique camera can project a plank torso at ~48 degrees even
        # though the shoulder-to-ankle body axis is consistently horizontal.
        # Require that independent body-axis evidence in the ambiguous band.
        horizontal = inclination>65 or (inclination>40 and body_inclination is not None and body_inclination>55)
        vertical = inclination<55 and (body_inclination is None or body_inclination<45)
        action="pushup" if horizontal else "squat" if vertical else None
        if action is None:
            return self._unobservable("CANDIDATE_AMBIGUOUS_ORIENTATION")
        signal=select_signal(pose,action,self.visibility_min,self.presence_min,
                             min_segment_ratio=self.min_segment_ratio)
        if signal is None:
            return self._unobservable("CANDIDATE_REQUIRED_JOINTS_UNOBSERVABLE")
        if self.samples and self.samples[-1][1]!=action:
            self.reset()
            self.identity=identity
            self.last_ms=t
            self.last_pose_identity=dict(session_id=pose.meta.session_id,frame_id=pose.meta.frame_id,t_ms=t)
        angle=signal[1]
        if self.motion_anchor is None:
            self.motion_anchor=angle
            self.last_motion_ms=t
        elif abs(angle-self.motion_anchor)>=5:
            self.motion_anchor=angle
            self.last_motion_ms=t
        self.samples.append((t,action,angle,inclination,hip.y*pose.meta.height,math.hypot(dx,dy)))
        while self.samples and t-self.samples[0][0] > 4000:
            self.samples.popleft()
        angles=[x[2] for x in self.samples]
        rom=max(angles)-min(angles)
        torso_scale=sum(x[5] for x in self.samples)/len(self.samples)
        hip_drop=(max(x[4] for x in self.samples)-min(x[4] for x in self.samples))/max(1,torso_scale)
        self.features=dict(angle_range_deg=round(rom,2),torso_inclination_deg=round(inclination,2),
                           body_inclination_deg=None if body_inclination is None else round(body_inclination,2),
                           hip_vertical_range_torso_ratio=round(hip_drop,3),
                           samples=len(self.samples),window_ms=t-self.samples[0][0],
                           moving_joint="knee" if action=="squat" else "elbow")
        if t-self.last_motion_ms>2000:
            self.candidate=None
            self.votes.clear()
            self.status="static"
            self.reason_codes=["CANDIDATE_NO_RECENT_MOTION"]
            return None
        if len(self.samples)<6 or t-self.samples[0][0]<800:
            self.status="collecting"
            self.reason_codes=["CANDIDATE_MORE_OBSERVATIONS"]
            return None
        if rom<22:
            self.candidate=None
            self.votes.clear()
            self.status="collecting_motion"
            self.reason_codes=["CANDIDATE_RANGE_TOO_SMALL"]
            return None
        if action=="squat" and hip_drop<.15:
            self.candidate=None
            self.votes.clear()
            self.status="collecting_motion"
            self.reason_codes=["CANDIDATE_HIP_DESCENT_REQUIRED"]
            return None
        if t < self.next_vote_ms:
            return self.candidate
        self.next_vote_ms=t+250
        self.votes.append(action)
        self.candidate=action if len(self.votes)==3 and all(x==action for x in self.votes) else None
        self.status="stable" if self.candidate else "stabilizing"
        self.reason_codes=[] if self.candidate else ["CANDIDATE_NEEDS_STABLE_VOTES"]
        return self.candidate
