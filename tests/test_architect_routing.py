from __future__ import annotations

import unittest

from core.agent_coordinator import NOVAAgentCoordinator, PROFILES


class ArchitectRoutingTests(unittest.TestCase):
    def test_spec_kit_and_architecture_tasks_route_to_architect(self):
        for prompt in (
            "Paruošk sistemos architektūrą ir specifikaciją",
            "Naudok Spec Kit techniniams reikalavimams suplanuoti",
            "Create an implementation plan and system design",
        ):
            self.assertEqual(
                NOVAAgentCoordinator.select_agent(prompt).key,
                "architect",
                prompt,
            )

    def test_bbot_security_tasks_route_to_security(self):
        prompt = "Atlik leidžiamą saugumo patikrą su BBOT"
        self.assertEqual(NOVAAgentCoordinator.select_agent(prompt).key, "security")

    def test_architect_profile_keeps_spec_kit_execution_disabled(self):
        profile = PROFILES["architect"]
        self.assertIn("vykdymas išjungtas", profile.system_instruction)
        self.assertIn("patvirtinimo", profile.system_instruction)


if __name__ == "__main__":
    unittest.main()
