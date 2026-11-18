from dataclasses import replace
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"scripts"))
from study_c_floor_motion import LEGACY, PROFILE, floor, load_panel
from replay_c_floor_sets import replay_set
from movesight.coaching.registry import definitions


class FloorFollowupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.labels, _, cls.poses = load_panel("transfer")
        cls.old, cls.new = map(floor.load_config, (LEGACY, PROFILE))

    def setup_rep(self, key, index):
        clip = self.labels[key]
        label = clip["reps"][index-1]
        ctx = floor.SetContext(key, "set", 1, "pushup", "manual", "pushup_side_v1",
                               floor.CHECKS, self.new.digest(), "offline")
        _, frames, close = floor.rep_inputs(self.poses[key], clip, label["first"], label["last"], ctx, self.new, index)
        return ctx, frames, close

    def test_conflict_abstains_and_does_not_reverse_true_shallow(self):
        for key, expected in (("e221cf56", "unknown"), ("15aaf44a", "fail")):
            for n in (1,2):
                ctx, frames, close = self.setup_rep(key,n)
                self.assertEqual(floor.evaluate_checks(frames,close,ctx,self.old.rules)[0].verdict, "fail")
                current = floor.evaluate_checks(frames,close,ctx,self.new.rules)[0]
                self.assertEqual(current.verdict, expected)
                if expected == "unknown":
                    self.assertEqual(current.reason_code, "CONFLICTING_SHOULDER_AND_ELBOW_RANGE")
                    metrics = {m.code:m.value for m in current.metrics}
                    for phase in ("descent", "ascent"):
                        self.assertGreaterEqual(metrics[f"shoulder_{phase}_in_arm_lengths"], .5)

    def test_normalization_and_visibility_of_both_edges(self):
        ctx, frames, close = self.setup_rep("e221cf56",1)
        scaled = []
        for p, m in frames:
            meta = replace(p.meta,width=p.meta.width*2,height=p.meta.height*2)
            scaled.append((replace(p,meta=meta),replace(m,meta=meta)))
        self.assertEqual(floor.evaluate_checks(scaled,close,ctx,self.new.rules),
                         floor.evaluate_checks(frames,close,ctx,self.new.rules))
        # A missing return to the top cannot establish two-way shoulder travel.
        unphased = [(p,replace(m,phase="unknown") if m.phase=="rising" else m) for p,m in frames]
        self.assertEqual(floor.evaluate_checks(unphased,close,ctx,self.new.rules)[0].verdict, "fail")

    def test_optional_checks_are_versioned_and_old_config_digest_replays(self):
        old_report = floor.read(ROOT/"docs/C/evidence/v090/caution_transfer/report.json")
        self.assertEqual(self.old.digest(), old_report["caution"]["config_digest"])
        self.assertNotIn("text_once_per_rep", self.old.to_dict()["feedback"])
        self.assertNotIn("pushup_range_conflict_travel_ratio", self.old.to_dict()["rules"])
        item = definitions(self.new)["pushup_range"]
        self.assertEqual((item.check_version,item.threshold_config["pushup_range_conflict_travel_ratio"]), ("1.5.0",.5))
        self.assertEqual(definitions(self.old)["pushup_range"].check_version,"1.4.0")
        with self.assertRaises(ValueError):
            replace(self.new.rules,pushup_range_conflict_travel_ratio=True)
        with self.assertRaises(ValueError):
            replace(self.new.feedback,text_once_per_rep="yes")

    def test_same_frame_close_and_next_start_preserve_cooldown(self):
        key = "e221cf56"
        clip = self.labels[key]
        reps = list(enumerate(clip["reps"],1))
        self.assertEqual(reps[0][1]["last"]+1,reps[1][1]["first"])
        isolated = [r for rep in reps for r in replay_set(key,clip,self.poses[key],[rep],self.old,"displayed")]
        continuous = replay_set(key,clip,self.poses[key],reps,self.old,"displayed")
        self.assertEqual([r["rep"] for r in isolated],[1,2])
        self.assertEqual([r["rep"] for r in continuous],[1])
        self.assertEqual(isolated[1]["t_ms"]-isolated[0]["t_ms"],1467)
        self.assertEqual(replay_set(key,clip,self.poses[key],reps,self.new,"displayed"),[])
