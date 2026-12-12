"""Loopback HTTP contract tests; no native vision runtime or external network."""
from __future__ import annotations

from copy import deepcopy
from http.client import HTTPConnection
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch
from urllib.parse import quote

from movesight.handoff.api import make_server
from movesight.handoff.catalog import load_action


def plank_trace():
    action = load_action("forearm_plank")
    landmarks = [None] * 33
    for index, x, y in ((11, .25, .4), (12, .28, .4), (13, .25, .6),
                        (23, .5, .5), (24, .53, .5), (27, .8, .62)):
        landmarks[index] = {"x": x, "y": y, "visibility": 1.0}
    return {
        "schema_version": "1.0", "action_id": action["action_id"], "variant_id": action["variant_id"],
        "view": "side", "facing": "left", "visible_side": "left", "width": 640, "height": 480,
        "source": {"kind": "synthetic", "path": "test-only-synthetic-plank"},
        "frames": [{"frame_id": i, "t_ms": i * 100, "landmarks": deepcopy(landmarks)} for i in range(9)],
        "phases": [{"id": p["id"], "start_frame": i * 3, "end_frame": i * 3 + 2} for i, p in enumerate(action["phases"])],
    }


class LocalAPITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = TemporaryDirectory(prefix="movesight-api-test-")
        cls.token = "movesight-test-token-long-enough"
        cls.server = make_server(cls.temp.name, port=0, token=cls.token, max_upload_mb=1)
        cls.server.RequestHandlerClass.log_message = lambda self, *args: None
        cls.thread = Thread(target=cls.server.serve_forever, kwargs={"poll_interval": .01}, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=3)
        cls.temp.cleanup()

    def request(self, method, path, *, value=None, raw=None, authorized=True, headers=None):
        body = json.dumps(value, ensure_ascii=False).encode("utf-8") if value is not None else raw
        hs = {"Authorization": "Bearer " + self.token} if authorized else {}
        if value is not None:
            hs["Content-Type"] = "application/json"
        hs.update(headers or {})
        conn = HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        try:
            conn.request(method, path, body=body, headers=hs)
            response = conn.getresponse()
            data = response.read()
            result = json.loads(data) if response.getheader("Content-Type", "").startswith("application/json") else data.decode("utf-8")
            return response.status, result
        finally:
            conn.close()

    def upload(self, name, payload):
        status, result = self.request("POST", "/api/v2/assets?filename=" + quote(name, safe=""), raw=payload)
        self.assertEqual(status, 201)
        return result["asset_id"]

    def test_health_public_catalog_authenticated_and_complete(self):
        status, health = self.request("GET", "/health", authorized=False)
        self.assertEqual(status, 200)
        self.assertEqual(health["teacher_tasks"], [2, 3, 4])
        self.assertEqual(self.request("GET", "/api/v2/actions", authorized=False)[0], 401)
        status, result = self.request("GET", "/api/v2/actions")
        self.assertEqual(status, 200)
        self.assertEqual(len(result["actions"]), 42)
        self.assertEqual(sum(a["capabilities"]["special_check_count"] for a in result["actions"]), 102)
        self.assertEqual(len({a["action_id"] for a in result["actions"]}), 42)

    def test_stages_and_automatic_comparison(self):
        from movesight.handoff.fixtures42 import make_trace
        key = "bodyweight_squat"
        raw = dict(make_trace(key), phases=[])
        body = {"action_id": key, "trace": raw}
        self.assertEqual(self.request("POST", "/api/v2/stages", value=body, authorized=False)[0], 401)
        status, stages = self.request("POST", "/api/v2/stages", value=body)
        self.assertEqual(status, 200)
        self.assertEqual(stages["trace"]["stage_detection"]["cycle_count"], 1)
        params = {"action_id": key, "user_asset_id": stages["trace_asset_id"], "reference": raw,
                  "auto_phases": True, "all_cycles": True}
        status, data = self.request("POST", "/api/v2/compare", value=params)
        self.assertEqual(status, 200)
        report = data["report"]
        self.assertEqual(report["series"]["detected_cycles"], 1)
        self.assertEqual(report["provisional_score"], 100)
        self.assertIsNone(report["score"])
        self.assertEqual(self.request("POST", "/api/v2/compare", value=dict(params, auto_phases="true"))[0], 400)

    def test_browser_origins_and_foreign_hosts_are_rejected(self):
        for headers in ({"Origin": "https://example.invalid"}, {"Origin": "null"}, {"Host": "attacker.invalid"}):
            self.assertEqual(self.request("GET", "/health", headers=headers)[0], 403)

    def test_nonascii_authorization_is_controlled_rejection(self):
        status, result = self.request("GET", "/api/v2/actions", headers={"Authorization": "Bearer caf\u00e9"})
        self.assertEqual(status, 401)
        self.assertEqual(result["error"], "AUTH_REQUIRED")

    def test_path_escape_does_not_open_local_files(self):
        for path in ("/api/v2/assets/../../etc/passwd", "/api/v2/reports/%2e%2e%2fsecret.json",
                     "/api/v2/actions/../../secrets"):
            self.assertIn(self.request("GET", path)[0], (400, 404))
        for name in ("../escape.json", "..\\escape.json", "escape.exe"):
            status, _ = self.request("POST", "/api/v2/assets?filename=" + quote(name, safe=""), raw=b"{}")
            self.assertEqual(status, 400)
        self.assertFalse((Path(self.temp.name) / "escape.json").exists())

    def test_inline_compare_score_gating_and_report_formats(self):
        trace = plank_trace()
        body = {"action_id": "forearm_plank", "user": trace, "reference": trace}
        status, result = self.request("POST", "/api/v2/compare", value=body)
        self.assertEqual(status, 200)
        self.assertEqual(result["report"]["provisional_score"], 100)
        self.assertIsNone(result["report"]["score"])
        rid = result["report_id"]
        for ext in ("json", "md", "svg"):
            status, artifact = self.request("GET", f"/api/v2/reports/{rid}.{ext}")
            self.assertEqual(status, 200)
            self.assertTrue(artifact)
        self.assertEqual(self.request("GET", f"/api/v2/reports/{rid}.json", authorized=False)[0], 401)
        status, opt_in = self.request("POST", "/api/v2/compare", value={**body, "allow_provisional": True})
        self.assertEqual(status, 200)
        self.assertEqual(opt_in["report"]["score"], 100)

    def test_asset_compare_matches_inline_and_ambiguity_rejected(self):
        trace = plank_trace()
        payload = json.dumps(trace).encode()
        uid, rid = self.upload("user.json", payload), self.upload("reference.json", payload)
        body = {"action_id": "forearm_plank", "user_asset_id": uid, "reference_asset_id": rid}
        status, result = self.request("POST", "/api/v2/compare", value=body)
        self.assertEqual(status, 200)
        self.assertEqual(result["report"]["provisional_score"], 100)
        self.assertEqual(self.request("POST", "/api/v2/compare", value={**body, "user": trace})[0], 400)
        metadata_status, metadata = self.request("GET", "/api/v2/assets/" + uid)
        self.assertEqual(metadata_status, 200)
        self.assertNotIn("stored_name", metadata)

    def test_missing_evidence_not_promoted_to_full_score(self):
        reference = plank_trace()
        user = deepcopy(reference)
        user["frames"][4]["landmarks"][23] = None
        status, result = self.request("POST", "/api/v2/compare", value={"action_id": "forearm_plank", "user": user, "reference": reference, "allow_provisional": True})
        self.assertEqual(status, 200)
        self.assertEqual(result["report"]["status"], "insufficient_evidence")
        self.assertIsNone(result["report"]["score"])
        self.assertIsNone(result["report"]["provisional_score"])

    def test_malformed_payload_is_400_and_service_continues(self):
        for raw in (b"{", b"[]", b'{"action_id":"forearm_plank","user":NaN}', b"{}"):
            self.assertEqual(self.request("POST", "/api/v2/compare", raw=raw)[0], 400)
        trace = plank_trace()
        body = {"action_id": "forearm_plank", "user": trace, "reference": trace, "allow_provisional": "false"}
        self.assertEqual(self.request("POST", "/api/v2/compare", value=body)[0], 400)
        self.assertEqual(self.request("GET", "/health")[0], 200)

    def test_native_worker_failure_does_not_kill_http_server_or_keep_lock(self):
        asset = self.upload("worker-test.mp4", b"not-a-real-video; worker-is-mocked")
        body = {"action_id": "forearm_plank", "asset_id": asset, "view": "side", "facing": "left", "visible_side": "left", "max_frames": 9}
        # Simulate native SIGABRT termination (-6). This tests the actual wrapper
        # and HTTP exception/lock path, not human-pose inference accuracy.
        failure = subprocess.CompletedProcess(args=["mock-video-worker"], returncode=-6, stdout="", stderr="native runtime aborted (simulated)")
        with patch("subprocess.run", return_value=failure) as worker:
            status, result = self.request("POST", "/api/v2/extract", value=body)
        self.assertEqual(status, 503)
        self.assertIn("exit -6", result["message"])
        self.assertIn("movesight.handoff.video_worker", worker.call_args.args[0])
        self.assertEqual(self.request("GET", "/health")[0], 200)
        trace = plank_trace()
        status, _ = self.request("POST", "/api/v2/compare", value={"action_id": "forearm_plank", "user": trace, "reference": trace})
        self.assertEqual(status, 200, "processing lock must be released after a worker failure")


if __name__ == "__main__":
    unittest.main()
