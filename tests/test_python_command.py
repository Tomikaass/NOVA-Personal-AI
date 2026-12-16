import unittest

from core.python_command import extract_python_code_request, is_python_practice_request


class PythonCommandParserTests(unittest.TestCase):
    def test_extracts_inline_code(self):
        matched, code = extract_python_code_request(
            "NOVA, vykdyk Python kodą: print('OK')"
        )
        self.assertTrue(matched)
        self.assertEqual(code, "print('OK')")

    def test_extracts_markdown_python_fence(self):
        matched, code = extract_python_code_request(
            "NOVA, paleisk Python kodą Docker aplinkoje:\n"
            "```python\nvalue = 2 + 2\nassert value == 4\n```"
        )
        self.assertTrue(matched)
        self.assertEqual(code, "value = 2 + 2\nassert value == 4")

    def test_empty_code_is_still_a_matched_command(self):
        matched, code = extract_python_code_request("NOVA, vykdyk Python kodą:")
        self.assertTrue(matched)
        self.assertEqual(code, "")

    def test_accentless_form_is_supported(self):
        self.assertEqual(
            extract_python_code_request("NOVA, vykdyk Python koda: print(123)"),
            (True, "print(123)"),
        )

    def test_bare_form_opens_dialog(self):
        self.assertEqual(
            extract_python_code_request("NOVA, paleisk Python kodą Docker aplinkoje"),
            (True, ""),
        )

    def test_unrelated_message_does_not_match(self):
        self.assertEqual(
            extract_python_code_request("NOVA, išmok Python programavimo"),
            (False, ""),
        )

    def test_does_not_strip_non_python_fence(self):
        raw = "```text\nprint('OK')\n```"
        matched, code = extract_python_code_request("vykdyk python kodą: " + raw)
        self.assertTrue(matched)
        self.assertEqual(code, raw)

    def test_autonomous_practice_command_supports_lithuanian_accents(self):
        self.assertTrue(is_python_practice_request("NOVA, savarankiškai pasitreniruok Python!"))
        self.assertTrue(is_python_practice_request("patikrink mano python zinias"))
        self.assertFalse(is_python_practice_request("NOVA, išmok Python programavimo"))


if __name__ == "__main__":
    unittest.main()
