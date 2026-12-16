import json
import tempfile
import unittest
from pathlib import Path

from core.skills_manager import SkillsManager


class SkillsManagerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.skills = self.root / "skills"
        self.manager = SkillsManager(self.skills / "registry.json", self.skills)

    def tearDown(self):
        self.tmp.cleanup()

    def record(self, **overrides):
        data = {
            "id": "sample-skill",
            "name": "Sample",
            "description": "A test skill",
            "source": "https://example.com/repo",
            "license": "MIT",
            "category": "test",
            "status": "catalogued",
            "installed_path": None,
            "execution_mode": "knowledge_only",
            "requires_confirmation": True,
            "source_verified": True,
            "security_reviewed": False,
        }
        data.update(overrides)
        return data

    def test_register_and_list(self):
        self.manager.register(self.record())
        self.assertEqual(self.manager.list_skills()[0]["id"], "sample-skill")

    def test_reject_invalid_slug(self):
        with self.assertRaises(ValueError):
            self.manager.register(self.record(id="../bad"))

    def test_reject_unknown_license(self):
        with self.assertRaises(ValueError):
            self.manager.register(self.record(license="unknown"))

    def test_cannot_enable_without_security_review(self):
        self.manager.register(self.record())
        with self.assertRaisesRegex(ValueError, "Security review"):
            self.manager.set_status("sample-skill", "enabled")

    def test_cannot_enable_tool_executing_skill(self):
        self.manager.register(self.record(security_reviewed=True, execution_mode="tool_assisted"))
        with self.assertRaisesRegex(ValueError, "separate permission"):
            self.manager.set_status("sample-skill", "enabled")

    def test_enable_reviewed_knowledge_skill(self):
        self.manager.register(self.record(security_reviewed=True))
        result = self.manager.set_status("sample-skill", "enabled")
        self.assertEqual(result["status"], "enabled")

    def test_audit_rejects_path_traversal(self):
        self.manager.register(self.record(installed_path="../../outside"))
        result = self.manager.audit_skill_dir("sample-skill")
        self.assertFalse(result["ok"])
        self.assertIn("escapes", result["reason"])

    def test_audit_skill_structure_without_execution(self):
        self.manager.register(self.record(installed_path="sample-skill"))
        folder = self.skills / "sample-skill"
        folder.mkdir()
        (folder / "SKILL.md").write_text("---\nname: sample\ndescription: Test skill\n---\nInstructions.", encoding="utf-8")
        result = self.manager.audit_skill_dir("sample-skill")
        self.assertTrue(result["ok"])
        self.assertFalse(result["executed"])


if __name__ == "__main__":
    unittest.main()
