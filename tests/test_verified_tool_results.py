import sys
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core.verified_tool_results import (
    build_verified_calculator_answer,
    evaluate_arithmetic_expression,
    extract_math_expression,
    format_number_lt,
    normalize_expression,
    parse_calculator_result,
)


class VerifiedToolResultTests(unittest.TestCase):
    def test_extracts_full_expression_from_lithuanian_request(self):
        text = "NOVA, panaudok calculator įrankį ir apskaičiuok 45678 * 93 + 7821. Pateik rezultatą."
        self.assertEqual(extract_math_expression(text), "45678 * 93 + 7821")

    def test_extracts_expression_with_multiplication_symbol(self):
        self.assertEqual(extract_math_expression("Apskaičiuok 125 × 48 + 350"), "125 × 48 + 350")

    def test_normalizes_expression(self):
        self.assertEqual(normalize_expression("45678 × 93 + 7821"), "45678*93+7821")

    def test_safe_expression_evaluator(self):
        self.assertEqual(evaluate_arithmetic_expression("45678 * 93 + 7821"), Decimal("4255875"))

    def test_rejects_unsupported_expression_nodes(self):
        for expression in ("__import__('os')", "2 ** 1000000", "1 / 0"):
            with self.subTest(expression=expression):
                with self.assertRaises(ValueError):
                    evaluate_arithmetic_expression(expression)

    def test_formats_integer_using_lithuanian_grouping(self):
        self.assertEqual(format_number_lt(parse_calculator_result("4255875.0")), "4 255 875")

    def test_formats_decimal_using_comma(self):
        self.assertEqual(format_number_lt(parse_calculator_result("1234.50")), "1 234,5")

    def test_rejects_non_numeric_and_non_finite_results(self):
        for value in ("not-a-number", "NaN", "Infinity"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    parse_calculator_result(value)

    def test_answer_uses_only_verified_result(self):
        answer = build_verified_calculator_answer("45678 * 93 + 7821", "4255875.0")
        self.assertIn("4 255 875", answer)
        self.assertIn("nepriklausomai patikrintas", answer)
        self.assertNotIn("4 255 854", answer)

    def test_rejects_calculator_result_that_disagrees_with_arithmetic(self):
        with self.assertRaises(ValueError):
            build_verified_calculator_answer("45678 * 93 + 7821", "4255854.0")


if __name__ == "__main__":
    unittest.main()
