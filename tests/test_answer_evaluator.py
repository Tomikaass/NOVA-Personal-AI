from __future__ import annotations

import unittest

from core.answer_evaluator import evaluate_answer, normalize_missing_application_lines


class AnswerEvaluatorTests(unittest.TestCase):
    def setUp(self):
        self.valid_sources = {f"S{i}" for i in range(1, 6)}

    @staticmethod
    def _finding(number: int, source_id: str | None = None) -> str:
        citation = f" [{source_id}]" if source_id else ""
        return (
            f"{number}. **Principas:** Agentas gauna instrukcijas ir įrankius, "
            f"o koordinatorius perduoda jam aiškiai apibrėžtą užduotį{citation}.\n"
            f"**Pritaikymas NOVA:** Tai galima įgyvendinti core.multi_agent_orchestrator "
            f"modulyje, registruojant specialisto vaidmenį ir jo įrankius."
        )

    def test_repairs_missing_application_label_without_inventing_content(self):
        answer = (
            "1. Agentu architektura [S1].\n"
            "Principas: Agentas naudoja instrukcijas ir irankius apibreztai uzduociai.\n"
            "NOVA gali tai igyvendinti core.multi_agent_orchestrator modulyje, valdydama specialistus."
        )
        repaired = normalize_missing_application_lines(answer)
        self.assertIn(
            "Pritaikymas NOVA: NOVA gali tai igyvendinti core.multi_agent_orchestrator modulyje, valdydama specialistus.",
            repaired,
        )
        self.assertNotIn("Pritaikymas NOVA: Pritaikymas NOVA:", repaired)

    def test_does_not_invent_application_when_no_concrete_component_exists(self):
        answer = (
            "1. Agentu architektura [S1].\n"
            "Principas: Agentas naudoja instrukcijas ir irankius apibreztai uzduociai.\n"
            "NOVA gali tai pritaikyti savo veikloje ir tapti geresne."
        )
        repaired = normalize_missing_application_lines(answer)
        self.assertNotIn("Pritaikymas NOVA:", repaired)

    def test_accepts_five_complete_source_grounded_findings(self):
        answer = "\n".join(self._finding(i, f"S{i}") for i in range(1, 6))
        self.assertEqual(
            evaluate_answer(answer, minimum_findings=5, valid_source_ids=self.valid_sources),
            (),
        )

    def test_rejects_finding_without_nova_application(self):
        answer = "\n".join(
            f"{i}. Principas: Agentas gauna užduotį ir įrankius, todėl gali vykdyti darbą. [S{i}]\n"
            "Šis metodas padeda sistemai veikti nuosekliai."
            for i in range(1, 6)
        )
        issues = evaluate_answer(answer, minimum_findings=5, valid_source_ids=self.valid_sources)
        self.assertTrue(any("Pritaikymas NOVA" in issue for issue in issues))

    def test_rejects_finding_without_principle(self):
        answer = "\n".join(
            f"{i}. [S{i}]\n"
            "Pritaikymas NOVA: įgyvendinti funkciją core.agent_coordinator modulyje."
            for i in range(1, 6)
        )
        issues = evaluate_answer(answer, minimum_findings=5, valid_source_ids=self.valid_sources)
        self.assertTrue(any("Principas" in issue for issue in issues))

    def test_rejects_application_without_concrete_nova_component(self):
        answer = "\n".join(
            f"{i}. Principas: Agentas gauna instrukcijas ir įrankius, kad galėtų vykdyti užduotį. [S{i}]\n"
            "Pritaikymas NOVA: šią idėją būtų galima pritaikyti sistemoje."
            for i in range(1, 6)
        )
        issues = evaluate_answer(answer, minimum_findings=5, valid_source_ids=self.valid_sources)
        self.assertTrue(any("konkretaus NOVA modulio" in issue for issue in issues))

    def test_rejects_unknown_source_reference(self):
        answer = "\n".join(self._finding(i, "S99") for i in range(1, 6))
        issues = evaluate_answer(answer, minimum_findings=5, valid_source_ids=self.valid_sources)
        self.assertTrue(any("nežinomos šaltinių žymos" in issue for issue in issues))

    def test_source_list_does_not_count_as_item_citation(self):
        answer = "\n".join(self._finding(i) for i in range(1, 6))
        answer += "\nTYRIMO ŠALTINIAI\n" + "\n".join(
            f"• [S{i}] Šaltinis — https://example.org/{i}" for i in range(1, 6)
        )
        issues = evaluate_answer(answer, minimum_findings=5, valid_source_ids=self.valid_sources)
        self.assertTrue(any("neturi šaltinio nuorodos" in issue for issue in issues))
        self.assertTrue(any(issue.startswith("5-") and "neturi" in issue for issue in issues))

    def test_markdown_bold_labels_are_supported(self):
        answer = "\n".join(self._finding(i, f"S{i}") for i in range(1, 6))
        self.assertEqual(
            evaluate_answer(answer, minimum_findings=5, valid_source_ids=self.valid_sources),
            (),
        )


if __name__ == "__main__":
    unittest.main()
