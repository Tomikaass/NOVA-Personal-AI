"""Unit tests for NOVA's local learning and skill-assessment database.

All tests use a temporary SQLite database and mocked AI dependencies.
They never access or modify the user's real nova_knowledge.db.
"""

import tempfile
import unittest
from unittest.mock import patch

from nova_learning import NovaLearningEngine


class NovaLearningTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)

        self.ai_patcher = patch("nova_learning.AIEngine")
        self.coordinator_patcher = patch("nova_learning.NOVAAgentCoordinator")
        self.ai_patcher.start()
        self.coordinator_patcher.start()
        # unittest cleanups run in reverse order: stop patches before removing
        # the temporary directory and its SQLite database.
        self.addCleanup(self.ai_patcher.stop)
        self.addCleanup(self.coordinator_patcher.stop)

        self.engine = NovaLearningEngine(self.temp_dir.name)

    def test_language_guard_rejects_english_report(self):
        english = (
            "Here is a revised profile for AI agent technologies. "
            "The system uses tools and memory to complete tasks. "
            "This report explains the main architecture and practical steps. "
        ) * 5
        self.assertFalse(self.engine._looks_like_lithuanian_report(english))

    def test_language_guard_accepts_lithuanian_report(self):
        lithuanian = (
            "Šiame tyrime apžvelgiamos dirbtinio intelekto agentų sistemos. "
            "Jos naudoja įrankius, atmintį ir planavimą užduotims atlikti. "
            "Šaltiniai pateikia pagrindines architektūros ir saugumo rekomendacijas. "
        ) * 5
        self.assertTrue(self.engine._looks_like_lithuanian_report(lithuanian))

    def test_lithuanian_inflected_ai_agent_topic_maps_to_agent_search(self):
        query = self.engine._english_topic_query("naujausias AI agentų technologijas")
        self.assertIn("AI agents", query)
        self.assertIn("multi-agent", query)

    def test_ai_agent_relevance_rejects_sports_agent_publication(self):
        source = {
            "title": "PROFESIONALIŲ SPORTININKŲ AGENTŲ STATUSAS",
            "text": "Sportininkų agentų teisinis statusas ir sutartiniai santykiai.",
            "type": "scholarly_metadata",
        }
        self.assertFalse(self.engine._is_relevant_ai_agent_source(source))

    def test_ai_agent_relevance_accepts_multi_agent_ai_research(self):
        source = {
            "title": "Mapping Human Anti-collusion Mechanisms to Multi-agent AI Systems",
            "text": "This paper studies multi-agent AI systems and agent collaboration.",
            "type": "research_paper",
        }
        self.assertTrue(self.engine._is_relevant_ai_agent_source(source))

    def test_ai_agent_relevance_accepts_relevant_github_project(self):
        source = {
            "title": "GitHub projektas: example/agent-framework",
            "text": "An orchestration framework for LLM agents, tools and memory.",
            "type": "github",
        }
        self.assertTrue(self.engine._is_relevant_ai_agent_source(source))

    def test_source_quality_rejects_github_repository_with_metadata_only(self):
        source = {
            "title": "GitHub projektas: example/awesome-agents",
            "text": "Aprašymas: A collection of MCP servers. Žvaigždutės: 90000.",
            "type": "github",
        }
        self.assertEqual(self.engine._research_source_quality(source)[0], 0)

    def test_source_quality_prefers_substantive_documentation(self):
        docs = {
            "title": "Official agent documentation",
            "text": "Agent instructions, tools, handoffs and tracing. " * 20,
            "type": "official_docs",
        }
        paper = {
            "title": "Research paper on agents",
            "text": "Multi-agent coordination and communication. " * 20,
            "type": "research_paper",
        }
        self.assertGreater(
            self.engine._research_source_quality(docs)[0],
            self.engine._research_source_quality(paper)[0],
        )

    def test_ai_agent_topic_uses_agent_official_sources_not_generic_ml_docs(self):
        sources = self.engine._official_docs_for_topic("naujausias AI agentų technologijas")
        urls = [item[1] for item in sources]
        self.assertIn("https://developers.openai.com/tracks/building-agents", urls)
        self.assertIn("https://modelcontextprotocol.io/docs/getting-started/intro", urls)
        self.assertNotIn("https://pytorch.org/tutorials/", urls)

    def test_collect_research_context_uses_real_sources_without_llm_generation(self):
        official = [
            ("Official AI agents guide", "https://official.example/agents", "official_docs"),
            ("Agents SDK docs", "https://official.example/sdk", "official_docs"),
            ("MCP docs", "https://official.example/mcp", "official_docs"),
        ]
        github = [{
            "title": "GitHub project: agent orchestration",
            "url": "https://github.com/example/agent-framework",
            "text": "README / projekto aprašas:\n" + ("An LLM agent framework for orchestration, tools and memory. " * 12),
            "type": "github",
            "quality": "GitHub repository metadata and README.",
        }]
        papers = [{
            "title": "Research paper: multi-agent AI",
            "url": "https://papers.example/multi-agent",
            "text": "This paper studies multi-agent AI collaboration and planning. " * 12,
            "type": "research_paper",
            "quality": "Research paper metadata.",
        }]
        with patch.object(self.engine, "_official_docs_for_topic", return_value=official), \
             patch.object(self.engine, "_fetch_page", return_value="This official page explains AI agents and agent orchestration. " * 12), \
             patch.object(self.engine, "_github_sources", return_value=github), \
             patch.object(self.engine, "_web_search_sources", return_value=[]), \
             patch.object(self.engine, "_arxiv_sources", return_value=papers), \
             patch.object(self.engine, "_crossref_sources", return_value=[]), \
             patch.object(self.engine, "_find_sources", return_value=[]), \
             patch("nova_learning.append_collaboration_event"), \
             patch.object(self.engine, "_ask_model", side_effect=AssertionError("collector must not call LLM")):
            context = self.engine.collect_research_context("AI agentų architektūra")

        self.assertIn("[S1]", context)
        self.assertIn("https://official.example/agents", context)
        self.assertIn("https://github.com/example/agent-framework", context)
        with self.engine._connect() as db:
            count = db.execute(
                "SELECT COUNT(*) FROM research_sources WHERE topic = ?",
                ("AI agentų architektūra",),
            ).fetchone()[0]
        self.assertEqual(count, 5)

    def seed_skill(self, status="studied"):
        stamp = "2026-01-01T12:00:00+00:00"
        with self.engine._connect() as db:
            db.execute(
                """
                INSERT INTO learned_skills
                    (topic, capability_summary, prerequisites, practice_plan,
                     status, evidence, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "Python programming",
                    "Python basics profile",
                    "Basic computer knowledge",
                    "Complete practical exercises",
                    status,
                    "",
                    stamp,
                    stamp,
                ),
            )
            db.execute(
                """
                INSERT INTO learned_topics
                    (topic, page_title, source_url, source_text, notes, learned_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    "Python programming",
                    "Python Tutorial",
                    "https://docs.python.org/3/tutorial/",
                    "Python documentation",
                    "Python functions, variables and loops.",
                    stamp,
                ),
            )

    def test_learning_source_collection_publishes_safe_lifecycle_events(self):
        official = [("Official agents guide", "https://official.example/agents", "official_docs")]
        with patch.object(self.engine, "_official_docs_for_topic", return_value=official), \
             patch.object(self.engine, "_fetch_page", return_value="Official AI agent documentation and orchestration guide. " * 12), \
             patch.object(self.engine, "_github_sources", return_value=[]), \
             patch.object(self.engine, "_web_search_sources", return_value=[]), \
             patch.object(self.engine, "_arxiv_sources", return_value=[]), \
             patch.object(self.engine, "_crossref_sources", return_value=[]), \
             patch.object(self.engine, "_find_sources", return_value=[]), \
             patch("nova_learning.append_collaboration_event") as publish:
            result = self.engine.collect_research_context("AI agent architecture")

        self.assertIn("[S1]", result)
        events = [call.args[0] for call in publish.call_args_list]
        self.assertEqual(
            [item["event"] for item in events],
            ["learning.started", "learning.source_collected", "learning.completed"],
        )
        self.assertEqual(events[1]["source_count"], 1)
        self.assertEqual(events[2]["stage"], "source_collection")
        self.assertTrue(all(events[0]["task_id"] == item["task_id"] for item in events))
        self.assertNotIn("source_text", events[1])
        self.assertNotIn("url", events[1])

    def test_learning_source_collection_publishes_failure_event(self):
        with patch.object(self.engine, "_official_docs_for_topic", return_value=[]), \
             patch.object(self.engine, "_github_sources", return_value=[]), \
             patch.object(self.engine, "_web_search_sources", return_value=[]), \
             patch.object(self.engine, "_arxiv_sources", return_value=[]), \
             patch.object(self.engine, "_crossref_sources", return_value=[]), \
             patch.object(self.engine, "_find_sources", return_value=[]), \
             patch("nova_learning.append_collaboration_event") as publish:
            with self.assertRaises(RuntimeError):
                self.engine.collect_research_context("AI agent architecture")

        events = [call.args[0] for call in publish.call_args_list]
        self.assertEqual(
            [item["event"] for item in events],
            ["learning.started", "learning.failed"],
        )
        self.assertEqual(events[-1]["reason"], "no_sources")

    def test_database_schema_is_created(self):
        with self.engine._connect() as db:
            tables = {
                row[0]
                for row in db.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                )
            }

        expected = {
            "learned_topics",
            "learned_skills",
            "learning_quality",
            "skill_applications",
            "research_sources",
            "research_runs",
            "skill_assessments",
        }
        self.assertTrue(expected.issubset(tables))

    def test_extract_python_blocks(self):
        fence = "`" * 3
        notes = f'{fence}python\nprint("Hello NOVA")\n{fence}\n'

        blocks = self.engine._extract_python_blocks(notes)

        self.assertEqual(len(blocks), 1)
        self.assertIn("Hello NOVA", blocks[0])

    def test_valid_python_examples_pass(self):
        fence = "`" * 3
        notes = (
            f"{fence}python\n"
            "def greet():\n"
            '    return "Hello"\n'
            f"{fence}\n"
        )

        checked, passed, failures = self.engine._check_python_examples(notes)

        self.assertEqual(checked, 1)
        self.assertEqual(passed, 1)
        self.assertEqual(failures, [])

    def test_invalid_python_example_is_detected(self):
        fence = "`" * 3
        notes = (
            f"{fence}python\n"
            'if True print("broken")\n'
            f"{fence}\n"
        )

        checked, passed, failures = self.engine._check_python_examples(notes)

        self.assertEqual(checked, 1)
        self.assertEqual(passed, 0)
        self.assertTrue(failures)

    def test_resolve_existing_skill(self):
        self.seed_skill()

        result = self.engine.resolve_skill_topic("Python programming")

        self.assertEqual(result, "Python programming")

    def test_quality_report_returns_saved_records(self):
        stamp = "2026-01-01T12:00:00+00:00"
        with self.engine._connect() as db:
            db.execute(
                """
                INSERT INTO learning_quality
                    (topic, code_blocks_checked, code_blocks_passed,
                     review_note, checked_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    "Python programming",
                    2,
                    2,
                    "Both examples passed.",
                    stamp,
                ),
            )

        result = self.engine.get_quality_report("Python programming")

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0][1], 2)
        self.assertEqual(result[0][2], 2)

    def test_record_skill_assessment_saves_manual_pass(self):
        self.seed_skill()

        assessment_id = self.engine.record_skill_assessment(
            topic="Python programming",
            user_task="Write a function that adds two numbers",
            criteria_total=3,
            criteria_passed=3,
            evidence="User supplied the completed solution and test output.",
        )

        self.assertGreater(assessment_id, 0)
        rows = self.engine.get_skill_assessment_report("Python programming")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][2], "manual_practice")
        self.assertEqual(rows[0][3], 3)
        self.assertEqual(rows[0][4], 3)
        self.assertEqual(rows[0][5], "passed")
        self.assertEqual(rows[0][7], "user")

    def test_record_skill_assessment_marks_partial_result_failed(self):
        self.seed_skill()

        self.engine.record_skill_assessment(
            topic="Python programming",
            user_task="Write a loop",
            criteria_total=3,
            criteria_passed=2,
            evidence="Two of three criteria were met.",
        )

        rows = self.engine.get_skill_assessment_report("Python programming")
        self.assertEqual(rows[0][5], "failed")

    def test_record_skill_assessment_marks_zero_criteria_inconclusive(self):
        self.seed_skill()

        self.engine.record_skill_assessment(
            topic="Python programming",
            user_task="Review an example",
            criteria_total=0,
            criteria_passed=0,
            evidence="No measurable criteria were provided.",
        )

        rows = self.engine.get_skill_assessment_report("Python programming")
        self.assertEqual(rows[0][5], "inconclusive")

    def test_record_skill_assessment_rejects_invalid_counts(self):
        self.seed_skill()

        with self.assertRaises(ValueError):
            self.engine.record_skill_assessment(
                topic="Python programming",
                user_task="Invalid assessment",
                criteria_total=2,
                criteria_passed=3,
                evidence="Invalid count test.",
            )

    def test_manual_assessments_do_not_automatically_verify_skill(self):
        self.seed_skill()

        for task in (
            "Write a function",
            "Use a for loop",
            "Read a text file",
        ):
            self.engine.record_skill_assessment(
                topic="Python programming",
                user_task=task,
                criteria_total=2,
                criteria_passed=2,
                evidence=f"Completed task: {task}",
            )

        result = self.engine.evaluate_skill(
            "Python programming",
            min_passed_assessments=3,
        )

        self.assertEqual(result["status"], "studied")
        self.assertEqual(result["passed_manual_assessments"], 3)
        self.assertEqual(result["passed_trusted_automated_assessments"], 0)
        self.assertFalse(result["verified_now"])

        with self.engine._connect() as db:
            status = db.execute(
                "SELECT status FROM learned_skills WHERE topic = ?",
                ("Python programming",),
            ).fetchone()[0]
        self.assertEqual(status, "studied")

    def test_assessment_report_can_list_all_topics(self):
        self.seed_skill()
        self.engine.record_skill_assessment(
            topic="Python programming",
            user_task="Write a basic function",
            criteria_total=1,
            criteria_passed=1,
            evidence="Function and expected output supplied.",
        )

        rows = self.engine.get_skill_assessment_report()

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][0], "Python programming")


if __name__ == "__main__":
    unittest.main()

[executed on device: Ghost (6245e3ff-aa00-4605-a440-e3e045ffcaa6)]
