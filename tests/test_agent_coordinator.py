from __future__ import annotations

import unittest

from core.agent_coordinator import NOVAAgentCoordinator


class FakeEngine:
    backend = "test"

    def __init__(self, responses=None):
        self.last_call = None
        self.calls = []
        self.responses = list(responses or ["Patikrinimo atsakymas"])

    def chat(self, **kwargs):
        self.last_call = kwargs
        self.calls.append(kwargs)
        return self.responses.pop(0)


class CoordinatorTests(unittest.TestCase):
    def setUp(self):
        self.engine = FakeEngine()
        self.events = []
        self.coordinator = NOVAAgentCoordinator(self.engine, self.events.append)

    def test_routes_lithuanian_python_task(self):
        profile = self.coordinator.select_agent("Padėk ištaisyti Python programos klaidą")
        self.assertEqual(profile.key, "programmer")

    def test_routes_learning_task(self):
        profile = self.coordinator.select_agent("Noriu išmokti kurti internetines svetaines")
        self.assertEqual(profile.key, "learning")

    def test_routes_avatar_task_to_character_creator(self):
        profile = self.coordinator.select_agent("Patobulink NOVA CORTANA avatarą")
        self.assertEqual(profile.key, "character_creator")

    def test_explicit_cortana_preview_uses_only_bounded_local_operation(self):
        from unittest.mock import patch
        expected = {
            "ok": True, "run_id": "cortana_baseline_test",
            "files": ["front.png", "side.png", "back.png", "face.png"],
            "shape_key_count": 98, "bone_count": 53,
            "log": "preview rendered"
        }
        with patch("core.integration_worker_router.IntegrationWorkerRouter.create_character_preview", return_value=expected) as run:
            result = self.coordinator.run(
                messages=[{"role": "user", "content": "Sukurk CORTANA peržiūrą"}],
                user_text="Sukurk CORTANA peržiūrą",
            )
        run.assert_called_once_with(approved=True)
        self.assertEqual(result.agent_key, "character_creator")
        self.assertIn("Aktyvus avataras nepakeistas", result.answer)
        self.assertEqual(self.engine.calls, [])

    def test_character_discussion_does_not_trigger_blender(self):
        profile = self.coordinator.select_agent("Papasakok apie NOVA CORTANA avatarą")
        self.assertEqual(profile.key, "character_creator")

    def test_routes_ui_ux_task_to_designer(self):
        profile = self.coordinator.select_agent("Patobulink NOVA dashboard tamsiu režimu")
        self.assertEqual(profile.key, "designer")

    def test_routes_diagram_task_to_designer(self):
        profile = self.coordinator.select_agent("Sukurk NOVA architektūros diagramą")
        self.assertEqual(profile.key, "designer")

    def test_preferred_agent_overrides_router(self):
        profile = self.coordinator.select_agent("Sukurk vaizdo scenarijų", "researcher")
        self.assertEqual(profile.key, "researcher")

    def test_run_adds_profile_and_preserves_chat_history(self):
        result = self.coordinator.run(
            messages=[
                {"role": "system", "content": "NOVA persona"},
                {"role": "user", "content": "Senesnis klausimas"},
                {"role": "assistant", "content": "Senesnis atsakymas"},
                {"role": "user", "content": "Parašyk Python funkciją"},
            ],
            user_text="Parašyk Python funkciją",
        )
        self.assertEqual(result.agent_key, "programmer")
        self.assertEqual(result.answer, "Patikrinimo atsakymas")
        sent = self.engine.last_call["messages"]
        self.assertEqual(sent[0]["content"], "NOVA persona")
        self.assertIn("NOVA SPECIALIST PROFILE: Programmer", sent[1]["content"])
        self.assertEqual(sent[2]["content"], "Senesnis klausimas")
        self.assertEqual([e["event"] for e in self.events], ["agent.started", "agent.completed"])

    def test_unknown_explicit_agent_is_rejected(self):
        with self.assertRaises(ValueError):
            self.coordinator.select_agent("test", "not-a-real-agent")

    def test_designer_retries_once_when_explicit_numbered_format_is_missing(self):
        first = "Tikrinimo atsakymas be punktų."
        corrected = "1. PROBLEMA: Trūksta aiškumo. SPRENDIMAS: Pagerinti hierarchiją.\n2. PROBLEMA: Silpnas kontrastas. SPRENDIMAS: Sustiprinti tekstą."
        engine = FakeEngine([first, corrected])
        coordinator = NOVAAgentCoordinator(engine)
        result = coordinator.run(
            messages=[{"role": "user", "content": "Pateik tiksliai 2 sunumeruotus punktus, kiekviename PROBLEMA ir SPRENDIMAS."}],
            user_text="Pateik tiksliai 2 sunumeruotus punktus, kiekviename PROBLEMA ir SPRENDIMAS.",
            preferred_agent="designer",
        )
        self.assertEqual(len(engine.calls), 2)
        self.assertEqual(result.answer, corrected)

    def test_designer_does_not_retry_when_no_explicit_constraints_fail(self):
        engine = FakeEngine(["Pasiūlymas: pagerinti vizualinę hierarchiją."])
        coordinator = NOVAAgentCoordinator(engine)
        coordinator.run(
            messages=[{"role": "user", "content": "Pateik vieną bendrą UI idėją."}],
            user_text="Pateik vieną bendrą UI idėją.",
        )
        self.assertEqual(len(engine.calls), 1)


if __name__ == "__main__":
    unittest.main()
