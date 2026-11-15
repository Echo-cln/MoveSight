"""B: side-view motion phases, cycle events and lifecycle handling."""
from .engine import BaselineMotionEngine, CycleRule, MotionConfig
from .geometry import joint_angle_2d

__all__ = ["BaselineMotionEngine", "CycleRule", "MotionConfig", "joint_angle_2d"]
