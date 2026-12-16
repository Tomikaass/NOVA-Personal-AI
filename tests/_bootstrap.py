"""Tiny import stubs for this isolated test bundle only when NOVA Core isn't present."""
import sys
import types


def install_missing_core_stubs():
    try:
        import core.ai_engine  # noqa: F401
    except ModuleNotFoundError:
        module = types.ModuleType("core.ai_engine")

        class AIEngineError(RuntimeError):
            pass

        class AIEngine:
            def __init__(self, *args, **kwargs):
                pass

        module.AIEngine = AIEngine
        module.AIEngineError = AIEngineError
        module.DEFAULT_MODEL = "qwen3:4b-instruct"
        module.OLLAMA_URL = "http://127.0.0.1:11434"
        sys.modules["core.ai_engine"] = module

    try:
        import core.agent_coordinator  # noqa: F401
    except ModuleNotFoundError:
        module = types.ModuleType("core.agent_coordinator")

        class NOVAAgentCoordinator:
            def __init__(self, *args, **kwargs):
                pass

        module.NOVAAgentCoordinator = NOVAAgentCoordinator
        sys.modules["core.agent_coordinator"] = module


install_missing_core_stubs()

[executed on device: Ghost (6245e3ff-aa00-4605-a440-e3e045ffcaa6)]
