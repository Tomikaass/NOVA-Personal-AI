import json
import sys
import types
import unittest
from unittest.mock import patch

from core import openjarvis_research_runner as runner


DOC_URL = "https://open-jarvis.github.io/OpenJarvis/user-guide/skills/"
PAGE_TEXT = (
    "Title: Skills - OpenJarvis\n\n"
    "SkillManager: Central coordinator for discovery, resolution, catalog generation, and tool wrapping.\n"
    "SkillTool: Adapter that wraps any skill as a BaseTool so agents can invoke it.\n"
)


class FakeToolCall:
    def __init__(self, id, name, arguments):
        self.id = id
        self.name = name
        self.arguments = arguments


class FakeSpec:
    def __init__(self, name):
        self.name = name


class FakeResult:
    def __init__(self, success, content):
        self.success = success
        self.content = content


class FakeExecutor:
    def __init__(self, skill_success=True, skill_content=None, search_content=None):
        self.skill_success = skill_success
        self.skill_content = skill_content
        self.search_content = search_content
        self.calls = []

    def available_tools(self):
        return [
            FakeSpec("web_search"),
            FakeSpec("browser_navigate"),
            FakeSpec("skill_research-official-sources"),
        ]

    def execute(self, call):
        args = json.loads(call.arguments)
        self.calls.append((call.name, args))
        if call.name == "skill_research-official-sources":
            if self.skill_success:
                content = self.skill_content
                if content is None:
                    content = f"Source: {DOC_URL}\nSummary: OpenJarvis Skills docs"
                return FakeResult(True, content)
            return FakeResult(False, "Skill execution failed")
        if call.name == "web_search":
            content = self.search_content
            if content is None:
                content = f"Source: {DOC_URL}\nSummary: OpenJarvis Skills docs"
            return FakeResult(True, content)
        if call.name == "browser_navigate":
            return FakeResult(True, PAGE_TEXT)
        return FakeResult(False, "Unknown tool")


class FakeSystem:
    def __init__(self, skill_success=True):
        self.tool_executor = FakeExecutor(skill_success=skill_success)
        self.closed = False

    def close(self):
        self.closed = True


class FakeBuilder:
    def __init__(self, system):
        self.system = system
        self.calls = []

    def engine(self, value):
        self.calls.append(("engine", value))
        return self

    def model(self, value):
        self.calls.append(("model", value))
        return self

    def agent(self, value):
        self.calls.append(("agent", value))
        return self

    def tools(self, value):
        self.calls.append(("tools", value))
        return self

    def build(self):
        return self.system


class OpenJarvisResearchRunnerTests(unittest.TestCase):
    def _fake_modules(self, system, builder_out=None):
        openjarvis = types.ModuleType("openjarvis")
        openjarvis.__path__ = []
        system_mod = types.ModuleType("openjarvis.system")
        types_mod = types.ModuleType("openjarvis.core.types")
        types_mod.ToolCall = FakeToolCall
        builder = FakeBuilder(system)
        system_mod.SystemBuilder = lambda: builder
        return {
            "openjarvis": openjarvis,
            "openjarvis.system": system_mod,
            "openjarvis.core": types.ModuleType("openjarvis.core"),
            "openjarvis.core.types": types_mod,
        }, builder

    def test_calls_skill_and_browser_directly_through_tool_executor(self):
        system = FakeSystem(skill_success=True)
        fake_modules, builder = self._fake_modules(system)
        with patch.dict(sys.modules, fake_modules):
            result = runner._run({"topic": "OpenJarvis Skills", "query": "site:open-jarvis.github.io Skills"})

        self.assertTrue(result["ok"])
        self.assertTrue(result["skill_used"])
        self.assertEqual(result["selected_url"], DOC_URL)
        self.assertEqual(
            [name for name, _ in system.tool_executor.calls],
            ["skill_research-official-sources", "browser_navigate"],
        )
        self.assertTrue(system.closed)
        self.assertIn(("agent", "orchestrator"), builder.calls)

    def test_skill_failure_uses_deterministic_web_search_fallback(self):
        system = FakeSystem(skill_success=False)
        fake_modules, _ = self._fake_modules(system)
        with patch.dict(sys.modules, fake_modules):
            result = runner._run({"topic": "OpenJarvis Skills", "query": "site:open-jarvis.github.io Skills"})

        self.assertTrue(result["ok"])
        self.assertFalse(result["skill_used"])
        self.assertIn("Skill execution failed", result["skill_error"])
        self.assertEqual(
            [name for name, _ in system.tool_executor.calls],
            ["skill_research-official-sources", "web_search", "browser_navigate"],
        )
        self.assertTrue(system.closed)


    def test_skill_success_without_usable_url_uses_direct_search_fallback(self):
        system = FakeSystem(skill_success=True)
        system.tool_executor.skill_content = "Skill pipeline succeeded, but no source URL was returned."
        fake_modules, _ = self._fake_modules(system)
        with patch.dict(sys.modules, fake_modules):
            result = runner._run({"topic": "OpenJarvis Skills", "query": "site:open-jarvis.github.io/OpenJarvis/user-guide/skills/ SkillManager SkillTool"})

        self.assertTrue(result["ok"])
        self.assertTrue(result["skill_used"])
        self.assertIn("neturėjo tinkamo šaltinio URL", result["skill_error"])
        self.assertIn("atsarginis kelias", result["search_method"])
        self.assertEqual(result["selected_url"], DOC_URL)
        self.assertEqual(
            [name for name, _ in system.tool_executor.calls],
            ["skill_research-official-sources", "web_search", "browser_navigate"],
        )
        self.assertTrue(system.closed)

    def test_skill_unrelated_domain_uses_direct_search_fallback(self):
        system = FakeSystem(skill_success=True)
        system.tool_executor.skill_content = (
            "Source: https://deepwiki.com/OpenHands/software-agent-sdk/6.1-skills-architecture"
        )
        fake_modules, _ = self._fake_modules(system)
        with patch.dict(sys.modules, fake_modules):
            result = runner._run({"topic": "OpenJarvis Skills", "query": "site:open-jarvis.github.io/OpenJarvis/user-guide/skills/ SkillManager SkillTool"})

        self.assertTrue(result["ok"])
        self.assertTrue(result["skill_used"])
        self.assertEqual(result["selected_url"], DOC_URL)
        self.assertIn("atsarginis kelias", result["search_method"])
        self.assertEqual(
            [name for name, _ in system.tool_executor.calls],
            ["skill_research-official-sources", "web_search", "browser_navigate"],
        )
        self.assertTrue(system.closed)

    def test_rejects_unrelated_domain_from_skill_and_uses_search_fallback(self):
        system = FakeSystem(skill_success=True)
        original = system.tool_executor.execute

        def altered(call):
            if call.name == "skill_research-official-sources":
                return FakeResult(True, "Source: https://deepwiki.com/OpenHands/software-agent-sdk/6.1-skills-architecture")
            return original(call)

        system.tool_executor.execute = altered
        fake_modules, _ = self._fake_modules(system)
        with patch.dict(sys.modules, fake_modules):
            result = runner._run({"topic": "OpenJarvis Skills", "query": "skills"})

        self.assertTrue(result["ok"])
        self.assertEqual(result["selected_url"], DOC_URL)
        self.assertIn("atsarginis kelias", result["search_method"])
        self.assertTrue(system.closed)


if __name__ == "__main__":
    unittest.main()
