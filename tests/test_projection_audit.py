import unittest
from movesight.coaching.projection_audit import assess_projection


def frames(left_good=True,right_good=True):
    frame=[(float("nan"),float("nan"))]*26
    for joints,good in (((7,8,9,16,18),left_good),((12,13,14,21,23),right_good)):
        points=((1.,1.),(2.,1.),(2.,2.) if good else (3.,1.),(1.,2.),(1.,3.))
        for i,point in zip(joints,points): frame[i]=point
    return [frame.copy() for _ in range(12)]


class ProjectionAuditTests(unittest.TestCase):
    def test_bilateral_agreement_and_original_frame_evidence(self):
        result=assess_projection(frames(),230)
        self.assertEqual(result["verdict"],"pass")
        self.assertEqual(result["sides"]["left"]["checks"]["range"]["first_evidence_frame"],230)

    def test_disagreement_cannot_select_the_more_favorable_side(self):
        result=assess_projection(frames(left_good=True,right_good=False),0)
        self.assertEqual((result["verdict"],result["reason"]),("unknown","SIDE_DISAGREEMENT"))

    def test_missing_joint_does_not_become_valid_geometry(self):
        sample=frames()
        for frame in sample:
            for i in (8,13): frame[i]=(float("nan"),0.)
        self.assertEqual(assess_projection(sample,0)["verdict"],"unknown")

    def test_fewer_than_required_temporal_samples_is_unknown(self):
        self.assertEqual(assess_projection(frames()[:2],0)["verdict"],"unknown")
