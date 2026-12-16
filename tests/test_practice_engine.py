import unittest

from core.practice_engine import (
    PYTHON_EXERCISES,
    extract_python_solution,
    next_python_exercise,
    validate_python_solution,
)


class PracticeEngineTests(unittest.TestCase):
    def test_curated_exercises_have_independent_assertion_suites(self):
        self.assertEqual(len(PYTHON_EXERCISES), 3)
        for exercise in PYTHON_EXERCISES:
            with self.subTest(exercise=exercise.exercise_id):
                self.assertGreaterEqual(exercise.criteria_total, 3)
                self.assertNotIn(exercise.test_code, exercise.prompt)

    def test_next_exercise_skips_only_completed_ids(self):
        self.assertEqual(next_python_exercise(set()).exercise_id, PYTHON_EXERCISES[0].exercise_id)
        self.assertEqual(
            next_python_exercise({PYTHON_EXERCISES[0].exercise_id}).exercise_id,
            PYTHON_EXERCISES[1].exercise_id,
        )
        self.assertIsNone(next_python_exercise({item.exercise_id for item in PYTHON_EXERCISES}))

    def test_accepts_simple_expected_function(self):
        source = (
            "def sum_even_numbers(numbers):\n"
            "    total = 0\n"
            "    for number in numbers:\n"
            "        if number % 2 == 0:\n"
            "            total += number\n"
            "    return total\n"
        )
        tree = validate_python_solution(source, "sum_even_numbers")
        self.assertEqual(tree.body[0].name, "sum_even_numbers")

    def test_accepts_function_docstring(self):
        source = (
            "def sum_even_numbers(numbers):\n"
            '    """Grąžina visų lyginių skaičių sumą."""\n'
            "    total = 0\n"
            "    for number in numbers:\n"
            "        if number % 2 == 0:\n"
            "            total += number\n"
            "    return total\n"
        )
        tree = validate_python_solution(source, "sum_even_numbers")
        self.assertEqual(tree.body[0].body[0].value.value, "Grąžina visų lyginių skaičių sumą.")


    def test_accepts_append_to_fresh_local_list(self):
        source = (
            "def filter_even_numbers(numbers):\n"
            "    result = []\n"
            "    for number in numbers:\n"
            "        if number % 2 == 0:\n"
            "            result.append(number)\n"
            "    return result\n"
        )
        tree = validate_python_solution(source, "filter_even_numbers")
        namespace = {}
        exec(compile(tree, "<practice-test>", "exec"), {"__builtins__": {"range": range}}, namespace)
        self.assertEqual(namespace["filter_even_numbers"]([1, 2, 3, 4]), [2, 4])
        self.assertEqual(namespace["filter_even_numbers"]([-2, -1, 0, 3]), [-2, 0])
        self.assertEqual(namespace["filter_even_numbers"]([]), [])

    def test_append_is_rejected_for_input_or_arbitrary_objects(self):
        rejected = [
            "def filter_even_numbers(numbers):\n    numbers.append(1)\n    return numbers",
            "def filter_even_numbers(numbers):\n    result = []\n    other = result\n    other.append(1)\n    return result",
            "def filter_even_numbers(numbers):\n    result = []\n    return result.append(1)",
        ]
        for source in rejected:
            with self.subTest(source=source), self.assertRaises(ValueError):
                validate_python_solution(source, "filter_even_numbers")

    def test_rejects_non_docstring_expression_and_print(self):
        rejected = [
            "def sum_even_numbers(numbers):\n    123\n    return 0",
            "def sum_even_numbers(numbers):\n    print('debug')\n    return 0",
            "def sum_even_numbers(numbers):\n    return 0\n    'vėlyvas docstring'",
        ]
        for source in rejected:
            with self.subTest(source=source), self.assertRaises(ValueError):
                validate_python_solution(source, "sum_even_numbers")

    def test_rejects_imports_and_dynamic_or_attribute_access(self):
        rejected = [
            "import os\ndef sum_even_numbers(numbers):\n    return 0",
            "def sum_even_numbers(numbers):\n    return numbers.__class__",
            "def sum_even_numbers(numbers):\n    return eval('1 + 1')",
            "def wrong_name(numbers):\n    return 0",
            "def sum_even_numbers(numbers):\n    return 0\nprint('extra')",
        ]
        for source in rejected:
            with self.subTest(source=source), self.assertRaises(ValueError):
                validate_python_solution(source, "sum_even_numbers")

    def test_extracts_one_python_fence(self):
        answer = "Sprendimas:\n```python\ndef f(x):\n    return x\n```"
        self.assertEqual(extract_python_solution(answer), "def f(x):\n    return x")

    def test_rejects_multiple_python_fences(self):
        answer = "```python\ndef f(): pass\n```\n```py\ndef g(): pass\n```"
        with self.assertRaisesRegex(ValueError, "daugiau nei vieną"):
            extract_python_solution(answer)

    def test_longest_word_empty_input_failure_has_actionable_message(self):
        exercise = next(item for item in PYTHON_EXERCISES if item.exercise_id == "py_longest_word_v1")
        namespace = {"solution": {"longest_word": lambda words: max(words, key=len) if words else None}}
        with self.assertRaisesRegex(AssertionError, "Tuščiam sąrašui turi grąžinti tuščią eilutę"):
            exec(compile(exercise.test_code, "<nova-trusted-tests>", "exec"), namespace, namespace)

    def test_assertion_messages_do_not_change_criterion_count(self):
        self.assertEqual([item.criteria_total for item in PYTHON_EXERCISES], [4, 4, 4])


if __name__ == "__main__":
    unittest.main()
