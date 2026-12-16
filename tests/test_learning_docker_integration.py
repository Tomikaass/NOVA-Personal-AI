"""Tests for Docker-backed practical assessments in NOVA's learning engine."""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from _bootstrap import install_missing_core_stubs
install_missing_core_stubs()

from nova_learning import NovaLearningEngine


class LearningDockerIntegrationTests(unittest.TestCase):
    def setUp(self):
        import tempfile

        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.ai_patcher = patch("nova_learning.AIEngine")
        self.coordinator_patcher = patch("nova_learning.NOVAAgentCoordinator")
        self.ai_patcher.start()
        self.coordinator_patcher.start()
        self.addCleanup(self.ai_patcher.stop)
        self.addCleanup(self.coordinator_patcher.stop)
        self.engine = NovaLearningEngine(self.temp_dir.name)
        stamp = "2026-01-01T12:00:00+00:00"
        with self.engine._connect() as db:
            db.execute(
                """
                INSERT INTO learned_skills
                    (topic, capability_summary, prerequisites, practice_plan,
                     status, evidence, created_at, updated_at)
                VALUES (?, ?, ?, ?, 'studied', '', ?, ?)
                """,
                (
                    "Python programming",
                    "Python basics",
                    "Basic computer knowledge",
                    "Complete practical exercises",
                    stamp,
                    stamp,
                ),
            )

    @staticmethod
    def execution(returncode=0, output="OK\n", timed_out=False, output_limited=False):
        return SimpleNamespace(
            returncode=returncode,
            output=output,
            duration_seconds=0.05,
            timed_out=timed_out,
            output_limited=output_limited,
        )

    def call_with_execution(self, source, execution, task="Python praktinė užduotis"):
        runner = SimpleNamespace(
            image="python:3.12-slim",
            run_python=lambda code, stdin_data="": execution,
        )
        with patch("core.code_runner.DockerCodeRunner", return_value=runner):
            return self.engine.run_python_assessment(
                topic="Python programming",
                user_task=task,
                source_code=source,
            )

    def test_test_script_requires_assert(self):
        with self.assertRaisesRegex(ValueError, "assert"):
            self.engine.run_python_assessment(
                "Python programming",
                "Print only",
                "print(123)",
            )

    def test_user_supplied_successful_docker_run_is_saved_as_manual_assessment(self):
        result = self.call_with_execution(
            "value = 2 + 2\nassert value == 4",
            self.execution(),
        )
        self.assertEqual(result["outcome"], "passed")
        self.assertEqual(result["criteria_total"], 1)
        self.assertEqual(result["criteria_passed"], 1)
        rows = self.engine.get_skill_assessment_report("Python programming")
        self.assertEqual(rows[0][2], "manual_practice")
        self.assertEqual(rows[0][5], "passed")
        self.assertEqual(rows[0][7], "user")
        self.assertEqual(result["skill_evaluation"]["passed_trusted_automated_assessments"], 0)

    def test_nonzero_exit_is_failed(self):
        result = self.call_with_execution(
            "value = 2 + 2\nassert value == 5",
            self.execution(returncode=1, output="AssertionError"),
        )
        self.assertEqual(result["outcome"], "failed")
        self.assertEqual(result["criteria_passed"], 0)

    def test_timeout_is_inconclusive(self):
        result = self.call_with_execution(
            "value = 2 + 2\nassert value == 4",
            self.execution(timed_out=True),
        )
        self.assertEqual(result["outcome"], "inconclusive")
        self.assertEqual(result["skill_evaluation"]["status"], "studied")

    def test_same_script_cannot_be_counted_three_times(self):
        source = "value = 2 + 2\nassert value == 4"
        for number in range(3):
            self.call_with_execution(
                source,
                self.execution(),
                task=f"Task label {number}",
            )
        result = self.engine.evaluate_skill("Python programming", min_passed_assessments=3)
        self.assertEqual(result["passed_trusted_automated_assessments"], 0)
        self.assertEqual(result["status"], "studied")

    def test_arbitrary_assert_scripts_do_not_verify_practical_status(self):
        scripts = [
            "value = 2 + 2\nassert value == 4",
            "name = 'NOVA'\nassert name == 'NOVA'",
            "numbers = [1, 2, 3]\nassert sum(numbers) == 6",
        ]
        for index, source in enumerate(scripts, start=1):
            result = self.call_with_execution(
                source,
                self.execution(),
                task=f"Distinct user script {index}",
            )
        self.assertEqual(result["skill_evaluation"]["status"], "studied")
        self.assertEqual(result["skill_evaluation"]["passed_trusted_automated_assessments"], 0)


if __name__ == "__main__":
    unittest.main()
