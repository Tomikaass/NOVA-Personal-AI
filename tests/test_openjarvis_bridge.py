from __future__ import annotations

import unittest

import requests

from core.openjarvis_bridge import OpenJarvisBridge, OpenJarvisError


class FakeResponse:
    def __init__(self, data, status_code=200):
        self._data = data
        self.status_code = status_code

    def json(self):
        return self._data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")


class FakeSession:
    def __init__(self):
        self.trust_env = True
        self.posts = []
        self.get_calls = []

    def get(self, url, **kwargs):
        self.get_calls.append((url, kwargs))
        if url.endswith("/health"):
            return FakeResponse({"status": "ok"})
        if url.endswith("/v1/models"):
            return FakeResponse({"data": [{"id": "gemma3:4b"}, {"id": "qwen3:4b"}]})
        raise AssertionError(url)

    def post(self, url, **kwargs):
        self.posts.append((url, kwargs))
        return FakeResponse({"choices": [{"message": {"content": "Sveiki!"}}]})


class OpenJarvisBridgeTests(unittest.TestCase):
    def test_accepts_loopback_only(self):
        self.assertEqual(OpenJarvisBridge._validate_url("http://127.0.0.1:8000"), "http://127.0.0.1:8000")
        self.assertEqual(OpenJarvisBridge._validate_url("http://localhost:8000/"), "http://localhost:8000")
        self.assertEqual(OpenJarvisBridge._validate_url("http://[::1]:8000"), "http://[::1]:8000")
        with self.assertRaises(ValueError):
            OpenJarvisBridge._validate_url("https://localhost:8000")
        with self.assertRaises(ValueError):
            OpenJarvisBridge._validate_url("http://example.com:8000")
        with self.assertRaises(ValueError):
            OpenJarvisBridge._validate_url("http://localhost:bad")

    def test_health_and_dynamic_model_discovery(self):
        session = FakeSession()
        bridge = OpenJarvisBridge(session=session)
        self.assertFalse(session.trust_env)
        self.assertTrue(bridge.health())
        self.assertEqual(bridge.list_models(), ["gemma3:4b", "qwen3:4b"])
        # The second call uses the short-lived model cache.
        self.assertEqual(bridge.list_models(), ["gemma3:4b", "qwen3:4b"])
        self.assertEqual(len([c for c in session.get_calls if c[0].endswith("/v1/models")]), 1)

    def test_chat_uses_discovered_model_and_openai_payload(self):
        session = FakeSession()
        bridge = OpenJarvisBridge(session=session, default_model="gemma3:4b")
        answer = bridge.chat(
            [{"role": "user", "content": "Labas"}],
            temperature=0.25,
            max_tokens=256,
        )
        self.assertEqual(answer, "Sveiki!")
        url, call = session.posts[0]
        self.assertTrue(url.endswith("/v1/chat/completions"))
        self.assertEqual(call["json"]["model"], "gemma3:4b")
        self.assertEqual(call["json"]["max_tokens"], 256)
        self.assertEqual(call["headers"]["X-OpenJarvis-Respect-Max-Tokens"], "1")
        self.assertFalse(call["allow_redirects"])

    def test_unknown_model_is_rejected_before_chat(self):
        session = FakeSession()
        bridge = OpenJarvisBridge(session=session)
        with self.assertRaisesRegex(OpenJarvisError, "nerastas"):
            bridge.chat([{"role": "user", "content": "Test"}], model="not-installed:99b")
        self.assertEqual(session.posts, [])


if __name__ == "__main__":
    unittest.main()
