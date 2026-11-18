from importlib.util import find_spec
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from movesight.coaching.knee_spacing import measure_spacing, personal_cue


@unittest.skipUnless(find_spec("numpy"), "Research geometry needs NumPy")
class TransferGeometryTests(unittest.TestCase):
    def setUp(self):
        import numpy as np
        self.np = np
        self.a = np.tile([[45., 20.], [65, 20], [28, 40], [82, 40], [25, 80], [85, 80]], (18, 1, 1))
        self.a[7:12, :2, 1] = 55  # hips below knees at the true bottom
        self.mask = np.ones((18, 6), dtype=bool)

    def measure(self):
        return measure_spacing(self.a, self.mask, 200, 100)

    def test_does_not_require_knee_vertically_below_hip(self):
        reference = self.measure()
        self.assertEqual((reference["window_first"], reference["window_last"]), (107, 111))
        self.a[7:12, 2:4, 0] = [40, 70]
        self.assertEqual(personal_cue(self.measure(), [reference, reference])["cue"], "trigger")

    def test_missing_bottom_or_unobservable_locator_cannot_move_the_window(self):
        self.mask[9, 2] = False
        missing = self.measure()
        self.assertEqual((missing["spacing"], missing["window_first"]), (None, 107))
        self.mask[16, 4] = False
        self.assertEqual(self.measure()["reason"], "BOTTOM_LOCATION_UNOBSERVED")

    def test_crossed_feet_and_reversed_landmark_order_are_rejected(self):
        self.a[7:12, 4:6, 0] = [85, 25]
        self.assertIsNone(self.measure()["spacing"])
        self.a[:, 4:6, 0] = [25, 85]
        self.a[0, :, 0] *= -1
        self.assertIsNone(self.measure()["spacing"])

    def test_no_trigger_is_never_a_pass_and_measured_reference_is_required(self):
        m = self.measure()
        self.assertEqual(personal_cue(m, [m, m])["cue"], "no_trigger")
        self.assertEqual(personal_cue(m, [dict(spacing=None), m])["cue"], "unavailable")
        with self.assertRaises(ValueError):
            personal_cue(m, [m])

    def test_3d_angle_uses_depth_and_censors_unmeasured_joints(self):
        from compare_c_trunk_views import angles_3d
        a = self.np.ones((2, 3, 4))
        a[:, :, :3] = [[1, 0, 0], [0, 0, 0], [-1, 0, 1]]
        a[1, 0, 3] = 0
        angles = angles_3d(a, [0, 1, 2])
        self.assertAlmostEqual(angles[0], 135)
        self.assertTrue(self.np.isnan(angles[1]))

    def test_ec3d_wrong_payload_is_rejected_before_deserialization(self):
        from tempfile import TemporaryDirectory
        from validate_c_ec3d import sequences
        with TemporaryDirectory() as folder:
            p = Path(folder) / "untrusted"
            p.write_bytes(b"0000")
            with self.assertRaisesRegex(ValueError, "pinned author release"):
                sequences(p, {"source_bytes": 4, "source_blob": "0"*40})
