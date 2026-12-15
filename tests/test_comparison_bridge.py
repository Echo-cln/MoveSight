"""Exercise the existing 8877 HTTP handler over ephemeral loopback and SQLite."""
import http.client
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from xml.etree import ElementTree

from movesight.application.server import LocalServer
from movesight.application.storage import Store
from movesight.handoff.fixtures42 import make_trace


class ComparisonHTTPTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.open()
        self.addCleanup(self.close)

    def open(self):
        self.store = Store(self.temp.name)
        self.server = LocalServer(("127.0.0.1", 0), self.store, "unused", Path(__file__).parents[1] / "web")
        self.thread = Thread(target=self.server.serve_forever, kwargs={"poll_interval":.01}, daemon=True)
        self.thread.start()
        self.token = self.call("/api/bootstrap")[1]["token"]

    def close(self):
        self.server.shutdown()
        self.thread.join(4)
        self.server.close()
        self.store.close()

    def call(self, path, method="GET", body=None, *, auth=True, headers=None):
        port = self.server.server_port
        client = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        hs = {"Content-Type":"application/json", "Origin":f"http://127.0.0.1:{port}"}
        if auth and method != "GET":
            hs["X-MoveSight-Token"] = self.token
        hs.update(headers or {})
        try:
            client.request(method, path, None if body is None else json.dumps(body).encode(), hs)
            r = client.getresponse()
            content = r.read()
            if "application/json" in r.getheader("Content-Type", ""):
                return r.status, json.loads(content)
            return r.status, content
        finally:
            client.close()

    def request(self, aid="dumbbell_curl"):
        return {"action_id":aid, "user":{"trace":dict(make_trace(aid, deviation=True), phases=[])},
                "reference":{"trace":dict(make_trace(aid), phases=[])}}

    def test_catalog_separate_from_live_and_auth_unchanged(self):
        _, bootstrap = self.call("/api/bootstrap")
        self.assertEqual(bootstrap["supported_exercises"], ["squat", "pushup"])
        _, actions = self.call(bootstrap["comparison"]["catalog"])
        self.assertEqual(len(actions["actions"]), 42)
        self.assertEqual(sum(bool(x["compatibility"]["live_id"]) for x in actions["actions"]), 2)
        _, action = self.call("/api/comparisons/actions/standard_push_up")
        self.assertEqual(action["compatibility"]["live_id"], "pushup")
        self.assertEqual(self.call("/api/comparisons", "POST", {}, auth=False)[0], 403)
        self.assertEqual(self.call("/api/comparisons", "POST", {},
                         headers={"Origin":"https://example.org"})[0], 403)
        self.assertEqual(self.call("/api/sessions/start", "POST",
                         {"plan":[{"exercise":"dumbbell_curl","sets":1,"target":3}]})[0], 400)
        self.assertEqual(self.call("/api/v1/capabilities")[1]["exercise_ids"], ["squat","pushup"])

    def test_persistence_reopen_delete_and_no_approval(self):
        status, value = self.call("/api/comparisons", "POST", self.request())
        self.assertEqual(status, 201)
        r = value["report"]
        self.assertEqual(r["status"], "compared")
        self.assertIsNone(r["score"])
        self.assertFalse(r["post_training"]["affects_live_counts"])
        self.assertTrue(r["extension_findings"])
        self.assertEqual(self.call("/api/sessions")[1], [])
        self.close()
        self.open()
        path = "/api/comparisons/" + value["report_id"]
        self.assertEqual(self.call(path + ".json")[1], r)
        self.assertIn("专项观察", self.call(path + ".md")[1].decode())
        self.assertTrue(ElementTree.fromstring(self.call(path + ".svg")[1]).tag.endswith("svg"))
        self.assertEqual(self.call(path, "DELETE", auth=False)[0], 403)
        self.assertEqual(self.call(path, "DELETE")[0], 200)
        self.assertEqual(self.call(path)[0], 404)
        self.assertEqual(self.call("/api/comparisons")[1]["reports"], [])

    def test_training_run_to_completed_rep_without_new_count_or_credit(self):
        from test_application import Fixture, config
        from movesight.application.runtime import TrainingRun
        self.store.add_upload("fixture", "fixture.mp4", "uploads/fixture.mp4")
        f = Fixture()
        run = TrainingRun(self.store, "unused", config(), source_factory=f.source, pose_factory=f.pose,
                          realtime=False)
        run.start()
        run.thread.join(5)
        path = "/api/sessions/" + run.sid
        before = self.call(path)[1]
        rep, = before["reps"]
        params = self.request("bodyweight_squat")
        params["user"] = {"session_id":run.sid, "set_id":rep["set_id"], "rep_id":rep["rep_id"],
                          "view":"side","visible_side":"left","facing":"left"}
        status, value = self.call("/api/comparisons", "POST", params)
        self.assertEqual(status, 201, str(value.get("error")))
        self.assertEqual(value["report"]["post_training"]["link"]["evidence_source"], "sampled_pose")
        after = self.call(path + "/export")[1]
        self.assertEqual(after["summary"], before["summary"])
        self.assertEqual(after["reps"], before["reps"])
        self.assertEqual(self.call(path + "/comparisons")[1]["reports"], after["reference_comparisons"])
        self.assertEqual(self.call(path, "DELETE")[0], 200)
        self.assertEqual(self.call("/api/comparisons/" + value["report_id"])[0], 404)

    def test_invalid_input_does_not_store_an_analysis(self):
        for item in [{"path":"private.mp4"}, {"upload_id":"missing"},
                     {"trace":{}, "session_id":"not-an-id"}, {"session_id":"1"}, None]:
            params = self.request()
            params["user"] = item
            self.assertEqual(self.call("/api/comparisons", "POST", params)[0], 400)
        self.assertEqual(self.call("/api/comparisons")[1], {"reports":[]})
