"""Exercise A's concrete adapter with synthetic SDK observations, then B."""
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import Mock, patch

from movesight.contracts import FramePacket
from movesight.contracts.validation import validate_pair
from movesight.contracts import AnalysisContext
from movesight.motion import BaselineMotionEngine
from movesight.motion.synthetic import demo_context, demo_poses
from movesight.vision import MediaPipePoseEngine, PoseSettings


@unittest.skipUnless(find_spec('numpy'), 'A integration requires NumPy')
class VisionMotionTests(unittest.TestCase):
    def test_real_a_adapter_preserves_identity_and_drives_b_for_both_actions(self):
        import numpy as np
        for exercise in ('squat', 'pushup'):
            for view in ('left_side', 'right_side'):
                with self.subTest(exercise=exercise, view=view), TemporaryDirectory() as directory:
                    ctx = demo_context(exercise)
                    poses = list(demo_poses(ctx))
                    observations = []
                    for pose in poses:
                        raw = [SimpleNamespace(x=.4, y=.1, z=0., visibility=.99, presence=.99)
                               if p is None else SimpleNamespace(x=p.x, y=p.y, z=p.z,
                                                                 visibility=p.visibility, presence=p.presence)
                               for p in pose.landmarks]
                        observations.append(SimpleNamespace(pose_landmarks=[raw]))
                    detector = Mock()
                    detector.detect_for_video.side_effect = observations
                    vision = SimpleNamespace(PoseLandmarkerOptions=Mock(), RunningMode=SimpleNamespace(VIDEO=1),
                        PoseLandmarker=SimpleNamespace(create_from_options=Mock(return_value=detector)))
                    mp = SimpleNamespace(__version__='synthetic-sdk', tasks=SimpleNamespace(vision=vision, BaseOptions=Mock()),
                                         Image=Mock(), ImageFormat=SimpleNamespace(SRGB=1))
                    model = Path(directory)/'mock.task'
                    model.write_bytes(b'synthetic SDK only')
                    with patch.dict(sys.modules, {'mediapipe': mp}):
                        a = MediaPipePoseEngine(model, PoseSettings(exercise=exercise, view=view))
                    b = BaselineMotionEngine()
                    b.reset(ctx)
                    try:
                        for input_pose in poses:
                            pixels = np.full((480, 640, 3), 128, dtype=np.uint8)
                            pose = a.process(FramePacket(input_pose.meta, pixels))
                            self.assertEqual(pose.tracking_status, 'tracked')
                            result = b.process(pose, ctx)
                            validate_pair(pose, result, AnalysisContext(1, ctx))
                        self.assertEqual(b.completed_reps, 1)
                    finally:
                        a.close()
