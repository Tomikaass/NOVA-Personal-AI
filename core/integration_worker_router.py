"""Approved, bounded dispatch for NOVA's optional integration workers.

Sculta writes require an explicit approval. OhMyGame reads are available by
default; selecting a project requires approval. Cloud/media generation tools
remain disabled in the MCP allowlist. Voicebox is an optional English-only
local TTS engine; Lithuanian speech stays on Edge TTS.
"""
from __future__ import annotations

from typing import Any, Callable

from core.worker_manager import WorkerRuntime


class IntegrationTaskError(RuntimeError):
    pass


class IntegrationWorkerRouter:
    def __init__(self, event_callback: Callable[[dict[str, Any]], None] | None = None):
        if event_callback is None:
            from core.collaboration_event_log import append_collaboration_event
            event_callback = append_collaboration_event
        self.runtime = WorkerRuntime(event_callback=event_callback)

    def voice_status(self) -> dict[str, Any]:
        from integrations.voicebox.bridge import VoiceboxBridge
        bridge = VoiceboxBridge()
        available = bridge.ensure_running()
        result: dict[str, Any] = {
            "available": available,
            "engine": "voicebox",
            "model": VoiceboxBridge.MODEL_LABEL,
            "profile": VoiceboxBridge.DEFAULT_PROFILE,
            "supported_languages": ["en"],
            "fallback": "Edge TTS",
            "lithuanian_supported": False,
        }
        if available:
            result["health"] = bridge.health()
            result["profiles"] = bridge.list_profiles()
            result["models"] = bridge.model_status()
            model = next(
                (item for item in result["models"].get("models", [])
                 if isinstance(item, dict) and item.get("model_name") == bridge.MODEL_NAME),
                {},
            )
            result["model_loaded"] = bool(model.get("loaded"))
            result["model_downloaded"] = bool(model.get("downloaded"))
        else:
            result["reason"] = "Voicebox desktop app or loopback API is unavailable."
        return self.runtime.run("voice_synthesis", lambda: result, task_id="voicebox-health")

    def voice_speak(self, text: str, *, language: str = "en") -> dict[str, Any]:
        from integrations.voicebox.bridge import VoiceboxBridge
        bridge = VoiceboxBridge()
        if not bridge.ensure_running():
            raise RuntimeError("Voicebox programa nepasiekiama; naudok Edge TTS.")
        return self.runtime.run(
            "voice_synthesis",
            bridge.speak,
            text,
            profile=VoiceboxBridge.DEFAULT_PROFILE,
            language=language,
            engine=VoiceboxBridge.DEFAULT_ENGINE,
            task_id="voicebox-speak",
        )

    def voice_test(self) -> dict[str, Any]:
        return self.voice_speak(
            "Hello. NOVA is connected to the local Voicebox speech engine."
        )

    def create_3d(self, code: str, *, approved: bool = False,
                  name: str = "nova-model", size: int = 512,
                  view: str = "iso") -> dict[str, Any]:
        if approved is not True:
            raise PermissionError("Sculta 3D generavimui būtinas aiškus naudotojo patvirtinimas.")
        from integrations.sculta.bridge import ScultaBridge
        return self.runtime.run(
            "3d_modeler", ScultaBridge().evaluate, code, name, size, view,
            task_id=name,
        )

    def create_character_preview(self, *, approved: bool = False) -> dict[str, Any]:
        """Render a read-only baseline preview; never promotes or overwrites the active avatar."""
        if approved is not True:
            raise PermissionError("NOVA Character Studio preview requires explicit user approval.")
        from integrations.character_studio.bridge import CharacterStudioBridge
        bridge = CharacterStudioBridge()
        return self.runtime.run(
            "character_studio", bridge.create_baseline_preview,
            approved=True, task_id="nova-cortana-baseline-preview",
        )

    def ohmygame_tools(self) -> dict[str, Any]:
        from integrations.ohmygame.bridge import OhMyGameBridge
        bridge = OhMyGameBridge()
        return self.runtime.run(
            "game_developer", bridge.list_tools,
            task_id="ohmygame-list-tools",
        )

    def ohmygame_read(self, tool_name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        from integrations.ohmygame.bridge import OhMyGameBridge
        bridge = OhMyGameBridge()
        return self.runtime.run(
            "game_developer", bridge.call_read_only, tool_name, arguments or {},
            task_id=f"ohmygame-{tool_name}",
        )

    def ohmygame_open_project(self, project: str, *, approved: bool = False) -> dict[str, Any]:
        if approved is not True:
            raise PermissionError("OhMyGame projekto pasirinkimui būtinas aiškus naudotojo patvirtinimas.")
        from integrations.ohmygame.bridge import OhMyGameBridge
        bridge = OhMyGameBridge()
        return self.runtime.run(
            "game_developer", bridge.open_project, project, approved=True,
            task_id="ohmygame-open-project",
        )
