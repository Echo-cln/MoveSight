"""Pin the reviewed IDs and prove that catalog links do not extend live training."""
import json
import unittest

from movesight.handoff.catalog import list_actions
from movesight.handoff.compatibility import compatibility


# Independent snapshots of EX and exampleIds. No Git checkout or network at test time.
_DESKTOP_EX = {
    "squat", "pushup", "lunge", "bridge", "deadbug", "calf", "curl", "press",
    "row", "goblet", "deadlift", "barbellSquat",
}
_M08_EXAMPLES = {
    "pushup", "press", "lateralRaise", "row", "curl", "hammerCurl", "wristCurl",
    "wristExtension", "overheadTricepsExtension", "machineShoulderPress",
    "cableTricepsPushdown", "lowCableCurl", "squat", "goblet",
}


class CompatibilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.links = {a["action_id"]: compatibility(a["action_id"]) for a in list_actions()}

    def test_every_comparison_has_fresh_serializable_metadata(self):
        self.assertEqual(len(self.links), 42)
        for action, link in self.links.items():
            with self.subTest(action=action):
                self.assertEqual(json.loads(json.dumps(link, allow_nan=False)), link)
                self.assertTrue(link["notes_zh"])
                copy = compatibility(action)
                copy["live_id"] = "bogus"
                self.assertEqual(compatibility(action), link)

    def test_live_contract_stays_limited_to_two_existing_ids(self):
        from movesight.application.runtime import validate_start

        live = {key: row["live_id"] for key, row in self.links.items() if row["live_id"]}
        self.assertEqual(live, {"bodyweight_squat": "squat", "standard_push_up": "pushup"})
        for key in set(self.links) | _DESKTOP_EX | _M08_EXAMPLES:
            with self.subTest(exercise=key):
                plan = [{"exercise": key, "view": "left_side", "sets": 1, "target": 1}]
                if key in live.values():
                    self.assertEqual(validate_start({"plan": plan})["plan"], plan)
                else:
                    with self.assertRaises(ValueError):
                        validate_start({"plan": plan})

    def test_exact_catalog_keys_and_case(self):
        def keys(field):
            ids = [row[field] for row in self.links.values() if row[field]]
            self.assertEqual(len(ids), len(set(ids)), field)
            return set(ids)

        direct_m08 = keys("m08_id")
        direct_desktop = keys("desktop_id")
        self.assertEqual(direct_m08, _M08_EXAMPLES | {"bridge", "lunge", "deadbug"})
        self.assertEqual({r["m08_id"] for r in self.links.values() if r["m08_example"]}, _M08_EXAMPLES)
        self.assertEqual(direct_desktop, {"pushup", "squat", "goblet", "bridge", "lunge", "deadbug"})
        self.assertEqual(keys("m08_candidate_id"), {"barbellSquat", "deadlift", "calf"})
        self.assertEqual(keys("desktop_candidate_id"), {"row", "curl", "barbellSquat", "deadlift", "calf"})
        self.assertEqual(keys("desktop_conflict_id"), {"press"})
        self.assertEqual(direct_m08 | keys("m08_candidate_id"), _DESKTOP_EX | _M08_EXAMPLES)
        self.assertEqual(direct_desktop | keys("desktop_candidate_id") | keys("desktop_conflict_id"), _DESKTOP_EX)

    def test_ambiguous_or_different_variants_are_never_direct_links(self):
        for action, row in self.links.items():
            with self.subTest(action=action):
                if row["m08_candidate_id"]:
                    self.assertIsNone(row["m08_id"])
                if row["desktop_candidate_id"] or row["desktop_conflict_id"]:
                    self.assertIsNone(row["desktop_id"])
        self.assertEqual(self.links["dumbbell_shoulder_press"]["m08_id"], "press")
        self.assertEqual(self.links["dumbbell_shoulder_press"]["desktop_conflict_id"], "press")
        self.assertEqual(self.links["single_arm_dumbbell_row"]["desktop_candidate_id"], "row")
        for key in ("incline_push_up", "single_leg_calf_raise", "seated_calf_raise",
                    "flat_dumbbell_bench_press", "dumbbell_romanian_deadlift", "seated_cable_row"):
            row = self.links[key]
            self.assertFalse(any(row[f] for f in ("live_id", "m08_id", "desktop_id")))

    def test_no_reverse_or_fuzzy_aliases(self):
        for bad in ("squat", "pushup", "press", "barbellSquat", "深蹲", "BODYWEIGHT_SQUAT",
                    "bodyweight_squat ", "unknown_action", None, 42, [], {}):
            with self.subTest(action=bad), self.assertRaises(ValueError):
                compatibility(bad)
