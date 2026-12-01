from fractions import Fraction
from importlib.util import find_spec
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from movesight.contracts.models import SCHEMA_VERSION, FrameMeta, FramePacket, SourceSpec
from movesight.vision import MediaPipePoseEngine, PoseError, PoseSettings, RGBFrameSource


@unittest.skipUnless(find_spec("av") and find_spec("numpy"), "Install movesight[vision]")
class FrameSourceTests(unittest.TestCase):
    def test_source_pts_survive_variable_intervals_and_rgb_is_immutable(self):
        import av
        import numpy as np

        with TemporaryDirectory() as directory:
            path = Path(directory) / "vfr.mkv"
            time_base = Fraction(1, 1000)
            with av.open(str(path), "w") as container:
                stream = container.add_stream("ffv1", rate=25)
                stream.width, stream.height, stream.pix_fmt = 16, 12, "bgr0"
                stream.codec_context.time_base = time_base
                for pts in (40, 81, 164):
                    pixels = np.empty((12, 16, 3), dtype=np.uint8)
                    pixels[:] = pts, 2, 3
                    frame = av.VideoFrame.from_ndarray(pixels, format="rgb24")
                    frame.pts, frame.time_base = pts, time_base
                    container.mux(stream.encode(frame))
                container.mux(stream.encode())
            source = RGBFrameSource()
            self.addCleanup(source.close)
            source.open(SourceSpec("file", file_path=str(path)), "vfr", monotonic_ns())
            frames = [source.read().frame for _ in range(3)]
            self.assertEqual([f.meta.frame_id for f in frames], [0, 1, 2])
            self.assertEqual([f.meta.t_ms for f in frames], [0, 41, 124])
            self.assertEqual(tuple(frames[0].rgb[0, 0]), (40, 2, 3))
            with self.assertRaises(ValueError):
                frames[0].rgb.setflags(write=True)
            self.assertEqual(source.read().status, "eof")
            self.assertEqual(source.read().status, "eof")


@unittest.skipUnless(find_spec("cv2") and find_spec("numpy"), "Install OpenCV and NumPy")
class CameraSourceTests(unittest.TestCase):
    def test_camera_uses_monotonic_timeline_and_reports_source_lost(self):
        import cv2
        import numpy as np

        pixels = np.zeros((2, 2, 3), dtype=np.uint8)
        pixels[:] = (7, 11, 13)
        capture = Mock()
        capture.read.side_effect = [(False, None), (True, pixels), (False, None), (False, None)]
        source = RGBFrameSource()
        self.addCleanup(source.close)
        with (
            patch.object(cv2, "VideoCapture", return_value=capture),
            patch("movesight.vision.source.monotonic_ns", side_effect=[
                1_010_000_000, 1_020_000_000, 1_100_000_000, 1_700_000_000,
            ]),
        ):
            source.open(SourceSpec("camera", device_index=0), "cam", 1_000_000_000)
            self.assertEqual(source.read().status, "waiting")
            packet = source.read().frame
            self.assertEqual((packet.meta.frame_id, packet.meta.t_ms), (0, 20))
            self.assertEqual(tuple(packet.rgb[0, 0]), (13, 11, 7))
            self.assertEqual(source.read().status, "waiting")
            self.assertEqual(source.read().reason_code, "SOURCE_LOST")
            capture.release.assert_called_once()

    def test_camera_buffered_frames_in_one_millisecond_keep_capture_timestamps(self):
        import cv2
        import numpy as np

        capture = Mock()
        capture.read.return_value = (True, np.zeros((2, 2, 3), dtype=np.uint8))
        observed = [1_020_100_000, 1_020_700_000, 1_053_000_000]
        source = RGBFrameSource()
        self.addCleanup(source.close)
        with (
            patch.object(cv2, "VideoCapture", return_value=capture),
            patch("movesight.vision.source.monotonic_ns", side_effect=observed),
        ):
            source.open(SourceSpec("camera", device_index=0), "cam", 1_000_000_000)
            frames = [source.read().frame.meta for _ in observed]
        self.assertEqual([f.t_ms for f in frames], [20, 21, 53])
        self.assertEqual([f.captured_mono_ns for f in frames], observed)


@unittest.skipUnless(find_spec("numpy"), "Install NumPy")
class PoseEngineTests(unittest.TestCase):
    def test_auto_view_requires_stable_evidence_and_reacquires_squat_side(self):
        import numpy as np

        def landmarks(depth):
            points = [SimpleNamespace(x=.5, y=.4, z=0., visibility=.99, presence=.99) for _ in range(33)]
            for left, right in ((11, 12), (23, 24)):
                points[left].x = .45
                points[right].x = .55
                points[right].z = depth
            points[27].y = .85
            return points

        detector = Mock()
        vision = SimpleNamespace(
            PoseLandmarkerOptions=Mock(), RunningMode=SimpleNamespace(VIDEO=1),
            PoseLandmarker=SimpleNamespace(create_from_options=Mock(return_value=detector)),
        )
        mp = SimpleNamespace(__version__="fake", tasks=SimpleNamespace(vision=vision, BaseOptions=Mock()),
                             Image=Mock(), ImageFormat=SimpleNamespace(SRGB=1))
        with TemporaryDirectory() as directory:
            model = Path(directory) / "model.task"
            model.write_bytes(b"fake model")
            with patch.dict(sys.modules, {"mediapipe": mp}):
                engine = MediaPipePoseEngine(model, PoseSettings(view="auto"))
        self.addCleanup(engine.close)
        rgb = np.full((120, 160, 3), 120, dtype=np.uint8)
        actual = []
        for i, depth in enumerate((0., 0., 0., -.3, .3, .3, .3, -.3, -.3, -.3, .3, .3, .3)):
            detector.detect_for_video.return_value = SimpleNamespace(
                pose_landmarks=[landmarks(0.)], pose_world_landmarks=[landmarks(depth)])
            pose = engine.process(FramePacket(FrameMeta(SCHEMA_VERSION, "auto", i, i*200, 160, 120, i), rgb))
            actual.append((pose.view, pose.view_source))
        unknown = ("unknown", "unknown")
        left = ("left_side", "estimated")
        right = ("right_side", "estimated")
        self.assertEqual(actual, [unknown]*6 + [left] + [unknown]*2 + [right] + [unknown]*2 + [left])

    def test_occluded_coordinate_is_not_replaced_and_recovery_resets_filter(self):
        import numpy as np

        def candidates(knee_x, knee_visibility):
            joints = [SimpleNamespace(x=0.5, y=0.4, z=0.0, visibility=0.99, presence=0.98)
                      for _ in range(33)]
            joints[25].x, joints[25].visibility = knee_x, knee_visibility
            joints[27].y = 0.85
            return SimpleNamespace(pose_landmarks=[joints])

        detector = Mock()
        detector.detect_for_video.side_effect = [
            candidates(0.4, 0.99), candidates(1.1, 0.1), candidates(0.8, 0.99),
            SimpleNamespace(pose_landmarks=[]),
        ]
        vision = SimpleNamespace(
            PoseLandmarkerOptions=Mock(), RunningMode=SimpleNamespace(VIDEO=1),
            PoseLandmarker=SimpleNamespace(create_from_options=Mock(return_value=detector)),
        )
        mp = SimpleNamespace(
            __version__="fake", tasks=SimpleNamespace(vision=vision, BaseOptions=Mock()),
            Image=Mock(), ImageFormat=SimpleNamespace(SRGB=1),
        )
        with TemporaryDirectory() as directory:
            model = Path(directory) / "model.task"
            model.write_bytes(b"fake model")
            with patch.dict(sys.modules, {"mediapipe": mp}):
                engine = MediaPipePoseEngine(model, PoseSettings(view="left_side"))
        self.addCleanup(engine.close)
        rgb = np.full((120, 160, 3), 120, dtype=np.uint8)
        metas = [FrameMeta(SCHEMA_VERSION, "pose", i, 33 * i, 160, 120, i) for i in range(4)]
        first, obscured, recovery, absent = [engine.process(FramePacket(m, rgb)) for m in metas]
        self.assertEqual(first.tracking_status, "tracked")
        self.assertEqual((first.view, first.view_source, first.view_confidence), ("left_side", "manual", None))
        self.assertEqual(obscured.tracking_status, "low_quality")
        self.assertIn("LOW_VISIBILITY", obscured.reason_codes)
        self.assertEqual((obscured.landmarks[25].x, obscured.landmarks[25].visibility), (1.1, 0.1))
        self.assertEqual(recovery.landmarks[25].x, 0.8)
        self.assertEqual((absent.tracking_status, absent.landmarks), ("no_person", (None,) * 33))
        self.assertIs(absent.meta, metas[-1])
        with self.assertRaises(PoseError):
            engine.process(FramePacket(metas[-1], rgb))
