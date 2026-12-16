import unittest
from unittest.mock import Mock, patch

from integrations.voicebox.bridge import VoiceboxBridge, VoiceboxError
from integrations.ohmygame.bridge import OhMyGameBridge, OhMyGameError, READ_ONLY_TOOLS
from integrations.sculta.bridge import ScultaBridge


class FakeResponse:
    def __init__(self, payload=None, status=200, headers=None):
        self.payload = payload or {}
        self.status_code = status
        self.headers = headers or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError("HTTP error")

    def json(self):
        return self.payload

    def close(self):
        pass


class VoiceboxBridgeTests(unittest.TestCase):
    def test_only_loopback_url_is_accepted(self):
        with self.assertRaises(ValueError):
            VoiceboxBridge("http://192.168.1.10:17493")
        with self.assertRaises(ValueError):
            VoiceboxBridge("https://127.0.0.1:17493")

    def test_health_uses_local_server_and_reports_available(self):
        session = Mock()
        session.get.return_value = FakeResponse({"status": "ok"})
        bridge = VoiceboxBridge(session=session)
        self.assertTrue(bridge.is_available())
        self.assertFalse(session.trust_env)
        session.get.assert_called_once_with(
            "http://127.0.0.1:17493/health", timeout=4, allow_redirects=False
        )

    def test_profiles_list_response_is_normalized(self):
        session = Mock()
        session.get.return_value = FakeResponse([{"id": "profile-1", "name": "Heart"}])
        result = VoiceboxBridge(session=session).list_profiles()
        self.assertEqual(result["profiles"][0]["name"], "Heart")

    def test_speak_uses_bound_nova_profile_and_kokoro(self):
        session = Mock()
        session.post.return_value = FakeResponse({"id": "gen-123", "status": "generating"})
        bridge = VoiceboxBridge(session=session)
        with patch.object(bridge, "_ensure_kokoro_loaded"), patch.object(bridge, "_wait_for_audio"):
            result = bridge.speak("Hello NOVA")
        self.assertEqual(result["generation_id"], "gen-123")
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["profile"], "Heart")
        self.assertEqual(result["engine"], "kokoro")
        self.assertEqual(session.post.call_args.kwargs["headers"]["X-Voicebox-Client-Id"], "nova")
        self.assertEqual(session.post.call_args.kwargs["json"]["language"], "en")

    def test_lithuanian_is_rejected_so_edge_tts_remains_fallback(self):
        bridge = VoiceboxBridge(session=Mock())
        with self.assertRaisesRegex(VoiceboxError, "Edge TTS"):
            bridge.speak("Labas, NOVA", language="lt")

    def test_wait_for_audio_requires_audio_content_type(self):
        session = Mock()
        session.get.return_value = FakeResponse(
            status=200, headers={"Content-Type": "audio/wav"}
        )
        VoiceboxBridge(session=session)._wait_for_audio("gen-123", timeout=1)
        session.get.assert_called_once()

    def test_speak_rejects_empty_or_oversized_text(self):
        bridge = VoiceboxBridge(session=Mock())
        with self.assertRaises(ValueError):
            bridge.speak("")
        with self.assertRaises(ValueError):
            bridge.speak("x" * 10001)


class ScultaBridgeTests(unittest.TestCase):
    def test_file_import_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "importuoti failų"):
            ScultaBridge().evaluate('part = load("../../private.glb")')

    def test_inspect_explains_session_scope(self):
        from integrations.sculta.bridge import ScultaError
        with self.assertRaisesRegex(ScultaError, "session-local"):
            ScultaBridge().inspect()

    def test_output_name_is_restricted(self):
        with self.assertRaises(ValueError):
            ScultaBridge().evaluate("part = box(1,1,1)", name="../outside")


class OhMyGameBridgeTests(unittest.TestCase):
    def test_read_only_allowlist_contains_only_inspection_tools(self):
        self.assertIn("list_projects", READ_ONLY_TOOLS)
        self.assertIn("canvas_read", READ_ONLY_TOOLS)
        self.assertNotIn("generate_image", READ_ONLY_TOOLS)
        self.assertNotIn("game_use", READ_ONLY_TOOLS)

    def test_mutating_tool_is_rejected_by_read_only_bridge(self):
        with self.assertRaises(OhMyGameError):
            OhMyGameBridge().call_read_only("generate_video")

    def test_open_project_requires_explicit_approval(self):
        with self.assertRaises(PermissionError):
            OhMyGameBridge().open_project("project-123", approved=False)

    def test_open_project_calls_mcp_only_after_approval(self):
        bridge = OhMyGameBridge()
        expected = {"result": {"content": [{"text": "Project selected"}]}}
        with patch.object(bridge, "_server_config", return_value={"enabled": True}), \
             patch.object(bridge, "_ensure_app_running"), \
             patch("integrations.ohmygame.bridge.call_tool", return_value=expected) as call:
            result = bridge.open_project("project-123", approved=True)
        self.assertEqual(result, expected)
        call.assert_called_once_with(
            "ohmygame", "open_project", {"project": "project-123"}, timeout=60
        )


if __name__ == "__main__":
    unittest.main()
