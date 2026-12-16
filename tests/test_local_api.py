import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from core.local_api import create_server


class LocalAPITests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "logs").mkdir()
        (self.root / "skills").mkdir()
        (self.root / "config").mkdir()
        (self.root / "logs" / "collaboration_events.jsonl").write_text(
            json.dumps({"event": "collaboration.started", "backend": "openjarvis",
                        "model": "qwen3.5:2b", "timestamp": "2026-12-03T09:59:00Z"}) + "\n"
            + json.dumps({"event": "collaboration.agent.completed", "agent_key": "researcher",
                          "agent_name": "Researcher", "timestamp": "2026-12-03T10:00:00Z"}) + "\n"
            + json.dumps({"event": "worker.started", "worker_id": "github_reader",
                          "timestamp": "2026-12-03T10:01:00Z"}) + "\n"
            + json.dumps({"event": "worker.completed", "worker_id": "github_reader",
                          "timestamp": "2026-12-03T10:02:00Z"}) + "\n",
            encoding="utf-8",
        )
        (self.root / "skills" / "registry.json").write_text(
            json.dumps({"skills": [{"id": "sample-skill", "name": "Sample", "status": "enabled",
                                    "execution_mode": "knowledge_only", "requires_confirmation": True,
                                    "license": "MIT", "review_notes": "private detail"}]}),
            encoding="utf-8",
        )
        (self.root / "config" / "nova_radar.json").write_text(
            json.dumps({"enabled": False, "interval_hours": 6, "watchlists": []}),
            encoding="utf-8",
        )
        self.server = create_server("127.0.0.1", 0, self.root)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.temp.cleanup()

    def get_json(self, path):
        with urlopen(self.base + path, timeout=2) as response:
            return response.status, json.loads(response.read().decode("utf-8"))

    def test_health_and_status_are_read_only(self):
        status, body = self.get_json("/health")
        self.assertEqual(status, 200)
        self.assertEqual(body["status"], "ok")
        _, status_body = self.get_json("/api/v1/status")
        self.assertTrue(status_body["read_only"])
        self.assertEqual(status_body["bind"], "127.0.0.1")
        self.assertEqual(status_body["backend"], "openjarvis")
        self.assertEqual(status_body["model"], "qwen3.5:2b")

    def test_events_are_returned_newest_first_and_bounded(self):
        status, body = self.get_json("/api/v1/events?limit=1")
        self.assertEqual(status, 200)
        self.assertEqual(len(body["events"]), 1)
        self.assertEqual(body["events"][0]["event"], "worker.completed")

    def test_agent_state_is_derived_from_event_log(self):
        _, body = self.get_json("/api/v1/agents")
        researcher = next(item for item in body["agents"] if item["id"] == "researcher")
        self.assertEqual(researcher["state"], "completed")

    def test_workers_endpoint_exposes_catalogue_and_runtime_state(self):
        _, body = self.get_json("/api/v1/workers")
        self.assertEqual(len(body["workers"]), 14)
        github = next(item for item in body["workers"] if item["id"] == "github_reader")
        self.assertEqual(github["state"], "completed")
        self.assertIn("README analizė", github["responsibilities"])
        self.assertEqual(github["worker_type"], "deterministic")

    def test_skills_endpoint_does_not_expose_review_notes(self):
        _, body = self.get_json("/api/v1/skills")
        self.assertEqual(body["skills"][0]["id"], "sample-skill")
        self.assertNotIn("review_notes", body["skills"][0])

    def test_learning_and_memory_endpoints_are_safe_when_db_missing(self):
        _, learning = self.get_json("/api/v1/learning")
        _, memory = self.get_json("/api/v1/memory")
        self.assertEqual(learning["counts"]["learned_topics"], 0)
        self.assertFalse(memory["content_exposed"])

    def test_radar_endpoint_reads_config_without_enabling_it(self):
        _, body = self.get_json("/api/v1/radar")
        self.assertFalse(body["config"]["enabled"])

    def test_invalid_event_limit_is_rejected(self):
        with self.assertRaises(HTTPError) as error:
            urlopen(self.base + "/api/v1/events?limit=1000", timeout=2)
        self.assertEqual(error.exception.code, 400)

    def test_unknown_routes_and_write_methods_are_rejected(self):
        with self.assertRaises(HTTPError) as missing:
            urlopen(self.base + "/api/v1/unknown", timeout=2)
        self.assertEqual(missing.exception.code, 404)
        request = Request(self.base + "/api/v1/status", data=b"{}", method="POST")
        with self.assertRaises(HTTPError) as denied:
            urlopen(request, timeout=2)
        self.assertEqual(denied.exception.code, 405)

    def test_server_refuses_non_loopback_bind(self):
        with self.assertRaises(ValueError):
            create_server("0.0.0.0", 8765, self.root)


if __name__ == "__main__":
    unittest.main()
