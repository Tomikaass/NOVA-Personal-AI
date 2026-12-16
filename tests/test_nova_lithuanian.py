import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from nova_lithuanian import LithuanianSpellChecker


class FakeDictionary:
    def lookup(self, word):
        return word in {"sveikas", "pasauli", "taisyklingai", "rašyk"}

    def suggest(self, word):
        if word == "klaidazodis":
            return ["klaidažodis", "klaidingas"]
        if word == "python":
            return ["anthony"]
        return []


class SpellCheckerTests(unittest.TestCase):
    def setUp(self):
        self.checker = object.__new__(LithuanianSpellChecker)
        self.checker.dictionary = FakeDictionary()
        self.checker.error = None

    def test_technical_names_are_not_flagged(self):
        text = "NOVA naudoja OpenJarvis, Ollama, Qwen ir Python. GitHub API veikia."
        self.assertEqual(self.checker.check_text(text), [])

    def test_code_and_urls_are_ignored(self):
        text = "Sveikas pasauli. `python nova.py` https://github.com/example/repo"
        self.assertEqual(self.checker.check_text(text), [])

    def test_possible_misspelling_is_reported_without_rewriting(self):
        text = "klaidazodis"
        issues = self.checker.check_text(text)
        self.assertEqual(issues, [{"word": "klaidazodis", "suggestions": ["klaidažodis", "klaidingas"]}])
        self.assertEqual(text, "klaidazodis")

    def test_protected_name_inflection_is_ignored(self):
        self.assertEqual(self.checker.check_text("Dirbu su Python'u ir OpenJarvis'e."), [])


if __name__ == "__main__":
    unittest.main()
