import copy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT / "scripts"))
from study_c_side_pushups import (
    EVIDENCE, POSES, foreground, load_config, load_poses, locked_inputs, read, side_and_turn, summarize,
)


class FloorPanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.labels, cls.sources = locked_inputs()
        cls.poses = load_poses(POSES, cls.labels, cls.sources)
        cls.cfg = load_config(ROOT / "configs/experimental_trunk_view.json")

    def test_hash_alias_is_not_a_new_person_or_repetition(self):
        aliases = [(k,r) for k,r in self.sources.items() if k != r["representative"]]
        self.assertEqual(len(aliases),1)
        k,r = aliases[0]
        origin = self.sources[r["representative"]]
        self.assertNotEqual(origin["subject"],r["subject"])
        self.assertEqual((origin["person_group"],origin["sha256"]),(r["person_group"],r["sha256"]))
        self.assertNotIn(k,self.poses)

    def test_side_and_turn_do_not_consult_visual_endpoint_or_subtypes(self):
        key = "954fc414"
        clip = self.labels[key]
        rep = clip["reps"][0]
        frames = self.poses[key][rep["first"]:rep["last"]+1]
        alternative = copy.deepcopy(clip)
        alternative["reps"][0].update(bottom=rep["first"]+1, range="pass", trunk="pike")
        self.assertEqual(side_and_turn(frames,clip,self.cfg.rules),side_and_turn(frames,alternative,self.cfg.rules))
        self.assertIsNotNone(side_and_turn(frames,clip,self.cfg.rules)[1])
        self.assertFalse(foreground(frames[0],dict(clip,head_side="right")))

    def test_absent_foreground_cannot_supply_a_turning_phase(self):
        key = "40a87958"
        clip = self.labels[key]
        rep = clip["reps"][0]
        frames = self.poses[key][rep["first"]:rep["last"]+1]
        _,turn,points = side_and_turn(frames,clip,self.cfg.rules)
        self.assertIsNone(turn)
        self.assertFalse(any(points))

    def test_report_keeps_support_variants_and_reference_unknowns_separate(self):
        import json
        rows = [json.loads(l) for l in (EVIDENCE/"floor/repetitions.jsonl").read_text(encoding="utf8").splitlines()]
        primary = [r for r in rows if r["variant"] == "palms_toes_floor"]
        report = read(EVIDENCE/"floor/report.json")
        self.assertEqual(summarize(primary),report["ordinary_floor"])
        self.assertEqual(len(primary)+report["other_support"]["reps"],len(rows))
        for item,kind in (("range","shallow"),("trunk","sag")):
            cell = report["ordinary_floor"][item][kind]
            self.assertGreaterEqual(len(cell["person_groups"]),2)
            self.assertEqual(sum(cell["predictions"].values()),cell["reps"])
            self.assertTrue(report["ordinary_floor"][item]["unknown"]["reps"])
