"""Deterministic quality checks for NOVA's final research synthesis.

These checks validate structure and source-reference integrity. They do not prove
that a cited source semantically entails a claim; that requires deeper review.
"""
from __future__ import annotations

import re
from typing import Iterable


_FINDING_RE = re.compile(
    r"(?m)^\s*(?:[-*]\s*)?(?:\*\*)?(\d+)(?:\\?[.)])(?:\*\*)?\s+"
)
_PRINCIPLE_LINE_RE = re.compile(
    r"(?im)^\s*(?:[-*]\s*)?(?:\*\*)?Principas\s*:\s*(?:\*\*)?(.+?)\s*$"
)
_APPLICATION_LINE_RE = re.compile(
    r"(?im)^\s*(?:[-*]\s*)?(?:\*\*)?(?:Pritaikymas\s+NOVA|NOVA\s+pritaikymas)"
    r"\s*:\s*(?:\*\*)?(.+?)\s*$"
)
_APPLICATION_COMPONENTS = (
    "core.", "learning", "memory", "radar", "apex", "dashboard",
    "agent", "orchestrat", "api", "modul", "įrank", "irank",
    "bals", "voice", "duomen", "kodas", "kode", "python",
    "specialist", "diagnost", "integracij",
)


def _contains_any(text: str, terms: Iterable[str]) -> bool:
    folded = text.casefold()
    return any(term in folded for term in terms)



def normalize_missing_application_lines(answer: str) -> str:
    """Promote an explicit NOVA implementation sentence to the required labeled line.

    This is a formatting repair only: it reuses model-authored text and never
    invents a module, implementation, or claim. If no concrete sentence exists,
    the normal quality validator still rejects the answer.
    """
    if not isinstance(answer, str) or not answer.strip():
        return answer

    matches = list(_FINDING_RE.finditer(answer))
    if not matches:
        return answer

    source_heading = re.search(
        r"(?im)^\s*(?:TYRIMO\s+)?(?:\u0160|S)?ALTINIAI\s*$", answer
    )
    content_end = source_heading.start() if source_heading else len(answer)
    edits: list[tuple[int, int, str]] = []

    for index, match in enumerate(matches):
        section_end = matches[index + 1].start() if index + 1 < len(matches) else content_end
        body = answer[match.end():section_end]
        if _APPLICATION_LINE_RE.search(body):
            continue

        lines = list(re.finditer(r"(?m)^.*$", body))
        candidate = None
        for line in lines:
            text = line.group(0).strip()
            if not text or text.startswith(("IRODYMAS:", "ŠALTINIO", "TYRIMO")):
                continue
            if re.match(r"(?i)^\s*(?:Principas|Pritaikymas NOVA)\s*:", text):
                continue
            sentences = re.split(r"(?<=[.!?])\s+", text)
            for sentence in sentences:
                sentence = sentence.strip()
                folded = sentence.casefold()
                if (
                    len(sentence) >= 25
                    and "nova" in folded
                    and _contains_any(sentence, _APPLICATION_COMPONENTS)
                ):
                    candidate = (line, sentence)
                    break
            if candidate:
                break

        if not candidate:
            continue

        line_match, sentence = candidate
        original_line = line_match.group(0)
        # Keep the original text, moving only the selected sentence into a
        # separately labeled line. No wording is generated or paraphrased.
        remainder = original_line.replace(sentence, "", 1).strip()
        replacement = remainder
        if replacement and not replacement.endswith((".", "!", "?")):
            replacement += "."
        labeled = "Pritaikymas NOVA: " + sentence
        absolute_start = match.end() + line_match.start()
        absolute_end = match.end() + line_match.end()
        if replacement:
            new_line = replacement + "\n" + labeled
        else:
            new_line = labeled
        edits.append((absolute_start, absolute_end, new_line))

    for start, end, replacement in sorted(edits, key=lambda item: item[0], reverse=True):
        answer = answer[:start] + replacement + answer[end:]
    return answer

def evaluate_answer(
    answer: str,
    *,
    minimum_findings: int = 0,
    valid_source_ids: set[str] | None = None,
) -> tuple[str, ...]:
    """Return concrete quality issues; an empty tuple means structural checks pass."""
    if not isinstance(answer, str) or not answer.strip():
        return ("atsakymas tuščias",)

    issues: list[str] = []
    matches = list(_FINDING_RE.finditer(answer))
    if minimum_findings and len(matches) < minimum_findings:
        return (f"pateikta tik {len(matches)} iš {minimum_findings} reikalaujamų numeruotų išvadų",)

    if not minimum_findings:
        return ()

    source_heading = re.search(r"(?im)^\s*(?:TYRIMO\s+)?(?:\u0160|S)?ALTINIAI\s*$", answer)
    content_end = source_heading.start() if source_heading else len(answer)
    sections: list[tuple[int, str]] = []
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else content_end
        sections.append((int(match.group(1)), answer[match.end():end].strip()))

    seen_numbers: set[int] = set()
    for number, body in sections:
        if number in seen_numbers:
            issues.append(f"{number}-oji išvada pakartoja numerį")
        seen_numbers.add(number)
        if len(body) < 70:
            issues.append(f"{number}-oji išvada per trumpa")

        principle_matches = list(_PRINCIPLE_LINE_RE.finditer(body))
        principle_text = principle_matches[0].group(1).strip(" *") if principle_matches else ""
        if len(principle_text) < 25:
            issues.append(
                f"{number}-ojoje išvadoje trūksta atskiros, paaiškintos „Principas:“ eilutės"
            )

        application_matches = list(_APPLICATION_LINE_RE.finditer(body))
        application_text = application_matches[0].group(1).strip(" *") if application_matches else ""
        if len(application_text) < 25:
            issues.append(
                f"{number}-ojoje išvadoje trūksta konkrečios „Pritaikymas NOVA:“ eilutės"
            )
        elif not _contains_any(application_text, _APPLICATION_COMPONENTS):
            issues.append(
                f"{number}-ojoje išvadoje pritaikymas neįvardija konkretaus NOVA modulio ar komponento"
            )

        if valid_source_ids is not None:
            cited = set(re.findall(r"\[(S\d+)\]", body))
            if not cited:
                issues.append(f"{number}-oji išvada neturi šaltinio nuorodos")
            elif not cited.issubset(valid_source_ids):
                unknown = ", ".join(sorted(cited - valid_source_ids))
                issues.append(f"{number}-ojoje išvadoje panaudotos nežinomos šaltinių žymos: {unknown}")

    if len(seen_numbers) < minimum_findings:
        issues.append("trūksta unikalių numeruotų išvadų")
    return tuple(issues)
