"""Lithuanian spelling checker for NOVA, powered by CLARIN-LT Hunspell files.

This module only flags possible spelling issues. It never rewrites user-visible
text. Hunspell checks spelling against a dictionary; it does not perform
contextual grammar, style, or semantic checking.
"""
from __future__ import annotations

import re
from pathlib import Path

try:
    from spylls.hunspell import Dictionary
except ImportError:  # NOVA remains usable if the optional dependency is absent.
    Dictionary = None


_WORD_RE = re.compile(
    r"[A-Za-zĄČĘĖĮŠŲŪŽąčęėįšųūž]+(?:[-'][A-Za-zĄČĘĖĮŠŲŪŽąčęėįšųūž]+)?"
)
_CODE_BLOCK_RE = re.compile(r"```.*?```", re.DOTALL)
_INLINE_CODE_RE = re.compile(r"`[^`]*`")
_URL_RE = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)
_EMAIL_RE = re.compile(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b")
_PATH_RE = re.compile(r"(?:[A-Za-z]:\\|/)[^\s<>\"']+")
_MARKDOWN_LINK_RE = re.compile(r"\[([^\]]+)\]\((?:https?://|www\.)[^)]+\)")
_HTML_TAG_RE = re.compile(r"</?[^>]+>")

# Product names, technologies, programming languages, protocols and identifiers
# commonly used in NOVA conversations. They are ignored by the Lithuanian
# dictionary checker; this does not alter the text sent to the user.
TECHNICAL_TERMS = frozenset({
    "nova", "openjarvis", "jarvis", "ollama", "qwen", "gemma", "llama",
    "python", "github", "pyside", "pyside6", "sqlite", "javascript",
    "typescript", "powershell", "windows", "youtube", "brave", "vscode",
    "vscode", "visualstudio", "code", "api", "ai", "http", "https",
    "json", "xml", "html", "css", "sql", "cpu", "gpu", "ram", "ssd",
    "usb", "url", "uri", "tts", "stt", "edge", "edgetts", "fastapi",
    "uvicorn", "ollama", "hunspell", "clarin", "clarinlt", "spylls",
    "numpy", "pandas", "pytorch", "torch", "tensorflow", "nodejs", "npm",
    "git", "gitlab", "docker", "podman", "react", "nextjs", "threejs",
    "ollama", "qwen2", "qwen3", "qwen2coder", "qwen25coder", "gemma3",
    "llama31", "openai", "edge", "sqlite3", "rest", "httpapi", "localhost",
    "trace", "calculator", "orchestrator", "verified", "tool",
})

# Lithuanian endings accepted when a proper technical name is inflected in a
# sentence (for example, "Python'ą" or "OpenJarvis'e").
_LITHUANIAN_NAME_ENDINGS = frozenset({
    "o", "ui", "u", "ą", "e", "ė", "iu", "iumi", "oje", "us", "ai",
    "ams", "uose", "omis", "ose", "ių", "ams", "ams", "ąjį",
})

# Common abbreviations that should not be reported as spelling mistakes.
_COMMON_ABBREVIATIONS = frozenset({
    "pvz", "t.y", "kt", "pan", "t. y", "t. t", "nr", "min", "maks",
})


class LithuanianSpellChecker:
    """Loads the project's lt_LT Hunspell dictionary and reports candidates."""

    def __init__(self, project_dir: str | Path):
        self.project_dir = Path(project_dir)
        self.dictionary = None
        self.error = None
        if Dictionary is None:
            self.error = "Neįdiegtas pasirenkamas paketas „spylls“."
            return

        prefix = self.project_dir / "resources" / "lithuanian" / "lt_LT"
        aff_path = prefix.with_suffix(".aff")
        dic_path = prefix.with_suffix(".dic")
        if not aff_path.is_file() or not dic_path.is_file():
            self.error = (
                "Nerasti lietuvių kalbos žodyno failai: "
                "resources/lithuanian/lt_LT.aff ir lt_LT.dic."
            )
            return

        try:
            self.dictionary = Dictionary.from_files(str(prefix))
        except Exception as exc:
            self.error = f"Nepavyko įkelti lietuvių kalbos žodyno: {exc}"

    @property
    def available(self) -> bool:
        return self.dictionary is not None

    @staticmethod
    def _clean_text(text: str) -> str:
        """Remove code and machine-formatted content, retaining link labels."""
        text = _CODE_BLOCK_RE.sub(" ", text)
        text = _INLINE_CODE_RE.sub(" ", text)
        text = _MARKDOWN_LINK_RE.sub(r"\1", text)
        text = _URL_RE.sub(" ", text)
        text = _EMAIL_RE.sub(" ", text)
        text = _PATH_RE.sub(" ", text)
        text = _HTML_TAG_RE.sub(" ", text)
        return text

    @staticmethod
    def _is_protected_word(original: str) -> bool:
        word = original.casefold()
        if word in TECHNICAL_TERMS or word in _COMMON_ABBREVIATIONS:
            return True

        # Ignore a technical name followed by a known Lithuanian case ending.
        for root in TECHNICAL_TERMS:
            if word.startswith(root) and word[len(root):] in _LITHUANIAN_NAME_ENDINGS:
                return True

        # Mixed alphanumeric model/version names are identifiers, not prose.
        if any(char.isdigit() for char in word):
            return True

        return False

    def check_text(self, text: str, limit: int = 8, suggestions_per_word: int = 4):
        """Return [{'word': ..., 'suggestions': [...]}, ...]; never changes text."""
        if not self.available or not text or limit <= 0:
            return []

        found = []
        seen = set()
        clean_text = self._clean_text(text)

        for match in _WORD_RE.finditer(clean_text):
            original = match.group(0)
            word = original.casefold()

            # Avoid noise from short tokens, all-caps abbreviations, identifiers,
            # and known technical names such as Python, OpenJarvis and Ollama.
            if (
                len(word) < 3
                or original.isupper()
                or word in seen
                or self._is_protected_word(original)
            ):
                continue
            seen.add(word)

            try:
                if self.dictionary.lookup(word):
                    continue
                candidates = []
                for candidate in self.dictionary.suggest(word):
                    candidate = candidate.casefold()
                    if candidate != word and candidate not in candidates:
                        # Do not offer a technical identifier as a correction
                        # for an ordinary Lithuanian word.
                        if not self._is_protected_word(candidate):
                            candidates.append(candidate)
                    if len(candidates) >= suggestions_per_word:
                        break
            except Exception:
                continue

            if candidates:
                found.append({"word": original, "suggestions": candidates})
                if len(found) >= limit:
                    break

        return found

    @staticmethod
    def format_issues(issues) -> str:
        if not issues:
            return ""
        parts = []
        for issue in issues:
            suggestions = ", ".join(issue["suggestions"]) or "pasiūlymų nėra"
            parts.append(f"{issue['word']} → {suggestions}")
        return "Galimos rašybos klaidos (automatiškai netaisiau): " + "; ".join(parts)
