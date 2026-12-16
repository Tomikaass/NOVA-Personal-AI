import unittest
from unittest.mock import patch

from core.integration_worker_router import IntegrationWorkerRouter


class IntegrationWorkerRouterTests(unittest.TestCase):
    def test_sculta_requires_explicit_approval(self):
        router = IntegrationWorkerRouter(event_callback=lambda event: None)
        with self.assertRaises(PermissionError):
            router.create_3d("cube()", approved=False)

    def test_sculta_runs_through_registered_worker_after_approval(self):
        router = IntegrationWorkerRouter(event_callback=lambda event: None)
        expected = {"ok": True, "geometry_verified": True}
        with patch("integrations.sculta.bridge.ScultaBridge.evaluate", return_value=expected):
            result = router.create_3d("cube()", approved=True)
        self.assertEqual(result, expected)

    def test_character_studio_preview_requires_explicit_approval(self):
        router = IntegrationWorkerRouter(event_callback=lambda event: None)
        with self.assertRaises(PermissionError):
            router.create_character_preview(approved=False)

    def test_character_studio_preview_routes_through_registered_worker(self):
        router = IntegrationWorkerRouter(event_callback=lambda event: None)
        expected = {"ok": True, "active_avatar_modified": False}
        with patch("integrations.character_studio.bridge.CharacterStudioBridge.create_baseline_preview", return_value=expected):
            result = router.create_character_preview(approved=True)
        self.assertEqual(result, expected)

    def test_voicebox_reports_edge_tts_fallback_when_unavailable(self):
        router = IntegrationWorkerRouter(event_callback=lambda event: None)
        with patch("integrations.voicebox.bridge.VoiceboxBridge.ensure_running", return_value=False):
            result = router.voice_status()
        self.assertFalse(result["available"])
        self.assertEqual(result["fallback"], "Edge TTS")
        self.assertFalse(result["lithuanian_supported"])

    def test_voicebox_status_reports_kokoro_model_state(self):
        router = IntegrationWorkerRouter(event_callback=lambda event: None)
        with patch("integrations.voicebox.bridge.VoiceboxBridge.ensure_running", return_value=True), \
             patch("integrations.voicebox.bridge.VoiceboxBridge.health", return_value={"status": "healthy"}), \
             patch("integrations.voicebox.bridge.VoiceboxBridge.list_profiles", return_value={"profiles": [{"name": "Heart"}]}), \
             patch("integrations.voicebox.bridge.VoiceboxBridge.model_status", return_value={"models": [{"model_name": "kokoro", "downloaded": True, "loaded": True}]}):
            result = router.voice_status()
        self.assertTrue(result["available"])
        self.assertTrue(result["model_loaded"])
        self.assertTrue(result["model_downloaded"])

    def test_voicebox_test_uses_registered_worker(self):
        router = IntegrationWorkerRouter(event_callback=lambda event: None)
        expected = {"generation_id": "gen-123", "status": "completed"}
        with patch("integrations.voicebox.bridge.VoiceboxBridge.ensure_running", return_value=True), \
             patch("integrations.voicebox.bridge.VoiceboxBridge.speak", return_value=expected):
            result = router.voice_test()
        self.assertEqual(result, expected)

    def test_ohmygame_is_routed_through_read_only_bridge(self):
        router = IntegrationWorkerRouter(event_callback=lambda event: None)
        expected = {"tools": [{"name": "list_projects"}]}
        with patch("integrations.ohmygame.bridge.OhMyGameBridge.list_tools", return_value=expected):
            result = router.ohmygame_tools()
        self.assertEqual(result, expected)

    def test_ohmygame_mutating_tool_is_rejected_by_bridge(self):
        router = IntegrationWorkerRouter(event_callback=lambda event: None)
        with self.assertRaises(Exception):
            router.ohmygame_read("generate_video", {})

    def test_ohmygame_project_open_requires_explicit_approval(self):
        router = IntegrationWorkerRouter(event_callback=lambda event: None)
        with self.assertRaises(PermissionError):
            router.ohmygame_open_project("project-123", approved=False)

    def test_ohmygame_project_open_routes_after_approval(self):
        router = IntegrationWorkerRouter(event_callback=lambda event: None)
        expected = {"result": {"content": [{"text": "Project selected"}]}}
        with patch("integrations.ohmygame.bridge.OhMyGameBridge.open_project", return_value=expected):
            result = router.ohmygame_open_project("project-123", approved=True)
        self.assertEqual(result, expected)


if __name__ == "__main__":
    unittest.main()
