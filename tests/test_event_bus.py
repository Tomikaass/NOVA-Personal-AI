import tempfile
import unittest
from pathlib import Path
from uuid import uuid4
from unittest.mock import patch

from core.event_bus import EventBus
from core import collaboration_event_log
from core.collaboration_event_log import (
    COLLABORATION_EVENT_BUS,
    append_collaboration_event,
)


class EventBusTests(unittest.TestCase):
    def test_publishes_to_typed_and_wildcard_subscribers(self):
        bus = EventBus()
        received = []
        bus.subscribe("agent.started", received.append)
        bus.subscribe("*", lambda event: received.append(("all", event["event"])))
        result = bus.publish({"event": "agent.started", "agent_key": "researcher"})
        self.assertEqual(result["agent_key"], "researcher")
        self.assertEqual(received[0]["event"], "agent.started")
        self.assertEqual(received[1], ("all", "agent.started"))

    def test_unsubscribe_stops_future_delivery(self):
        bus = EventBus()
        received = []
        unsubscribe = bus.subscribe("x", received.append)
        unsubscribe()
        bus.publish({"event": "x"})
        self.assertEqual(received, [])

    def test_handler_failure_does_not_block_other_handlers(self):
        bus = EventBus()
        received = []
        bus.subscribe("x", lambda event: (_ for _ in ()).throw(RuntimeError("broken")))
        bus.subscribe("x", received.append)
        bus.publish({"event": "x"})
        self.assertEqual(len(received), 1)
        self.assertEqual(bus.handler_errors()[0]["error_type"], "RuntimeError")

    def test_history_is_bounded_and_newest_first(self):
        bus = EventBus(max_history=2)
        for value in range(3):
            bus.publish({"event": "x", "value": value})
        self.assertEqual([x["value"] for x in bus.history()], [2, 1])

    def test_subscribers_cannot_mutate_stored_history(self):
        bus = EventBus()
        bus.subscribe("x", lambda event: event.update({"value": "changed"}))
        bus.publish({"event": "x", "value": "original"})
        self.assertEqual(bus.history()[0]["value"], "original")

    def test_rejects_invalid_or_oversized_events(self):
        bus = EventBus()
        with self.assertRaises(ValueError):
            bus.publish({"value": 1})
        with self.assertRaises(ValueError):
            bus.publish({"event": "x", "payload": "a" * (65 * 1024)})

    def test_sink_failure_is_isolated(self):
        bus = EventBus(sink=lambda event: (_ for _ in ()).throw(OSError("disk")))
        bus.publish({"event": "x"})
        self.assertEqual(bus.history()[0]["event"], "x")
        self.assertEqual(bus.handler_errors()[0]["component"], "sink")

    def test_collaboration_adapter_preserves_custom_log_path(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "events.jsonl"
            append_collaboration_event({"event": "test.completed", "ok": True}, log_path=path)
            self.assertIn('"test.completed"', path.read_text(encoding="utf-8"))

    def test_collaboration_adapter_publishes_and_persists_without_touching_real_log(self):
        event_type = "test.integration." + uuid4().hex
        received = []
        unsubscribe = COLLABORATION_EVENT_BUS.subscribe(event_type, received.append)
        try:
            with tempfile.TemporaryDirectory() as temp:
                test_log = Path(temp) / "events.jsonl"
                with patch.object(collaboration_event_log, "_DEFAULT_LOG", test_log):
                    append_collaboration_event({"event": event_type, "verified": True})
                self.assertIn(event_type, test_log.read_text(encoding="utf-8"))
        finally:
            unsubscribe()
        self.assertEqual(len(received), 1)
        self.assertTrue(received[0]["verified"])
        self.assertEqual(COLLABORATION_EVENT_BUS.history(event_type=event_type)[0]["verified"], True)


if __name__ == "__main__":
    unittest.main()
