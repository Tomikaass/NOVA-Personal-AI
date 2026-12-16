"""Small, deterministic emotion mapping for NOVA's desktop pet.

Expressions are visual states, not claims about the user's real emotions.
"""
from __future__ import annotations

import re
import unicodedata


EMOTION_LABELS: dict[str, str] = {
    "confident": "Pasitikinti",
    "curious": "Smalsi",
    "wink": "Mirkteli",
    "angry": "Nepatenkinta",
    "skeptical": "Skeptiška",
    "focused": "Susikaupusi",
    "happy": "Laiminga",
    "relaxed": "Atsipalaidavusi",
    "neutral": "Neutrali",
    "dizzy": "Sutrikusi",
    "thinking": "Mąstanti",
    "determined": "Ryžtinga",
}

STATE_TO_EMOTION: dict[str, str] = {
    "idle": "neutral",
    "thinking": "thinking",
    "listening": "focused",
    "sleep": "relaxed",
    "surprised": "curious",
    "happy": "happy",
    "error": "dizzy",
    "confused": "skeptical",
    "determined": "determined",
}


def normalize_emotion(value: str | None) -> str:
    """Return a known expression; unknown values safely fall back to neutral."""
    candidate = str(value or "").strip().casefold()
    if candidate in STATE_TO_EMOTION:
        return STATE_TO_EMOTION[candidate]
    return candidate if candidate in EMOTION_LABELS else "neutral"


def emotion_for_state(state: str | None) -> str:
    """Resolve an operational pet state to a visual expression."""
    candidate = str(state or "idle").strip().casefold()
    return normalize_emotion(STATE_TO_EMOTION.get(candidate, candidate))


def infer_response_emotion(text: str) -> str:
    """Use a small phrase allowlist to choose a temporary expression for NOVA's reply."""
    normalized = unicodedata.normalize("NFD", str(text or "").casefold())
    normalized = "".join(ch for ch in normalized if unicodedata.category(ch) != "Mn")
    normalized = re.sub(r"\s+", " ", normalized)

    if any(term in normalized for term in (
        "nepavyko", "klaida", "atsiprasau", "negaliu patvirtinti",
        "neuztenka duomenu", "nezinau", "negalima patvirtinti",
        "failed", "error", "cannot verify",
    )):
        return "dizzy"
    if any(term in normalized for term in (
        "oho", "netiketa", "neitiketina", "wow", "surprising",
    )):
        return "curious"
    if any(term in normalized for term in (
        "puiku", "saunu", "sveikinu", "pavyko", "puikus rezultatas",
        "great job", "well done", "excellent",
    )):
        return "happy"
    if any(term in normalized for term in (
        "galimai", "neaisku", "abejoju", "reikia patikrinti",
        "nepakanka irodymu", "uncertain", "not enough evidence",
    )):
        return "skeptical"
    return "neutral"
