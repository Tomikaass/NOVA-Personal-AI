"""Parsing helpers for explicit NOVA-to-Docker Python execution commands."""

from __future__ import annotations

import re


_PYTHON_CODE_PREFIXES = (
    # Colon forms let the code follow the command in the same message.
    "nova, paleisk python kodą docker aplinkoje:",
    "paleisk python kodą docker aplinkoje:",
    "nova, vykdyk python kodą:",
    "vykdyk python kodą:",
    "nova, patikrink mano python kodą:",
    "patikrink mano python kodą:",
    # Common accentless forms, often used when typing quickly.
    "nova, paleisk python koda docker aplinkoje:",
    "paleisk python koda docker aplinkoje:",
    "nova, vykdyk python koda:",
    "vykdyk python koda:",
    "nova, patikrink mano python koda:",
    "patikrink mano python koda:",
    # Bare forms open a multiline input dialog in the NOVA desktop app.
    "nova, paleisk python kodą docker aplinkoje",
    "paleisk python kodą docker aplinkoje",
    "nova, vykdyk python kodą",
    "vykdyk python kodą",
    "nova, patikrink mano python kodą",
    "patikrink mano python kodą",
    "nova, paleisk python koda docker aplinkoje",
    "paleisk python koda docker aplinkoje",
    "nova, vykdyk python koda",
    "vykdyk python koda",
    "nova, patikrink mano python koda",
    "patikrink mano python koda",
)


def extract_python_code_request(message: str) -> tuple[bool, str]:
    """Return (matched, code) for an explicit Python execution command.

    Code may be supplied directly or in one Markdown Python code fence. The
    parser does not execute, rewrite, or otherwise interpret the submitted code.
    """
    if not isinstance(message, str):
        return False, ""

    raw = message.strip()
    folded = raw.casefold()

    for prefix in _PYTHON_CODE_PREFIXES:
        if not folded.startswith(prefix):
            continue

        code = raw[len(prefix):].strip()
        if code.startswith("```"):
            match = re.fullmatch(
                r"```(?:python|py)?[ \t]*\r?\n(.*?)\r?\n```",
                code,
                flags=re.IGNORECASE | re.DOTALL,
            )
            if match:
                code = match.group(1).strip("\r\n")
        return True, code

    return False, ""


def is_python_practice_request(message: str) -> bool:
    """Recognize explicit requests to start NOVA's curated Python practice."""
    if not isinstance(message, str):
        return False
    import unicodedata

    value = unicodedata.normalize("NFKD", message.casefold())
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    value = " ".join(value.replace(",", " ").split()).strip(" .!?")
    if value.startswith("nova "):
        value = value[5:].strip()
    accepted = {
        "savarankiskai pasitreniruok python",
        "atlik python praktikos uzduoti",
        "pradek python praktika",
        "patikrink mano python programavimo zinias",
        "patikrink mano python zinias",
    }
    return value in accepted

[executed on device: Ghost (6245e3ff-aa00-4605-a440-e3e045ffcaa6)]
