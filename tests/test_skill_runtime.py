from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from core.skill_runtime import (
    is_diagram_task, is_ui_ux_task, get_diagram_design_guidance,
    get_ui_ux_guidance,
)
from core.skills_manager import SkillsManager


class SkillRuntimeTests(unittest.TestCase):
    def test_detects_ui_tasks(self):
        self.assertTrue(is_ui_ux_task("Patobulink NOVA dashboard"))
        self.assertTrue(is_ui_ux_task("Pagerink vartotojo sąsają"))
        self.assertFalse(is_ui_ux_task("Parašyk Python API"))

    def test_detects_diagram_tasks(self):
        self.assertTrue(is_diagram_task("Sukurk NOVA architektūros diagramą"))
        self.assertTrue(is_diagram_task("Pavaizduok procesą su Mermaid flowchart"))
        self.assertFalse(is_diagram_task("Parašyk Python API"))

    def test_disabled_skill_is_not_executed(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "skills"
            manager = SkillsManager(Path(tmp) / "registry.json", root)
            manager.register({
                "id": "ui-ux-pro-max", "name": "UI UX", "description": "test",
                "source": "local", "license": "MIT", "category": "design",
                "status": "staged", "installed_path": "ui-ux-pro-max",
                "execution_mode": "knowledge_only", "source_verified": True,
                "security_reviewed": True,
            })
            self.assertEqual(get_ui_ux_guidance("dashboard", manager=manager), "")

    def test_diagram_skill_catalogued_is_not_loaded(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "skills"
            manager = SkillsManager(Path(tmp) / "registry.json", root)
            skill = root / "diagram-design"
            (skill / "references").mkdir(parents=True)
            (skill / "SKILL.md").write_text("---\nname: diagram-design\ndescription: test\n---\nRules", encoding="utf-8")
            manager.register({
                "id": "diagram-design", "name": "Diagram Design", "description": "test",
                "source": "local", "license": "MIT", "category": "design",
                "status": "catalogued", "installed_path": "diagram-design",
                "execution_mode": "knowledge_only", "source_verified": True,
                "security_reviewed": False,
            })
            self.assertEqual(get_diagram_design_guidance("diagramą", manager=manager), "")

    def test_enabled_knowledge_skill_loads_docs_without_execution(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "skills"
            manager = SkillsManager(Path(tmp) / "registry.json", root)
            skill = root / "diagram-design"
            (skill / "references").mkdir(parents=True)
            (skill / "SKILL.md").write_text(
                "---\nname: diagram-design\ndescription: test\n---\nDiagram reference rules",
                encoding="utf-8",
            )
            (skill / "references" / "style-guide.md").write_text(
                "NOVA style guide tokens", encoding="utf-8"
            )
            manager.register({
                "id": "diagram-design", "name": "Diagram Design", "description": "test",
                "source": "local", "license": "MIT", "category": "design",
                "status": "enabled", "installed_path": "diagram-design",
                "execution_mode": "knowledge_only", "source_verified": True,
                "security_reviewed": True,
            })
            result = get_diagram_design_guidance("diagramą", manager=manager)
            self.assertIn("Diagram reference rules", result)
            self.assertIn("NOVA style guide tokens", result)
            self.assertFalse(any(skill.rglob("*.py")))


if __name__ == "__main__":
    unittest.main()
