"""Experimental two-action suggestions; never chooses the executing strategy."""
from collections import deque
import math

from .geometry import select_signal


class ActionCandidateDetector:
    """Temporal ROM + torso orientation, with three agreeing spaced votes.

    Values are engineering starting points, not trained/calibrated probabilities.
    Requires both upper/lower limb evidence and a confirmed side view.
    """
    VERSION = "experimental-two-action-0.1"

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

    def observe(self, pose):
        t = pose.meta.t_ms
        if self.last_ms is not None and (t <= self.last_ms or t-self.last_ms > 500):
            self.reset()
        self.last_ms = t
        if pose.tracking_status != 'tracked' or pose.view not in ('left_side', 'right_side'):
            self.reset()
            return None
        signals = [select_signal(pose, exercise, self.visibility_min, self.presence_min,
                                  min_segment_ratio=self.min_segment_ratio)
                   for exercise in ('squat', 'pushup')]
        if any(signal is None for signal in signals):
            self.reset()
            return None
        indices = (11, 23) if pose.view == 'left_side' else (12, 24)
        shoulder, hip = (pose.landmarks[i] for i in indices)
        dx = (shoulder.x-hip.x)*pose.meta.width
        dy = (shoulder.y-hip.y)*pose.meta.height
        if math.hypot(dx, dy) < self.min_segment_ratio*max(pose.meta.width, pose.meta.height):
            self.reset()
            return None
        inclination = math.degrees(math.atan2(abs(dx), abs(dy)))
        self.samples.append((t, signals[0][1], signals[1][1], inclination))
        while self.samples and t-self.samples[0][0] > 1500:
            self.samples.popleft()
        if len(self.samples) < 8 or t-self.samples[0][0] < 1000 or t < self.next_vote_ms:
            return self.candidate
        self.next_vote_ms = t+250
        knees, elbows, inclinations = zip(*(sample[1:] for sample in self.samples))
        torso = sum(inclinations)/len(inclinations)
        vote = ('squat' if torso < 45 and max(knees)-min(knees) >= 25 else
                'pushup' if torso > 55 and max(elbows)-min(elbows) >= 25 else None)
        self.votes.append(vote)
        self.candidate = vote if len(self.votes) == 3 and vote and all(x == vote for x in self.votes) else None
        return self.candidate
