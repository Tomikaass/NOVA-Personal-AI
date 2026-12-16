from __future__ import annotations

import unittest

from core.multi_agent_orchestrator import (
    NOVAMultiAgentOrchestrator,
    _compact_research_context,
    detect_collaboration_agents,
    extract_research_topic,
)


FINAL_ANSWER = (
    "Galutine sinteze: agentu architektura turi atskirti planavima, irankiu vykdyma, "
    "atminties valdyma, rezultatu patikra ir saugumo kontroles. NOVA turetu kiekviena "
    "atskira etapa registruoti, testuoti ir susieti su konkrecia uzduotimi. "
    "Tai leidzia nustatyti klaidas, apriboti rizikingus veiksmus ir atkurti vykdymo eiga. "
    "Praktinis diegimas turi vykti palaipsniui, pradedant nuo patikimu saltiniu ir testu."
)


class FakeEngine:
    backend = "test"

    def __init__(self, responses=None, fail_at=None):
        self.responses = list(responses or ["specialisto atsakymas", FINAL_ANSWER])
        self.fail_at = fail_at
        self.calls = []

    def chat(self, **kwargs):
        self.calls.append(kwargs)
        if self.fail_at == len(self.calls):
            raise RuntimeError("simulated failure")
        return self.responses.pop(0)


class MultiAgentOrchestratorTests(unittest.TestCase):
    def test_collaboration_is_only_enabled_by_explicit_request(self):
        self.assertIsNone(detect_collaboration_agents("Analizuok AI agentu architektura"))
        self.assertEqual(
            detect_collaboration_agents("NOVA, pasitelk agentus ir atlik tyrima apie AI"),
            ("researcher", "programmer"),
        )

    def test_extracts_research_topic_from_lithuanian_request(self):
        request = "NOVA, pasitelk agentus ir atlik tyrimą apie AI agentų architektūrą. Pateik bent 5 išvadas."
        self.assertEqual(extract_research_topic(request), "AI agentu architektura")
        self.assertEqual(
            detect_collaboration_agents(request),
            ("researcher", "programmer"),
        )

    def test_collaboration_detects_security_and_adds_second_specialist(self):
        self.assertEqual(
            detect_collaboration_agents("NOVA, suburk agentus ir patikrink kibernetini sauguma"),
            ("security", "researcher"),
        )

    def test_compacts_research_excerpts_for_specialists(self):
        excerpt = "A source-backed technical explanation. " + ("Additional context about agent architecture. " * 60)
        report = (
            "• [S1] [official_docs] Official agent guide — https://example.org/agents\n"
            "VERTINIMAS: Official source.\nŠALTINIO IŠTRAUKA:\n" + excerpt
        )
        compact = _compact_research_context(report)
        self.assertIn("[S1] Official agent guide", compact)
        self.assertLess(len(compact), len(report))
        self.assertLessEqual(len(compact.split("Ištrauka: ", 1)[1]), 651)

    def test_runs_two_specialists_then_synthesizes(self):
        engine = FakeEngine(["Tyrėjo išvada", "Programuotojo išvada", FINAL_ANSWER])
        events = []
        runner = NOVAMultiAgentOrchestrator(engine, events.append)
        result = runner.run(
            messages=[{"role": "user", "content": "Sukurk saugų AI agentą"}],
            user_text="Sukurk saugų AI agentą",
            agent_keys=("researcher", "programmer"),
        )
        self.assertEqual(len(result.contributions), 2)
        self.assertEqual(result.answer, FINAL_ANSWER)
        self.assertEqual(len(engine.calls), 3)
        self.assertIn("Tyrėjo išvada", engine.calls[-1]["messages"][-1]["content"])
        self.assertIn("Programuotojo išvada", engine.calls[-1]["messages"][-1]["content"])
        self.assertEqual(events[0]["event"], "collaboration.started")
        self.assertEqual(events[-1]["event"], "collaboration.completed")
        self.assertIn("SPECIALISTO UŽDUOTIS", engine.calls[0]["messages"][-1]["content"])
        self.assertGreaterEqual(engine.calls[0]["options"]["num_predict"], 220)
        self.assertLessEqual(engine.calls[0]["options"]["num_predict"], 280)
        self.assertNotIn("sena pokalbio istorija", str(engine.calls[0]["messages"]))
        self.assertGreaterEqual(engine.calls[-1]["options"]["num_predict"], 700)

    def test_retries_truncated_synthesis_with_compact_context(self):
        short = "1. Nepilna sinteze"
        final = (
            "1. Agentų instrukcijų ir įrankių architektūra [S1].\n"
            "Principas: Agentas sujungia modelį su instrukcijomis ir įrankiais, kad galėtų vykdyti apibrėžtą užduotį.\n"
            "Pritaikymas NOVA: Šį mechanizmą įgyvendinti core.multi_agent_orchestrator modulyje, apibrėžiant specialistų užduotis.\n"
            "2. Įrankių paieškos mechanizmas [S2].\n"
            "Principas: Įrankiai leidžia agentui gauti informaciją ir atlikti veiksmus per apibrėžtas sąsajas.\n"
            "Pritaikymas NOVA: Šį veikimą pritaikyti NOVA Learning paieškos modulyje, perduodant rezultatus agentams.\n"
            "3. MCP protokolas [S3].\n"
            "Principas: MCP standartizuoja AI programų ryšį su išoriniais duomenų šaltiniais ir įrankiais.\n"
            "Pritaikymas NOVA: MCP integraciją įgyvendinti integracijų sluoksnyje, kad būtų galima jungti išorines paslaugas.\n"
            "4. Izoliuotas vykdymas [S4].\n"
            "Principas: Sandbox apriboja kodo vykdymo aplinką ir atskiria ją nuo pagrindinės programos.\n"
            "Pritaikymas NOVA: Šį principą taikyti Python vykdymo aplinkoje, išlaikant Docker izoliaciją.\n"
            "5. Agentų vykdymo stebėjimas [S5].\n"
            "Principas: Tracing registruoja agentų vykdymo eigą, kad ją būtų galima analizuoti ir derinti.\n"
            "Pritaikymas NOVA: Stebėjimą plėsti diagnostikos žurnale, fiksuojant agentų veiksmus ir klaidas.\n"
            "Išvada: Šiuos komponentus verta diegti etapais, matuojant jų patikimumą."
        )
        engine = FakeEngine(["Tyr?jo analiz? [S1]", "Programuotojo analiz? [S2]", short, final])
        report = "## NOVA Learning sources\n" + "\n\n".join(
            f"{chr(8226)} [S{i}] [official_docs] Source {i} {chr(8212)} https://example.org/{i}\n"
            f"VERTINIMAS: Official source.\n\u0160ALTINIO I\u0160TRAUKA:\n"
            f"{quote} Additional supporting source context for reliable parsing."
            for i, quote in enumerate((
                "Agents combine a model with instructions and tools to complete tasks.",
                "Tools let an agent retrieve information and take actions through defined interfaces.",
                "MCP connects AI applications to external data sources and tools.",
                "Sandboxing isolates code execution from the host application environment.",
                "Tracing records agent runs so developers can inspect and evaluate execution.",
            ), 1)
        )
        result = NOVAMultiAgentOrchestrator(engine).run(
            messages=[{"role": "user", "content": "research"}],
            user_text="NOVA, pasitelk agentus ir atlik tyrima apie AI agentu architektura. Pateik bent 5 isvadas.",
            agent_keys=("researcher", "programmer"),
            research_runner=lambda topic: report,
        )
        self.assertIn("5. Agentų vykdymo stebėjimas", result.answer)
        self.assertEqual(len(engine.calls), 4)
        self.assertEqual(engine.calls[-1]["options"]["num_predict"], 1050)
        retry_system = engine.calls[-1]["messages"][0]["content"]
        self.assertIn("Principas:", retry_system)
        self.assertIn("Pritaikymas NOVA:", retry_system)
        self.assertNotIn("IRODYMAS:", retry_system)

    def test_attaches_exact_source_quotes_when_synthesis_omits_them(self):
        quotes = (
            "Agents combine a model with instructions and tools to complete tasks.",
            "Tools let an agent retrieve information and take actions through defined interfaces.",
            "MCP connects AI applications to external data sources and tools.",
            "Sandboxing isolates code execution from the host application environment.",
            "Tracing records agent runs so developers can inspect and evaluate execution.",
        )
        report = "## NOVA Learning sources\n" + "\n\n".join(
            f"{chr(8226)} [S{i}] [official_docs] Source {i} {chr(8212)} https://example.org/{i}\n"
            f"VERTINIMAS: Official source.\n{chr(352)}ALTINIO I{chr(352)}TRAUKA:\n{quote} Additional supporting source context."
            for i, quote in enumerate(quotes, 1)
        )
        final_without_quotes = "\n".join((
            "1. Agentų instrukcijų ir įrankių architektūra [S1].\n"
            "Principas: Agentas sujungia modelį su instrukcijomis ir įrankiais, kad galėtų vykdyti užduotį.\n"
            "Pritaikymas NOVA: Tai įgyvendinti core.multi_agent_orchestrator modulyje, konfigūruojant specialistus.",
            "2. Įrankių paieškos mechanizmas [S2].\n"
            "Principas: Įrankiai leidžia agentui gauti informaciją ir atlikti veiksmus per sąsajas.\n"
            "Pritaikymas NOVA: Tai pritaikyti NOVA Learning paieškos modulyje.",
            "3. MCP protokolas [S3].\n"
            "Principas: MCP standartizuoja AI programų ryšį su išoriniais duomenų šaltiniais ir įrankiais.\n"
            "Pritaikymas NOVA: MCP integraciją įgyvendinti integracijų sluoksnyje.",
            "4. Izoliuotas vykdymas [S4].\n"
            "Principas: Sandbox apriboja kodo vykdymą ir atskiria jį nuo pagrindinės programos.\n"
            "Pritaikymas NOVA: Tai taikyti Python vykdymo aplinkoje.",
            "5. Agentų vykdymo stebėjimas [S5].\n"
            "Principas: Tracing registruoja agentų vykdymo eigą, kad ją būtų galima analizuoti.\n"
            "Pritaikymas NOVA: Tai įgyvendinti diagnostikos žurnale.",
        )) + "\nIšvada: šiuos principus NOVA turi diegti etapais."
        engine = FakeEngine(["Specialisto analize [S1]", "Kito specialisto analize [S2]", final_without_quotes])
        events = []
        result = NOVAMultiAgentOrchestrator(engine, events.append).run(
            messages=[{"role": "user", "content": "research"}],
            user_text="NOVA, pasitelk agentus ir atlik tyrima apie AI agentu architektura. Pateik bent 5 isvadas.",
            agent_keys=("researcher", "programmer"),
            research_runner=lambda topic: report,
        )
        self.assertEqual(len(engine.calls), 3, "deterministic quote attachment should avoid another LLM retry")
        for i, quote in enumerate(quotes, 1):
            self.assertIn(f'IRODYMAS: "{quote}" [S{i}]', result.answer)
        self.assertIn("collaboration.evidence_validation.passed", [e["event"] for e in events])

    def test_research_request_fails_closed_without_research_runner(self):
        engine = FakeEngine()
        runner = NOVAMultiAgentOrchestrator(engine)
        with self.assertRaisesRegex(RuntimeError, "tyrimo vykdytojas neprijungtas"):
            runner.run(
                messages=[{"role": "user", "content": "tyrimas"}],
                user_text="NOVA, pasitelk agentus ir atlik tyrimą apie AI agentus",
                agent_keys=("researcher", "programmer"),
            )
        self.assertEqual(engine.calls, [])

    def test_research_report_is_shared_and_real_sources_are_appended(self):
        quotes = (
            "Agents combine a model with instructions and tools to complete tasks.",
            "Tools let an agent retrieve information and take actions through defined interfaces.",
            "MCP connects AI applications to external data sources and tools.",
            "Sandboxing isolates code execution from the host application environment.",
            "Tracing records agent runs so developers can inspect and evaluate execution.",
        )
        source_lines = "\n\n".join(
            f"{chr(8226)} [S{i}] [official_docs] Official source {i} {chr(8212)} https://example.org/source-{i}\n"
            f"VERTINIMAS: Official source.\n\u0160ALTINIO I\u0160TRAUKA:\n{quotes[i-1]} Additional supporting source context for reliable parsing."
            for i in range(1, 6)
        )
        report = "## NOVA Learning sources\n" + source_lines
        final = (
            "1. Agentų instrukcijų ir įrankių architektūra [S1].\n"
            "Principas: Agentas sujungia modelį su instrukcijomis ir įrankiais, kad galėtų vykdyti užduotį.\n"
            "Pritaikymas NOVA: Tai įgyvendinti core.multi_agent_orchestrator modulyje, konfigūruojant specialistus.\n"
            "IRODYMAS: \"Agents combine a model with instructions and tools to complete tasks.\" [S1]\n"
            "2. Įrankių paieškos mechanizmas [S2].\n"
            "Principas: Įrankiai leidžia agentui gauti informaciją ir atlikti veiksmus per apibrėžtas sąsajas.\n"
            "Pritaikymas NOVA: Tai pritaikyti NOVA Learning paieškos modulyje.\n"
            "IRODYMAS: \"Tools let an agent retrieve information and take actions through defined interfaces.\" [S2]\n"
            "3. MCP protokolas [S3].\n"
            "Principas: MCP standartizuoja AI programų ryšį su išoriniais duomenų šaltiniais ir įrankiais.\n"
            "Pritaikymas NOVA: MCP integraciją įgyvendinti integracijų sluoksnyje.\n"
            "IRODYMAS: \"MCP connects AI applications to external data sources and tools.\" [S3]\n"
            "4. Izoliuotas vykdymas [S4].\n"
            "Principas: Sandbox apriboja kodo vykdymo aplinką ir atskiria ją nuo pagrindinės programos.\n"
            "Pritaikymas NOVA: Tai taikyti Python vykdymo aplinkoje.\n"
            "IRODYMAS: \"Sandboxing isolates code execution from the host application environment.\" [S4]\n"
            "5. Agentų vykdymo stebėjimas [S5].\n"
            "Principas: Tracing registruoja agentų vykdymo eigą, kad ją būtų galima analizuoti.\n"
            "Pritaikymas NOVA: Stebėjimą plėsti diagnostikos žurnale.\n"
            "IRODYMAS: \"Tracing records agent runs so developers can inspect and evaluate execution.\" [S5]\n"
            "Išvada: šiuos principus reikia diegti etapais, matuojant jų patikimumą."
        )
        engine = FakeEngine(["Tyrėjo analizė [S1]", "Programuotojo analizė [S2]", final])
        calls = []

        def research_runner(topic):
            calls.append(topic)
            return report

        events = []
        result = NOVAMultiAgentOrchestrator(engine, events.append).run(
            messages=[{"role": "user", "content": "research"}],
            user_text="NOVA, pasitelk agentus ir atlik tyrimą apie AI agentų architektūrą. Pateik bent 5 išvadas.",
            agent_keys=("researcher", "programmer"),
            research_runner=research_runner,
        )
        self.assertEqual(calls[0], "AI agentu architektura")
        self.assertIn("SUTRUMPINTOS NOVA LEARNING ŠALTINIŲ IŠTRAUKOS", engine.calls[0]["messages"][-2]["content"])
        self.assertIn("TYRIMO ŠALTINIAI", result.answer)
        self.assertIn("https://example.org/source-5", result.answer)
        self.assertEqual(len(result.contributions), 2)
        self.assertIn("collaboration.source_validation.passed", [e["event"] for e in events])
        source_event = next(e for e in events if e["event"] == "collaboration.source_validation.passed")
        self.assertEqual(source_event["source_count"], 5)
        self.assertIn("collaboration.evidence_validation.passed", [e["event"] for e in events])

    def test_one_failed_specialist_does_not_discard_other_result(self):
        engine = FakeEngine(["Programuotojo išvada", FINAL_ANSWER], fail_at=1)
        runner = NOVAMultiAgentOrchestrator(engine)
        result = runner.run(
            messages=[{"role": "user", "content": "Patikrink projekta"}],
            user_text="Patikrink projekta",
            agent_keys=("researcher", "programmer"),
        )
        self.assertEqual([item.agent_key for item in result.contributions], ["programmer"])
        self.assertEqual(result.answer, FINAL_ANSWER)

    def test_rejects_more_than_three_specialists(self):
        runner = NOVAMultiAgentOrchestrator(FakeEngine())
        with self.assertRaises(ValueError):
            runner.run(
                messages=[{"role": "user", "content": "Užduotis"}],
                user_text="Užduotis",
                agent_keys=("researcher", "programmer", "security", "business"),
            )

    def test_rejects_duplicate_and_unknown_specialists(self):
        runner = NOVAMultiAgentOrchestrator(FakeEngine())
        base = dict(messages=[{"role": "user", "content": "Užduotis"}], user_text="Užduotis")
        with self.assertRaises(ValueError):
            runner.run(**base, agent_keys=("researcher", "researcher"))
        with self.assertRaises(ValueError):
            runner.run(**base, agent_keys=("unknown",))

    def test_all_specialists_failing_raises_without_synthesis(self):
        engine = FakeEngine(["unused"], fail_at=1)
        events = []
        runner = NOVAMultiAgentOrchestrator(engine, events.append)
        with self.assertRaisesRegex(RuntimeError, "simulated failure"):
            runner.run(
                messages=[{"role": "user", "content": "Užduotis"}],
                user_text="Užduotis",
                agent_keys=("researcher",),
            )
        self.assertEqual(len(engine.calls), 1)
        failed = next(event for event in events if event["event"] == "collaboration.agent.failed")
        self.assertEqual(failed["error_detail"], "simulated failure")
        self.assertGreaterEqual(failed["elapsed_seconds"], 0)


if __name__ == "__main__":
    unittest.main()
