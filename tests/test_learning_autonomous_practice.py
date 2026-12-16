import json
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from _bootstrap import install_missing_core_stubs
install_missing_core_stubs()

from nova_learning import NovaLearningEngine
from core.practice_engine import PYTHON_EXERCISES


class LearningAutonomousPracticeTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        ai_patcher = patch("nova_learning.AIEngine")
        coordinator_patcher = patch("nova_learning.NOVAAgentCoordinator")
        ai_patcher.start()
        coordinator_patcher.start()
        self.addCleanup(ai_patcher.stop)
        self.addCleanup(coordinator_patcher.stop)
        self.engine = NovaLearningEngine(self.temp_dir.name)
        stamp = "2026-01-01T12:00:00+00:00"
        with self.engine._connect() as db:
            db.execute(
                """INSERT INTO learned_skills
                   (topic, capability_summary, prerequisites, practice_plan,
                    status, evidence, created_at, updated_at)
                   VALUES (?, ?, ?, ?, 'studied', '', ?, ?)""",
                ("Python programavimo", "Python pagrindai", "", "", stamp, stamp),
            )

    @staticmethod
    def execution(returncode=0, output="PRAĖJO: 4/4 patikrinimai\n", timed_out=False, output_limited=False):
        return SimpleNamespace(
            returncode=returncode,
            output=output,
            duration_seconds=0.08,
            timed_out=timed_out,
            output_limited=output_limited,
            succeeded=returncode == 0 and not timed_out and not output_limited,
        )

    @staticmethod
    def fake_runner(execution):
        return SimpleNamespace(
            image="python:3.12-slim",
            run_python_tests=lambda solution, tests: execution,
        )

    def test_model_does_not_receive_hidden_tests_and_success_is_saved(self):
        answer = "```python\ndef sum_even_numbers(numbers):\n    return sum(number for number in numbers if number % 2 == 0)\n```"
        with patch.object(self.engine, "_ask_model", return_value=answer) as ask, \
             patch("core.code_runner.DockerCodeRunner", return_value=self.fake_runner(self.execution())):
            result = self.engine.practice_python("Python programavimo")

        self.assertIn("Rezultatas: PRAĖJO", result)
        prompt = ask.call_args.args[0]
        self.assertNotIn("candidate([1, 2, 3, 4])", prompt)
        self.assertNotIn("PRAĖJO: 4/4", prompt)
        rows = self.engine.get_skill_assessment_report("Python programavimo")
        self.assertEqual(rows[0][2], "automated_test")
        self.assertEqual(rows[0][5], "passed")
        self.assertEqual(rows[0][7], "trusted_test_runner")
        proof = json.loads(rows[0][6])
        self.assertEqual(proof["exercise_id"], PYTHON_EXERCISES[0].exercise_id)
        self.assertEqual(proof["runner"], "docker_code_runner")

    def test_failed_solution_gets_one_bounded_repair_attempt(self):
        bad = "```python\ndef sum_even_numbers(numbers):\n    return 0\n```"
        good = "```python\ndef sum_even_numbers(numbers):\n    return sum(number for number in numbers if number % 2 == 0)\n```"
        side_effect = [bad, good]
        executions = [self.execution(returncode=1, output="AssertionError"), self.execution()]
        runner = SimpleNamespace(
            image="python:3.12-slim",
            run_python_tests=lambda solution, tests: executions.pop(0),
        )
        with patch.object(self.engine, "_ask_model", side_effect=side_effect) as ask, \
             patch("core.code_runner.DockerCodeRunner", return_value=runner):
            result = self.engine.practice_python("Python programavimo", max_attempts=2)
        self.assertIn("Bandymų skaičius: 2/2", result)
        self.assertIn("Rezultatas: PRAĖJO", result)
        self.assertEqual(ask.call_count, 2)
        self.assertNotIn("assert candidate", ask.call_args.args[0])

    def test_three_different_curated_exercises_verify_limited_status(self):
        solutions = [
            "```python\ndef sum_even_numbers(numbers):\n    return sum(number for number in numbers if number % 2 == 0)\n```",
            "```python\ndef filter_even_numbers(numbers):\n    return [number for number in numbers if number % 2 == 0]\n```",
            "```python\ndef longest_word(words):\n    if not words:\n        return ''\n    longest = words[0]\n    for word in words[1:]:\n        if len(word) > len(longest):\n            longest = word\n    return longest\n```",
        ]
        with patch.object(self.engine, "_ask_model", side_effect=solutions), \
             patch("core.code_runner.DockerCodeRunner", return_value=self.fake_runner(self.execution())):
            for _ in range(3):
                result = self.engine.practice_python("Python programavimo")

        self.assertIn("Gebėjimo būsena: verified", result)
        evaluation = self.engine.evaluate_skill("Python programavimo", min_passed_assessments=3)
        self.assertEqual(evaluation["passed_trusted_automated_assessments"], 3)
        self.assertEqual(evaluation["status"], "verified")
        self.assertIn("visapusiško temos išmanymo garantija", evaluation["note"])

    def test_user_supplied_assert_script_does_not_count_as_trusted_exam(self):
        execution = self.execution()
        runner = SimpleNamespace(image="python:3.12-slim", run_python=lambda source, stdin_data="": execution)
        with patch("core.code_runner.DockerCodeRunner", return_value=runner):
            self.engine.run_python_assessment(
                "Python programavimo", "User supplied smoke test", "assert 2 + 2 == 4"
            )
        evaluation = self.engine.evaluate_skill("Python programavimo", min_passed_assessments=3)
        self.assertEqual(evaluation["passed_trusted_automated_assessments"], 0)
        self.assertEqual(evaluation["status"], "studied")

    def test_rejected_ast_is_inconclusive_because_hidden_tests_never_ran(self):
        invalid = (
            "```python\n"
            "def sum_even_numbers(numbers):\n"
            "    print('debug')\n"
            "    return 0\n"
            "```"
        )
        runner = SimpleNamespace(
            image="python:3.12-slim",
            run_python_tests=lambda solution, tests: self.fail("Docker tests must not run for rejected AST"),
        )
        with patch.object(self.engine, "_ask_model", return_value=invalid), \
             patch("core.code_runner.DockerCodeRunner", return_value=runner):
            result = self.engine.practice_python("Python programavimo", max_attempts=2)

        self.assertIn("Rezultatas: NEAPIBRĖŽTA", result)
        self.assertIn("paslėpti testai NEBUVO vykdyti", result)
        rows = self.engine.get_skill_assessment_report("Python programavimo")
        self.assertEqual(rows[0][5], "inconclusive")
        self.assertEqual(rows[0][7], "nova_practice_engine")

    def test_timeouts_are_inconclusive_and_do_not_count(self):
        execution = self.execution(returncode=-1, output="timeout", timed_out=True)
        with patch.object(
            self.engine, "_ask_model",
            return_value="```python\ndef sum_even_numbers(numbers):\n    return sum(numbers)\n```",
        ), patch("core.code_runner.DockerCodeRunner", return_value=self.fake_runner(execution)):
            result = self.engine.practice_python("Python programavimo", max_attempts=1)
        self.assertIn("Rezultatas: NEAPIBRĖŽTA", result)
        evaluation = self.engine.evaluate_skill("Python programavimo", min_passed_assessments=3)
        self.assertEqual(evaluation["passed_trusted_automated_assessments"], 0)


if __name__ == "__main__":
    unittest.main()
