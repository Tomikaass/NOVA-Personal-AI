from pathlib import Path
import unittest


PROJECT_ROOT = Path(__file__).resolve().parents[1]
APP_SOURCE = PROJECT_ROOT / "dashboard" / "src" / "App.jsx"


class DashboardAvatarRemovalTests(unittest.TestCase):
    def test_dashboard_does_not_render_human_3d_avatar(self):
        source = APP_SOURCE.read_text(encoding="utf-8")
        self.assertNotIn("Avatar3D", source)
        self.assertNotIn("home-avatar-wrap", source)
        self.assertNotIn("avatar-studio-backdrop", source)
        self.assertNotIn("avatarPickerOpen", source)

    def test_dashboard_keeps_optional_robot_mascot(self):
        source = APP_SOURCE.read_text(encoding="utf-8")
        self.assertIn("RobotPetView", source)
        self.assertIn("Rodyti robotuką", source)
        self.assertIn("Slėpti", source)

    def test_dashboard_keeps_live_chat_and_status(self):
        source = APP_SOURCE.read_text(encoding="utf-8")
        self.assertIn("NOVA LIVE CHAT", source)
        self.assertIn("NOVA sistema prisijungusi", source)
        self.assertIn("home-core-panel", source)


if __name__ == "__main__":
    unittest.main()
