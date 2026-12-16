import unittest
from unittest.mock import patch

from core.code_runner import DockerCodeRunner, DockerRunnerError


class DockerCodeRunnerTests(unittest.TestCase):
    def setUp(self):
        with patch.object(DockerCodeRunner, "_resolve_docker", return_value="docker"):
            self.runner = DockerCodeRunner()

    def test_empty_code_is_rejected(self):
        with self.assertRaises(ValueError):
            self.runner._validate_code("   ", "")

    def test_code_and_stdin_are_length_prefixed(self):
        payload = self.runner._validate_code('print(input())', 'hello\n')
        header, remainder = payload.split(b"\n", 1)
        size = int(header)
        self.assertEqual(remainder[:size], b'print(input())')
        self.assertEqual(remainder[size:], b'hello\n')

    def test_code_size_limit_is_enforced(self):
        with self.assertRaises(ValueError):
            self.runner._validate_code("x" * (128 * 1024 + 1), "")

    def test_command_has_required_isolation_flags(self):
        command = self.runner._build_command("C:\\Temp\\nova.cid")
        joined = " ".join(command)
        for flag in (
            "--network none",
            "--memory 256m",
            "--memory-swap 256m",
            "--cpus 1",
            "--pids-limit 64",
            "--read-only",
            "--cap-drop ALL",
            "no-new-privileges:true",
            "--user 65534:65534",
            "--pull=never",
        ):
            self.assertIn(flag, joined)
        self.assertNotIn("--volume", command)
        self.assertNotIn("-v", command)

    def test_not_succeeded_for_timeout_or_output_limit(self):
        from core.code_runner import ExecutionResult
        self.assertFalse(ExecutionResult(0, "", 1.0, timed_out=True).succeeded)
        self.assertFalse(ExecutionResult(0, "", 1.0, output_limited=True).succeeded)
        self.assertTrue(ExecutionResult(0, "ok", 1.0).succeeded)

    def test_custom_docker_path_must_exist(self):
        with patch("core.code_runner.Path.is_file", return_value=False):
            with self.assertRaises(DockerRunnerError):
                DockerCodeRunner(docker_executable="missing-docker.exe")

    def test_run_python_tests_executes_candidate_and_separate_harness(self):
        import contextlib
        import io
        from core.code_runner import ExecutionResult

        output = io.StringIO()

        def fake_run(source_code, stdin_data=""):
            with contextlib.redirect_stdout(output):
                exec(compile(source_code, "<runner-test>", "exec"), {})
            return ExecutionResult(0, output.getvalue(), 0.01)

        with patch.object(self.runner, "run_python", side_effect=fake_run) as run:
            result = self.runner.run_python_tests(
                "def sum_even_numbers(numbers):\n    return sum(n for n in numbers if n % 2 == 0)",
                "candidate = solution.get('sum_even_numbers')\n"
                "assert callable(candidate)\n"
                "assert candidate([1, 2, 3, 4]) == 6\n"
                "print('PASS')",
            )

        self.assertTrue(result.succeeded)
        self.assertIn("PASS", result.output)
        harness = run.call_args.args[0]
        self.assertIn("_solution_globals", harness)
        self.assertIn("_test_globals", harness)
        self.assertIn("<nova-trusted-tests>", harness)

    def test_run_python_tests_rejects_empty_test_suite(self):
        with self.assertRaises(ValueError):
            self.runner.run_python_tests("def f(): return 1", " ")


if __name__ == "__main__":
    unittest.main()
