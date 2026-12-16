"""Deterministic source metadata and exact-quote validation for NOVA research.

This validates retrieved-source records and verbatim evidence spans. It does not
establish that a source is authoritative or that a quoted span entails a claim.
"""
from __future__ import annotations

from dataclasses import dataclass
import ipaddress
import re
from urllib.parse import urlsplit

_SOURCE_HEADER = re.compile(
    r"(?m)^\s*(?:\u2022|[*+-])?\s*\[(S\d+)\]\s*\[([^\]]+)\]\s*(.*?)\s+\u2014\s+(\S+://\S+)\s*$"
)
_FINDING_RE = re.compile(r"(?m)^\s*(?:[-*]\s*)?(?:\*\*)?(\d+)(?:\\?[.)])(?:\*\*)?\s+")
_EVIDENCE_RE = re.compile(
    r"(?im)^\s*(?:IRODYMAS|EVIDENCE)\s*:\s*[\"](.{25,500}?)[\"]\s*\[(S\d+)\]\s*$"
)
_SOURCE_HEADING_RE = re.compile(r"(?im)^\s*(?:TYRIMO\s+)?(?:\u0160|S)?ALTINIAI\s*$")


@dataclass(frozen=True)
class SourceRecord:
    source_id: str
    source_type: str
    title: str
    url: str
    excerpt: str


def _normalize(text: str) -> str:
    return " ".join(str(text).casefold().split())


def parse_source_records(source_context: str) -> tuple[SourceRecord, ...]:
    """Parse the source blocks produced by NovaLearningEngine.collect_research_context."""
    if not isinstance(source_context, str) or not source_context.strip():
        return ()
    headers = list(_SOURCE_HEADER.finditer(source_context))
    records = []
    for index, match in enumerate(headers):
        end = headers[index + 1].start() if index + 1 < len(headers) else len(source_context)
        block = source_context[match.end():end]
        excerpt_match = re.search(r"(?im)^\s*\u0160ALTINIO I\u0160TRAUKA\s*:\s*\n([\s\S]*)$", block)
        excerpt = excerpt_match.group(1).strip() if excerpt_match else ""
        records.append(SourceRecord(
            source_id=match.group(1),
            source_type=match.group(2).strip(),
            title=match.group(3).strip(),
            url=match.group(4).strip().rstrip(".,;"),
            excerpt=excerpt,
        ))
    return tuple(records)


def validate_source_context(source_context: str) -> tuple[str, ...]:
    """Check that source IDs map to usable retrieved records and safe HTTPS URLs."""
    records = parse_source_records(source_context)
    if not records:
        return ("tyrimo kontekste nerasta strukturuotu saltiniu irasu su istraukomis",)
    issues: list[str] = []
    seen_ids: set[str] = set()
    seen_urls: set[str] = set()
    for record in records:
        if record.source_id in seen_ids:
            issues.append(f"{record.source_id}: pasikartojantis saltinio ID")
        seen_ids.add(record.source_id)
        if not record.title or not record.source_type:
            issues.append(f"{record.source_id}: truksta saltinio pavadinimo arba tipo")
        if len(record.excerpt) < 40:
            issues.append(f"{record.source_id}: nera pakankamos saltinio istraukos")
        if record.url in seen_urls:
            issues.append(f"{record.source_id}: dubliuojamas saltinio URL")
        seen_urls.add(record.url)
        try:
            parsed = urlsplit(record.url)
            host = (parsed.hostname or "").casefold().rstrip(".")
            if parsed.scheme != "https" or not host or parsed.username or parsed.password:
                raise ValueError("URL turi buti saugus HTTPS adresas")
            if host in {"localhost", "localhost.localdomain"} or host.endswith((".localhost", ".local", ".internal")):
                raise ValueError("vietinis arba vidinis adresas neleidziamas")
            try:
                address = ipaddress.ip_address(host)
            except ValueError:
                address = None
            if address is not None and not address.is_global:
                raise ValueError("ne viesas IP adresas neleidziamas")
        except ValueError as exc:
            issues.append(f"{record.source_id}: netinkamas saltinio URL ({exc})")
    return tuple(issues)



# This conservative cross-language keyword gate catches citations that are
# verbatim but plainly unrelated to a numbered claim. It is not a semantic
# entailment proof and must never be described as one.
_CONCEPT_STEMS: dict[str, tuple[str, ...]] = {
    "agent": ("agent",),
    "tool": ("tool", "įrank", "irank"),
    "model": ("llm", "model"),
    "instruction": ("instruction", "instrukc"),
    "handoff": ("handoff", "delegav", "perdav", "perduod"),
    "guardrail": ("guardrail", "apsaugos taisykl", "saugumo taisykl"),
    "mcp": ("mcp",),
    "protocol": ("protocol", "protokol"),
    "external": ("external", "išorin", "isorin"),
    "system": ("system", "sistem"),
    "sandbox": ("sandbox", "izoliu", "isolat", "smėliadėž", "smeliadez"),
    "execution": ("execution", "execute", "vykdym"),
    "prompt": ("prompt", "užklausa", "uzklausa"),
    "cache": ("cache", "cach", "keš", "kes"),
    "reasoning": ("reasoning", "samprot", "mąst", "mast"),
    "effort": ("effort", "pastang"),
    "memory": ("memory", "atmint"),
    "trace": ("trac", "telemetry", "žurnal", "zurnal", "steb"),
    "planning": ("planning", "planner", "planav"),
    "retrieval": ("retrieval", "retriev", "paiešk", "paiesk"),
    "browser": ("browser", "naršykl", "narsykl"),
    "data": ("data", "duomen"),
    "security": ("security", "saugum", "leidim"),
}
_SPECIFIC_CONCEPTS = {
    "instruction", "handoff", "guardrail", "mcp", "protocol", "external",
    "sandbox", "execution", "prompt", "cache", "reasoning", "effort",
    "memory", "trace", "planning", "retrieval", "browser", "security",
}


def _concepts(text: str) -> set[str]:
    """Map Lithuanian/English technical words to coarse evidence concepts."""
    tokens = re.findall(r"[\w-]{3,}", str(text).casefold())
    found: set[str] = set()
    for concept, stems in _CONCEPT_STEMS.items():
        if any(stem in token for stem in stems for token in tokens):
            found.add(concept)
    return found


def _quote_relevance(finding: str, quote: str) -> tuple[bool, int, frozenset[str]]:
    """Check that the quote shares distinctive technical concepts with the claim."""
    claim = _concepts(finding)
    evidence = _concepts(quote)
    claim_specific = claim & _SPECIFIC_CONCEPTS
    shared_specific = claim_specific & evidence
    # Require at least one distinctive technical concept to overlap.
    # This rejects plainly unrelated verbatim quotations without falsely
    # rejecting a focused source sentence because the claim also mentions
    # generic mechanism words such as "execution" or a related protocol term.
    required = 1 if claim_specific else 0
    relevant = required > 0 and len(shared_specific) >= required
    return relevant, len(shared_specific), frozenset(shared_specific)


def _quote_for_finding_legacy(finding: str, record: SourceRecord) -> str | None:
    """Select an exact source sentence with the strongest lexical overlap."""
    excerpt = " ".join(record.excerpt.split())
    if len(excerpt) < 25:
        return None
    stop = {
        "the", "and", "for", "with", "from", "that", "this", "are", "can", "use", "using",
        "agent", "agents", "nova", "veikimo", "principas", "pritaikymas", "gali", "kurie",
        "kurias", "kaip", "yra", "bei", "taip", "pat", "turi", "kad", "savo", "their",
        "they", "them", "into", "such", "than", "then", "also", "will", "have", "has",
    }
    terms = {w for w in re.findall(r"[\w-]{3,}", finding.casefold()) if w not in stop}
    candidates = [part.strip(" \t\r\n\"'?-") for part in re.split(r"(?<=[.!?])\s+", excerpt)]
    candidates = [part for part in candidates if 25 <= len(part) <= 500]
    if not candidates:
        # Preserve a contiguous exact span if the retrieved text has no sentence punctuation.
        candidates = [excerpt[i:i + 420].strip() for i in range(0, min(len(excerpt), 1400), 180)]
        candidates = [part for part in candidates if 25 <= len(part) <= 500]
    if not candidates:
        return None
    def score(candidate: str) -> tuple[int, int]:
        words = set(re.findall(r"[\w-]{3,}", candidate.casefold()))
        return (len(terms & words), -abs(len(candidate) - 180))
    return max(candidates, key=score)


def _quote_for_finding(finding: str, record: SourceRecord) -> str | None:
    """Choose an exact quote only when distinctive technical concepts overlap."""
    excerpt = " ".join(record.excerpt.split())
    if len(excerpt) < 25:
        return None
    candidates = [part.strip(" \t\r\n\"'? -") for part in re.split(r"(?<=[.!?])\s+", excerpt)]
    candidates = [part for part in candidates if 25 <= len(part) <= 500]
    if not candidates:
        candidates = [excerpt[i:i + 420].strip() for i in range(0, min(len(excerpt), 1400), 180)]
        candidates = [part for part in candidates if 25 <= len(part) <= 500]
    ranked: list[tuple[int, int, str]] = []
    for candidate in candidates:
        relevant, specific_overlap, concepts = _quote_relevance(finding, candidate)
        if relevant:
            ranked.append((specific_overlap, len(concepts), candidate))
    if not ranked:
        return None
    return max(ranked, key=lambda item: (item[0], item[1], -abs(len(item[2]) - 180)))[2]


def attach_exact_evidence_quotes(answer: str, source_context: str) -> str:
    """Attach verbatim excerpts for cited sources when the model omitted/fabricated quotes.

    This is deterministic quote insertion, not semantic claim verification.
    """
    if not isinstance(answer, str) or not answer.strip():
        return answer
    records = {record.source_id: record for record in parse_source_records(source_context)}
    if not records:
        return answer
    matches = list(_FINDING_RE.finditer(answer))
    if not matches:
        return answer
    source_heading = _SOURCE_HEADING_RE.search(answer)
    content_end = source_heading.start() if source_heading else len(answer)
    edits: list[tuple[int, int, str]] = []
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else content_end
        body = answer[match.end():end]
        cited_ids = [sid for sid in dict.fromkeys(re.findall(r"\[(S\d+)\]", body)) if sid in records]
        # Search every retrieved record, even when the model supplied a source ID:
        # small local models sometimes attach a valid but incorrect [Sx] marker.
        # The selected quote determines the supporting source ID below.
        # This remains lexical matching, not semantic entailment.
        candidate_source_ids = list(records)
        existing = list(_EVIDENCE_RE.finditer(body))
        claim_text = _EVIDENCE_RE.sub("", body).strip()
        if any(
            evidence.group(2) in records
            and _normalize(evidence.group(1)) in _normalize(records[evidence.group(2)].excerpt)
            and _quote_relevance(claim_text, evidence.group(1))[0]
            for evidence in existing
        ):
            continue
        # Remove model-generated evidence lines that do not exactly match their source.
        for evidence in existing:
            absolute_start = match.end() + evidence.start()
            absolute_end = match.end() + evidence.end()
            if answer[absolute_end:absolute_end + 1] == "\n":
                absolute_end += 1
            edits.append((absolute_start, absolute_end, ""))
        best: tuple[int, str, str] | None = None
        for source_id in candidate_source_ids:
            quote = _quote_for_finding(claim_text, records[source_id])
            if quote is None:
                continue
            stop = {"the", "and", "for", "with", "from", "that", "this", "are", "can", "use", "using", "nova", "veikimo", "principas", "pritaikymas"}
            terms = {w for w in re.findall(r"[\w-]{3,}", claim_text.casefold()) if w not in stop}
            overlap = len(terms & set(re.findall(r"[\w-]{3,}", quote.casefold())))
            candidate = (overlap, source_id, quote)
            if best is None or candidate[0] > best[0]:
                best = candidate
        if best is None:
            continue
        _, source_id, quote = best
        # Ensure the finding itself cites the exact source selected for its
        # verbatim evidence. Keep any other model citations, but never let an
        # incorrect existing marker suppress the correct evidence source.
        source_marker = "" if source_id in cited_ids else f"\n[{source_id}]"
        insertion = f'{source_marker}\nIRODYMAS: "{quote}" [{source_id}]\n'
        insertion_at = end
        if index == len(matches) - 1:
            conclusion = re.search(r"(?im)^\s*(?:I\u0161vada|Apibendrinimas|Bendra i\u0161vada)\s*:", body)
            if conclusion:
                insertion_at = match.end() + conclusion.start()
        edits.append((insertion_at, insertion_at, insertion))
    for edit_start, edit_end, replacement in sorted(edits, key=lambda item: item[0], reverse=True):
        answer = answer[:edit_start] + replacement + answer[edit_end:]
    return answer

def validate_claim_evidence(
    answer: str,
    source_context: str,
    *,
    minimum_findings: int = 0,
) -> tuple[str, ...]:
    """Require every numbered finding to include a quote found in its cited source."""
    records = {record.source_id: record for record in parse_source_records(source_context)}
    if not records:
        return ("nera saltiniu, su kuriais butu galima sutikrinti irodymus",)
    matches = list(_FINDING_RE.finditer(answer or ""))
    if minimum_findings and len(matches) < minimum_findings:
        return ("nepakanka numeruotu isvadu irodymu patikrai",)
    if not matches:
        return ()
    source_heading = _SOURCE_HEADING_RE.search(answer or "")
    content_end = source_heading.start() if source_heading else len(answer)
    issues: list[str] = []
    for index, match in enumerate(matches):
        number = int(match.group(1))
        end = matches[index + 1].start() if index + 1 < len(matches) else content_end
        body = answer[match.end():end]
        claim_text = _EVIDENCE_RE.sub("", body).strip()
        evidence_matches = list(_EVIDENCE_RE.finditer(body))
        if not evidence_matches:
            issues.append(f"{number}-oji isvada neturi tikslios saltinio citatos (IRODYMAS: \"...\" [Sx])")
            continue
        citations = set(re.findall(r"\[(S\d+)\]", body))
        valid_quote_found = False
        for evidence in evidence_matches:
            quote, source_id = evidence.group(1).strip(), evidence.group(2)
            if source_id not in records:
                issues.append(f"{number}-oji isvada pateikia neegzistuojanti irodymo saltini [{source_id}]")
                continue
            if source_id not in citations:
                issues.append(f"{number}-oji isvada irodymo saltinis [{source_id}] necituojamas punkte")
                continue
            excerpt = _normalize(records[source_id].excerpt)
            if _normalize(quote) not in excerpt:
                issues.append(f"{number}-oji isvada: citata nerasta saltinio [{source_id}] istraukoje")
                continue
            relevant, _, shared_concepts = _quote_relevance(claim_text, quote)
            if not relevant:
                issues.append(
                    f"{number}-oji isvada: citata is [{source_id}] neturi pakankamo teminio rysio "
                    "su paciu teiginiu (tikrinti saltinio pagrindima)"
                )
                continue
            valid_quote_found = True
            break
        if not valid_quote_found and not any(issue.startswith(f"{number}-oji isvada") for issue in issues):
            issues.append(f"{number}-oji isvada neturi patvirtintos tikslios citatos")
    return tuple(issues)
