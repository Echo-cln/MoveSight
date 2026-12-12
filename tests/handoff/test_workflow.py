"""Regression tests for the public 42-action automatic comparison workflow."""
from copy import deepcopy
from pathlib import Path
import json
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree

from movesight.handoff.catalog import list_actions, load_action
from movesight.handoff.cli import main
from movesight.handoff.fixtures42 import make_trace, occlude_target
from movesight.handoff.report import evidence_svg, report_markdown
from movesight.handoff.sides import OPPOSITE, UNILATERAL
from movesight.handoff.workflow import compare_inputs, detect_trace, manual_trace


def raw(aid, deviation=False):
    return dict(make_trace(aid, deviation=deviation), phases=[])


def twice(aid):
    first, second = raw(aid), raw(aid, True)
    return dict(first, frames=[dict(f, frame_id=i*3+9, t_ms=i*40+15) for i, f in
                               enumerate(first["frames"] + second["frames"])])


def other_side(trace):
    return dict(trace, visible_side="right", working_side="right",
                frames=[dict(f, landmarks=[f["landmarks"][i] for i in OPPOSITE]) for f in trace["frames"]])


class PublicWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.aid = "bodyweight_squat"
        self.action = load_action(self.aid)

    def test_all_42_actions_two_cycles_and_reports(self):
        checks = 0
        for action in list_actions():
            aid = action["action_id"]
            with self.subTest(aid=aid):
                user, ref = twice(aid), raw(aid)
                report, selected, reference = compare_inputs(action, user, ref, auto_phases=True, all_cycles=True)
                self.assertEqual(report["series"]["detected_cycles"], 2)
                self.assertIsNone(report["score"])
                self.assertEqual(user["phases"], [])
                self.assertEqual(selected["selected_cycle"], 1)
                self.assertEqual(reference["selected_cycle"], 1)
                extra, = report["series"]["additional_reports"]
                self.assertEqual(extra["provenance"]["user_stages"]["selected"]["index"], 2)
                self.assertEqual(extra["status"], "compared")
                checks += sum(x["status"] == "observed" for x in extra["extension_findings"])
                for item in (report, extra):
                    self.assertAlmostEqual(sum(d["weighted_deduction_from_100"] for d in item["differences"]),
                                           100-item["provisional_score"], places=4)
                    self.assertIn("专项观察", report_markdown(item))
                    ElementTree.fromstring(evidence_svg(item, selected, reference))
        self.assertEqual(checks, 102)

    def test_select_and_series_are_reproducible(self):
        u, r = twice(self.aid), twice(self.aid)
        single = compare_inputs(self.action, u, r, auto_phases=True, cycle=2, reference_cycle=2)[0]
        series = compare_inputs(self.action, u, r, auto_phases=True, all_cycles=True, reference_cycle=2)[0]
        self.assertEqual(single, series["series"]["additional_reports"][0])
        self.assertEqual(single["provisional_score"], 100)
        self.assertIn("连续动作逐次结果", report_markdown(series))
        self.assertEqual(series["series"]["reference_cycle"], 2)
        for options in ({"cycle": 3}, {"cycle": True}, {"cycle": 0}, {"all_cycles": True, "cycle": 2}):
            with self.assertRaises(ValueError):
                compare_inputs(self.action, u, r, auto_phases=True, **options)

    def test_manual_overrides_detection_without_contamination(self):
        u = raw(self.aid)
        ref = make_trace(self.aid)
        automatic = detect_trace(self.action, u)
        manual = manual_trace(automatic, ref["phases"])
        self.assertNotIn("stage_detection", manual)
        report, _, stored = compare_inputs(self.action, u, manual, auto_phases=True, all_cycles=True)
        self.assertEqual(stored, manual)
        self.assertEqual(report["provenance"]["phase_source"], {"user":"automatic", "reference":"manual"})
        broken = deepcopy(automatic)
        broken["phases"] = []
        with self.assertRaises(ValueError):
            compare_inputs(self.action, broken, manual)
        with self.assertRaises(ValueError):
            compare_inputs(self.action, manual, u, all_cycles=True, auto_phases=True)

    def test_missing_input_does_not_fabricate_overlay_or_score(self):
        u = dict(occlude_target(self.action, make_trace(self.aid)), phases=[])
        report, user, ref = compare_inputs(self.action, u, raw(self.aid), auto_phases=True, all_cycles=True,
                                           allow_provisional=True)
        self.assertEqual(report["series"]["detected_cycles"], 0)
        self.assertIsNone(report["provisional_score"])
        self.assertIsNone(report["score"])
        self.assertIn("MISSING_MOTION_EVIDENCE", report["reason_codes"])
        self.assertIn("未检出完整周期", report_markdown(report))
        self.assertNotIn("<circle", evidence_svg(report, user, ref))

    def test_same_right_side_keeps_angles_and_external_frame_ids(self):
        total = 0
        for a in list_actions():
            if a["camera"].get("required_visible_side") != "left":
                continue
            total += 1
            key = a["action_id"]
            with self.subTest(action=key):
                u, r = raw(key, True), raw(key)
                left = compare_inputs(a, u, r, auto_phases=True)[0]
                ru, rr = other_side(u), other_side(r)
                right = compare_inputs(a, ru, rr, auto_phases=True)[0]
                self.assertTrue(right["provenance"]["right_side_mapping"])
                self.assertEqual(right["provisional_score"], left["provisional_score"])
                self.assertEqual([p["user_start_frame"] for p in left["phases"]],
                                 [p["user_start_frame"] for p in right["phases"]])
                self.assertEqual([e["signed_delta"] for e in right["extension_findings"]],
                                 [e["signed_delta"] for e in left["extension_findings"]])
                self.assertEqual(compare_inputs(a, ru, r, auto_phases=True)[0]["status"], "rejected")
                if key in UNILATERAL:
                    del ru["working_side"]
                    self.assertIn("WORKING_SIDE_MISMATCH", compare_inputs(a, ru, rr, auto_phases=True)[0]["reason_codes"])
        self.assertEqual(total, 26)

    def test_cli_stage_and_compare(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            trace = root / "raw.json"
            trace.write_text(json.dumps(twice(self.aid)), encoding="utf-8")
            output = root / "自动结果.json"
            from contextlib import redirect_stdout
            from io import StringIO
            with redirect_stdout(StringIO()):
                self.assertEqual(main(["stages", "--action", self.aid, "--trace", str(trace), "--cycle", "2",
                                       "--out", str(root / "staged.json")]), 0)
                self.assertEqual(main(["compare", "--action", self.aid, "--user", str(trace), "--reference", str(trace),
                                       "--auto-phases", "--all-cycles", "--allow-provisional", "--out", str(output)]), 0)
            self.assertEqual(json.loads((root / "staged.json").read_text("utf-8"))["selected_cycle"], 2)
            self.assertEqual(json.loads(output.read_text("utf-8"))["score"], 100)
            self.assertIn("原始帧", output.with_suffix(".md").read_text("utf-8"))
            ElementTree.parse(output.with_suffix(".svg"))
