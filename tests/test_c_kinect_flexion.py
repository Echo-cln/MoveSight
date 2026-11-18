"""Coordinate convention and monocular lower-leg assumptions in the offline squat study."""
from importlib.util import find_spec
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))


@unittest.skipUnless(find_spec("numpy"),"optional NumPy for motion capture research")
class KinectFlexionTests(unittest.TestCase):
    def test_author_leg_hierarchy_rotates_relative_offsets(self):
        import numpy as np
        from study_c_calibrated_symmetry import kinect_legs
        pos,ang = np.zeros((2,22,3)),np.zeros((2,22,3))
        pos[:,0] = [2,4,6]
        pos[:,14],pos[:,18] = [-1,0,0],[1,0,0]
        pos[:,[15,16,19,20],1] = -2
        ang[1,0,2] = 90
        ang[1,14,0] = 90
        xyz = kinect_legs(pos.reshape(2,66),ang.reshape(2,66))
        np.testing.assert_allclose(xyz[0],[[1,4,6],[3,4,6],[1,2,6],[3,2,6],[1,0,6],[3,0,6]])
        np.testing.assert_allclose(xyz[1],[[2,3,6],[2,5,6],[2,3,4],[4,5,6],[2,3,2],[6,5,6]],atol=1e-12)

    def test_hinge_recovers_known_same_sign_depth_and_rejects_unusable_length(self):
        import numpy as np
        from study_c_segment_flexion import hinge_angle
        xy = np.array([[0.,4.],[0.,-4.]])
        self.assertAlmostEqual(hinge_angle(xy,np.array([5.,5.])),np.degrees(np.arccos(-7/25)))
        self.assertAlmostEqual(hinge_angle(xy,np.array([4.,4.])),180)
        self.assertIsNone(hinge_angle(xy,np.array([3.,5.])))
