"""B: side-view motion phases, cycle events and lifecycle handling."""
from .engine import BaselineMotionEngine, CycleRule, MotionConfig
VERSION = "0.4.0"
from .geometry import joint_angle_2d

__all__ = ["BaselineMotionEngine", "CycleRule", "MotionConfig", "joint_angle_2d"]
