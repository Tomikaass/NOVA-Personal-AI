from __future__ import annotations

import re
import unittest

from core.evidence_validator import (
    attach_exact_evidence_quotes,
    parse_source_records,
    validate_claim_evidence,
    validate_source_context,
)

QUOTES = {
    1: "Agents combine a model with instructions and tools to complete tasks.",
    2: "Tools let an agent retrieve information and take actions through defined interfaces.",
    3: "MCP connects AI applications to external data sources and tools.",
    4: "Sandboxing isolates code execution from the host application environment.",
    5: "Tracing records agent runs so developers can inspect and evaluate execution.",
}


def make_report(urls=None):
    urls = urls or {i: f"https://example.org/source-{i}" for i in range(1, 6)}
    blocks = []
    for i, quote in QUOTES.items():
        blocks.append(
            f"\u2022 [S{i}] [official_docs] Source {i} \u2014 {urls[i]}\n"
            f"VERTINIMAS: Official source.\n\u0160ALTINIO I\u0160TRAUKA:\n"
            f"{quote} Additional supporting source context for reliable parsing.\n"
            "Second excerpt line retained for evidence matching."
        )
    return "## NOVA Learning sources\n" + "\n\n".join(blocks)


def make_answer():
    rows = [
        "1. Agent instruction and tools: instrukcijų bei įrankių sąveika apibrėžia agento darbo eigą, o NOVA gali tai pritaikyti specialistų valdymui. [S1]",
        "2. Tool retrieval: įrankiai leidžia agentui gauti informaciją ir atlikti veiksmus, o NOVA gali tai pritaikyti paieškos modulyje. [S2]",
        "3. MCP protocol: MCP protokolas jungia išorines sistemas ir duomenis, o NOVA gali tai pritaikyti integracijų sluoksnyje. [S3]",
        "4. Sandbox execution: smėliadėžė izoliuoja kodo vykdymą, o NOVA gali tai pritaikyti Python vykdymo aplinkoje. [S4]",
        "5. Tracing: vykdymo pėdsakai leidžia peržiūrėti agentų eigą, o NOVA gali tai pritaikyti diagnostikos žurnale. [S5]",
    ]
    return "\n\n".join(
        f'{row}\nIRODYMAS: "{QUOTES[i]}" [S{i}]'
        for i, row in enumerate(rows, 1)
    ) + "\n\nIšvada: šiuos komponentus NOVA turi diegti etapais."


class EvidenceValidatorTests(unittest.TestCase):
    def test_parses_five_retrieved_source_records(self):
        records = parse_source_records(make_report())
        self.assertEqual(len(records), 5)
        self.assertEqual(records[0].source_id, "S1")
        self.assertIn("Agents combine", records[0].excerpt)
        self.assertIn("Second excerpt line", records[0].excerpt)

    def test_accepts_exact_quotes_from_the_cited_source(self):
        report = make_report()
        self.assertEqual(validate_source_context(report), ())
        self.assertEqual(validate_claim_evidence(make_answer(), report, minimum_findings=5), ())

    def test_rejects_quote_not_found_in_cited_source(self):
        answer = make_answer().replace(
            QUOTES[3], "This fabricated quote does not appear in the source text."
        )
        issues = validate_claim_evidence(answer, make_report(), minimum_findings=5)
        self.assertTrue(any("citata nerasta" in issue for issue in issues))

    def test_rejects_missing_evidence_line(self):
        answer = make_answer().replace(f'IRODYMAS: "{QUOTES[4]}" [S4]', "")
        issues = validate_claim_evidence(answer, make_report(), minimum_findings=5)
        self.assertTrue(any(issue.startswith("4-") and "neturi tikslios" in issue for issue in issues))

    def test_rejects_non_https_or_local_source_url(self):
        urls = {i: f"https://example.org/source-{i}" for i in range(1, 6)}
        urls[2] = "http://127.0.0.1/private"
        issues = validate_source_context(make_report(urls))
        self.assertTrue(any(issue.startswith("S2:") and "URL" in issue for issue in issues))

    def test_attaches_verbatim_quote_when_model_omits_it(self):
        answer = re.sub(r"\nIRODYMAS: .*", "", make_answer())
        repaired = attach_exact_evidence_quotes(answer, make_report())
        self.assertEqual(validate_claim_evidence(repaired, make_report(), minimum_findings=5), ())
        self.assertIn(QUOTES[1], repaired)

    def test_replaces_fabricated_quote_with_exact_source_text(self):
        answer = make_answer().replace(
            QUOTES[3], "Fabricated quote that is not present in the original source."
        )
        repaired = attach_exact_evidence_quotes(answer, make_report())
        self.assertEqual(validate_claim_evidence(repaired, make_report(), minimum_findings=5), ())

    def test_attaches_relevant_quote_when_model_omits_source_marker(self):
        report = make_report()
        answer = (
            "1. MCP protocol: MCP protokolas jungia išorines sistemas ir duomenis, "
            "o NOVA gali tai pritaikyti integracijų sluoksnyje."
        )
        repaired = attach_exact_evidence_quotes(answer, report)
        self.assertIn("[S3]", repaired)
        self.assertIn(QUOTES[3], repaired)
        self.assertEqual(validate_claim_evidence(repaired, report, minimum_findings=1), ())

    def test_corrects_wrong_model_source_marker_using_matching_record(self):
        report = make_report()
        answer = (
            "1. Tool retrieval: įrankiai leidžia agentui gauti informaciją ir atlikti veiksmus, "
            "o NOVA gali tai pritaikyti paieškos modulyje. [S1]"
        )
        repaired = attach_exact_evidence_quotes(answer, report)
        self.assertIn("[S2]", repaired)
        self.assertIn(QUOTES[2], repaired)
        self.assertEqual(validate_claim_evidence(repaired, report, minimum_findings=1), ())

    def test_removes_verbatim_but_unrelated_quote_instead_of_accepting_it(self):
        report = make_report()
        answer = (
            "1. Prompt caching and reasoning-effort optimization would reduce generation costs, "
            "and NOVA could add it to its AI engine. [S1]\n"
            f'IRODYMAS: "{QUOTES[1]}" [S1]'
        )
        repaired = attach_exact_evidence_quotes(answer, report)
        self.assertNotIn("IRODYMAS:", repaired)
        issues = validate_claim_evidence(repaired, report, minimum_findings=1)
        self.assertTrue(any("neturi tikslios" in issue for issue in issues))

    def test_rejects_verbatim_but_unrelated_quote(self):
        report = make_report()
        answer = (
            "1. Prompt caching and reasoning-effort optimization would reduce generation costs, "
            "and NOVA could add it to its AI engine. [S1]\n"
            f'IRODYMAS: "{QUOTES[1]}" [S1]'
        )
        issues = validate_claim_evidence(answer, report, minimum_findings=1)
        self.assertTrue(any("teminio rysio" in issue for issue in issues))

    def test_does_not_attach_quote_when_source_has_no_relevant_evidence(self):
        report = make_report()
        answer = (
            "1. Prompt caching and reasoning-effort optimization would reduce generation costs, "
            "and NOVA could add it to its AI engine. [S1]"
        )
        repaired = attach_exact_evidence_quotes(answer, report)
        self.assertNotIn("IRODYMAS:", repaired)
        issues = validate_claim_evidence(repaired, report, minimum_findings=1)
        self.assertTrue(any("neturi tikslios" in issue for issue in issues))

    def test_cross_language_claim_matches_english_source_evidence(self):
        report = make_report()
        answer = (
            "1. MCP protokolas jungia išorines sistemas su duomenų šaltiniais, "
            "o NOVA gali tai pritaikyti integracijų modulyje. [S3]\n"
            f'IRODYMAS: "{QUOTES[3]}" [S3]'
        )
        self.assertEqual(validate_claim_evidence(answer, report, minimum_findings=1), ())

    def test_rejects_source_without_excerpt(self):
        report = make_report().replace(
            "\u0160ALTINIO I\u0160TRAUKA:\n" + QUOTES[1]
            + " Additional supporting source context for reliable parsing.\n"
            "Second excerpt line retained for evidence matching.",
            "\u0160ALTINIO I\u0160TRAUKA:\n",
        )
        issues = validate_source_context(report)
        self.assertTrue(any(issue.startswith("S1:") for issue in issues))


if __name__ == "__main__":
    unittest.main()
