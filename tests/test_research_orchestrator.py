import json
import unittest

from core.research_orchestrator import ResearchOrchestrator, ResearchOrchestratorError


PAGE = (
    "Title: Skills - OpenJarvis\n\n"
    "SkillManager: Central coordinator for discovery, resolution, catalog generation, and tool wrapping.\n"
    "SkillTool: Adapter that wraps any skill as a BaseTool so agents can invoke it.\n"
)
URL = "https://open-jarvis.github.io/OpenJarvis/user-guide/skills/"


class FakeBridge:
    def health(self):
        return True


class FakeEngine:
    backend = "openjarvis"

    def __init__(self):
        self.openjarvis = FakeBridge()
        self.chat_calls = []

    def chat(self, messages, options=None, timeout=240, **kwargs):
        self.chat_calls.append(messages)
        return json.dumps(
            {
                "claims": [
                    {
                        "component": "SkillManager",
                        "claim": "SkillManager koordinuoja įgūdžių aptikimą ir įrankių paruošimą.",
                        "evidence_ids": ["E002"],
                        "status": "SUPPORTED",
                    },
                    {
                        "component": "SkillTool",
                        "claim": "SkillTool paverčia įgūdį BaseTool adapteriu.",
                        "evidence_ids": ["E003"],
                        "status": "SUPPORTED",
                    },
                    {
                        "component": "Registry",
                        "claim": "SkillManager registruoja kiekvieną įgūdį globaliame registre.",
                        "evidence_ids": ["E999"],
                        "status": "SUPPORTED",
                    },
                ]
            },
            ensure_ascii=False,
        )


class FakeToolRunner:
    def __init__(self, result=None):
        self.result = result or {
            "ok": True,
            "skill_used": True,
            "skill_error": "",
            "search_method": "research-official-sources SkillTool",
            "selected_url": URL,
            "page_title": "Skills - OpenJarvis",
            "page_text": PAGE,
            "page_is_truncated": False,
        }
        self.calls = []

    def __call__(self, topic, query):
        self.calls.append((topic, query))
        return dict(self.result)


class ResearchOrchestratorTests(unittest.TestCase):
    def test_extract_urls_keeps_exact_public_https_urls_and_deduplicates(self):
        text = (
            f"Source: {URL}\nAgain {URL} "
            "and reject http://localhost/private and https://127.0.0.1/admin"
        )
        self.assertEqual(ResearchOrchestrator._extract_urls(text), [URL])

    def test_openjarvis_skills_query_targets_official_documentation(self):
        self.assertEqual(
            ResearchOrchestrator._build_search_query("OpenJarvis Skills", ""),
            "site:open-jarvis.github.io/OpenJarvis/user-guide/skills/ SkillManager SkillTool",
        )


    def test_search_query_does_not_append_analysis_instructions(self):
        query = ResearchOrchestrator._build_search_query(
            "OpenJarvis Skills",
            "Naudok oficialius pirminius šaltinius. Kiekvieną faktą pagrįsk tiksliomis citatomis.",
        )
        self.assertEqual(
            query,
            "site:open-jarvis.github.io/OpenJarvis/user-guide/skills/ SkillManager SkillTool",
        )

    def test_openjarvis_rejects_unrelated_search_result_domains(self):
        with self.assertRaisesRegex(ResearchOrchestratorError, "patvirtinto OpenJarvis"):
            orchestrator = ResearchOrchestrator(
                engine=FakeEngine(),
                tool_runner=lambda *_: {
                    "ok": True,
                    "selected_url": "https://deepwiki.com/OpenHands/software-agent-sdk/6.1-skills-architecture",
                    "page_text": PAGE,
                },
            )
            orchestrator.run("OpenJarvis Skills")

    def test_evidence_id_validator_inserts_exact_source_text_and_rejects_unknown_id(self):
        analysis = json.dumps(
            {
                "claims": [
                    {
                        "component": "SkillManager",
                        "claim": "SkillManager koordinuoja įgūdžių aptikimą ir įrankių paruošimą.",
                        "evidence_ids": ["E002"],
                        "status": "SUPPORTED",
                    },
                    {
                        "component": "SkillManager",
                        "claim": "Registruoja kiekvieną įgūdį globaliame registre.",
                        "evidence_ids": ["E999"],
                        "status": "SUPPORTED",
                    },
                ]
            },
            ensure_ascii=False,
        )
        claims = ResearchOrchestrator._validate_claims(analysis, PAGE)
        self.assertEqual(claims[0]["status"], "SUPPORTED")
        self.assertEqual(
            claims[0]["evidence"],
            "SkillManager: Central coordinator for discovery, resolution, catalog generation, and tool wrapping.",
        )
        self.assertEqual(claims[1]["status"], "UNSUPPORTED")
        self.assertEqual(claims[1]["evidence"], "")

    def test_evidence_segments_are_stable_and_verbatim(self):
        segments = ResearchOrchestrator._build_evidence_segments(PAGE)
        self.assertEqual([item["id"] for item in segments], ["E001", "E002", "E003"])
        self.assertEqual(segments[1]["text"], "SkillManager: Central coordinator for discovery, resolution, catalog generation, and tool wrapping.")

    def test_legacy_exact_quote_response_remains_supported(self):
        analysis = json.dumps({
            "claims": [{
                "component": "SkillTool",
                "claim": "SkillTool adapts a skill to BaseTool.",
                "exact_evidence": "SkillTool: Adapter that wraps any skill as a BaseTool so agents can invoke it.",
                "status": "SUPPORTED",
            }]
        })
        claims = ResearchOrchestrator._validate_claims(analysis, PAGE)
        self.assertEqual(claims[0]["status"], "SUPPORTED")

    def test_end_to_end_runs_deterministic_tool_runner_and_analyzes_page(self):
        engine = FakeEngine()
        runner = FakeToolRunner()
        report = ResearchOrchestrator(engine=engine, tool_runner=runner).run("OpenJarvis Skills")
        self.assertIn("tiesioginis OpenJarvis ToolExecutor", report)
        self.assertIn("Research Skill: sėkmingai įvykdytas", report)
        self.assertIn(URL, report)
        self.assertIn("SkillManager — SUPPORTED", report)
        self.assertIn("SkillTool — SUPPORTED", report)
        self.assertIn("Registry — UNSUPPORTED", report)
        self.assertEqual(len(runner.calls), 1)
        self.assertEqual(len(engine.chat_calls), 1)  # LLM analysis only; no tool prompting.

    def test_direct_search_fallback_is_reported_honestly(self):
        runner = FakeToolRunner(
            {
                "ok": True,
                "skill_used": False,
                "skill_error": "SkillTool nepavyko",
                "search_method": "tiesioginis web_search atsarginis kelias",
                "selected_url": URL,
                "page_title": "Skills - OpenJarvis",
                "page_text": PAGE,
                "page_is_truncated": False,
            }
        )
        report = ResearchOrchestrator(engine=FakeEngine(), tool_runner=runner).run("OpenJarvis Skills")
        self.assertIn("Research Skill: nepavyko", report)
        self.assertIn("SkillTool nepavyko", report)
        self.assertIn("tiesioginis web_search atsarginis kelias", report)

    def test_runner_error_stops_before_llm_analysis(self):
        engine = FakeEngine()
        runner = FakeToolRunner({"ok": False, "error": "ToolExecutor denied web_search"})
        with self.assertRaisesRegex(ResearchOrchestratorError, "denied web_search"):
            ResearchOrchestrator(engine=engine, tool_runner=runner).run("OpenJarvis Skills")
        self.assertEqual(engine.chat_calls, [])

    def test_runner_stdout_parser_reads_sentinel_after_logs(self):
        raw = "some uv output\n" + ResearchOrchestrator.RUNNER_PREFIX + json.dumps({"ok": True})
        self.assertEqual(ResearchOrchestrator._parse_runner_stdout(raw), {"ok": True})


if __name__ == "__main__":
    unittest.main()
