from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from core.skill_runtime import (
    get_frontend_design_guidance,
    get_visualize_guidance,
    is_visualize_task,
)
from core.skills_manager import SkillsManager


class ExternalSkillGuidanceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.root = self.base / "skills"
        self.manager = SkillsManager(self.base / "registry.json", self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def add_skill(self, skill_id: str, text: str, *, status: str = "enabled"):
        folder = self.root / skill_id
        folder.mkdir(parents=True)
        (folder / "SKILL.md").write_text(
            f"---\nname: {skill_id}\ndescription: Reviewed reference\n---\n{text}",
            encoding="utf-8",
        )
        self.manager.register({
            "id": skill_id,
            "name": skill_id,
            "description": "Reviewed reference",
            "source": "https://example.com/repo",
            "license": "MIT",
            "category": "test",
            "status": status,
            "installed_path": skill_id,
            "execution_mode": "knowledge_only",
            "requires_confirmation": True,
            "source_verified": True,
            "security_reviewed": True,
        })

    def test_detects_visual_explanation_requests(self):
        self.assertTrue(is_visualize_task("Paaiškink vizualiai kaip veikia turbina"))
        self.assertTrue(is_visualize_task("Sukurk 3D vaizdą ir animaciją"))
        self.assertFalse(is_visualize_task("Parašyk Python API"))

    def test_frontend_design_reference_loads_without_execution(self):
        self.add_skill("frontend-design", "Use clear hierarchy and responsive layout.")
        result = get_frontend_design_guidance(
            "Patobulink NOVA dashboard", manager=self.manager
        )
        self.assertIn("Use clear hierarchy", result)
        self.assertIn("NOVA SAFETY BOUNDARY", result)
        self.assertFalse(any((self.root / "frontend-design").rglob("*.py")))

    def test_visualize_reference_loads_without_execution(self):
        self.add_skill("visualize", "Use model-driven 3D or conceptual scenes.")
        result = get_visualize_guidance(
            "Paaiškink vizualiai kaip veikia turbina", manager=self.manager
        )
        self.assertIn("model-driven 3D", result)
        self.assertIn("NOVA SAFETY BOUNDARY", result)
        self.assertFalse(any((self.root / "visualize").rglob("*.py")))

    def test_catalogued_visualize_skill_is_not_loaded(self):
        self.add_skill("visualize", "Do not load until enabled.", status="catalogued")
        self.assertEqual(
            get_visualize_guidance(
                "Paaiškink vizualiai kaip veikia turbina", manager=self.manager
            ),
            "",
        )


if __name__ == "__main__":
    unittest.main()
