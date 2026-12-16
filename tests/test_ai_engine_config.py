from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from core.ai_engine import AIEngine, DEFAULT_MODEL


class AIEngineConfigTests(unittest.TestCase):
    def test_openjarvis_model_env_overrides_legacy_default(self):
        with patch.dict(os.environ, {"NOVA_AI_BACKEND": "openjarvis", "NOVA_OPENJARVIS_MODEL": "qwen3.5:2b"}, clear=False):
            engine = AIEngine(default_model=DEFAULT_MODEL)
        self.assertEqual(engine.default_model, "qwen3.5:2b")
        self.assertEqual(engine.openjarvis.default_model, "qwen3.5:2b")

    def test_ollama_default_is_preserved(self):
        with patch.dict(os.environ, {"NOVA_AI_BACKEND": "ollama"}, clear=False):
            os.environ.pop("NOVA_OLLAMA_MODEL", None)
            engine = AIEngine(default_model=DEFAULT_MODEL)
        self.assertEqual(engine.default_model, DEFAULT_MODEL)


if __name__ == "__main__":
    unittest.main()
