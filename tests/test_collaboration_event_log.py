from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from core.collaboration_event_log import append_collaboration_event


class CollaborationEventLogTests(unittest.TestCase):
    def test_appends_unicode_jsonl_event(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "events.jsonl"
            append_collaboration_event(
                {"event": "collaboration.evaluation.passed", "stage": "initial", "topic": "AI agent? architekt?ra"},
                log_path=path,
            )
            rows = path.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(rows), 1)
            self.assertEqual(json.loads(rows[0])["topic"], "AI agent? architekt?ra")

    def test_appends_multiple_events_as_separate_lines(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "events.jsonl"
            append_collaboration_event({"event": "started"}, log_path=path)
            append_collaboration_event({"event": "completed"}, log_path=path)
            rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
            self.assertEqual([row["event"] for row in rows], ["started", "completed"])


if __name__ == "__main__":
    unittest.main()
