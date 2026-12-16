import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core.openjarvis_bridge import OpenJarvisBridge


class FakeResponse:
    status_code = 200

    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


class FakeSession:
    def __init__(self, payload):
        self.payload = payload
        self.trust_env = True

    def get(self, url, **kwargs):
        if "/v1/traces" not in url:
            raise AssertionError(f"Unexpected URL: {url}")
        return FakeResponse(self.payload)


class OpenJarvisTraceTests(unittest.TestCase):
    def _bridge(self, traces):
        return OpenJarvisBridge(
            session=FakeSession({"traces": traces}),
        )

    def test_finds_new_successful_calculator_trace_for_matching_expression(self):
        traces = [
            {
                "id": "new-trace",
                "agent": "orchestrator",
                "query": "Apskaičiuok 45678 * 93 + 7821",
                "steps": [
                    {
                        "step_type": "tool_call",
                        "input": {
                            "tool": "calculator",
                            "arguments": {"expression": "45678 * 93 + 7821"},
                        },
                        "output": {"success": True, "result": "4255875.0"},
                    }
                ],
            }
        ]
        bridge = self._bridge(traces)
        result = bridge.find_calculator_result(
            "45678 * 93 + 7821",
            excluded_trace_ids={"old-trace"},
            attempts=1,
            poll_interval=0,
        )
        self.assertIsNotNone(result)
        self.assertEqual(result["result"], "4255875.0")
        self.assertEqual(result["tool"], "calculator")

    def test_ignores_preexisting_trace(self):
        trace = {
            "id": "old-trace",
            "agent": "orchestrator",
            "query": "Apskaičiuok 45678 * 93 + 7821",
            "steps": [
                {
                    "step_type": "tool_call",
                    "input": {"tool": "calculator", "arguments": {"expression": "45678 * 93 + 7821"}},
                    "output": {"success": True, "result": "4255875.0"},
                }
            ],
        }
        result = self._bridge([trace]).find_calculator_result(
            "45678 * 93 + 7821",
            excluded_trace_ids={"old-trace"},
            attempts=1,
            poll_interval=0,
        )
        self.assertIsNone(result)

    def test_ignores_failed_or_mismatched_tool_call(self):
        trace = {
            "id": "new-trace",
            "agent": "orchestrator",
            "query": "Apskaičiuok 45678 * 93 + 7821",
            "steps": [
                {
                    "step_type": "tool_call",
                    "input": {"tool": "calculator", "arguments": {"expression": "45678 * 93 + 7821"}},
                    "output": {"success": False, "result": None},
                }
            ],
        }
        result = self._bridge([trace]).find_calculator_result(
            "45678 * 93 + 7821",
            excluded_trace_ids=set(),
            attempts=1,
            poll_interval=0,
        )
        self.assertIsNone(result)


if __name__ == "__main__":
    unittest.main()
