import json
import threading
import tempfile
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from PySide6.QtCore import QCoreApplication

from core.dashboard_bridge import DashboardBridge, create_server


class DashboardBridgeTests(unittest.TestCase):
    def setUp(self):
        self.app = QCoreApplication.instance() or QCoreApplication([])
        self.bridge = DashboardBridge()
        self.received_chat = []
        self.received_pet = []
        self.received_voice = []
        self.received_native_voice = []
        self.bridge.signals.chat_requested.connect(self.received_chat.append)
        self.bridge.signals.pet_visibility_requested.connect(self.received_pet.append)
        self.bridge.signals.voice_listening_requested.connect(self.received_voice.append)
        self.bridge.signals.native_voice_capture_requested.connect(self.received_native_voice.append)
        self.server = create_server(self.bridge, host="127.0.0.1", port=0)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"
        self.origin = "http://127.0.0.1:4173"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def request(self, path, method="GET", payload=None, origin=None, extra_headers=None):
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        headers = dict(extra_headers or {})
        if origin is not None:
            headers["Origin"] = origin
        if data is not None:
            headers["Content-Type"] = "application/json"
        request = Request(self.base + path, data=data, headers=headers, method=method)
        return urlopen(request, timeout=2)

    def test_health_requires_dashboard_origin(self):
        with self.request("/health", origin=self.origin) as response:
            self.assertEqual(response.status, 200)
            self.assertEqual(json.loads(response.read())["status"], "online")
        with self.assertRaises(HTTPError) as error:
            self.request("/health", origin="https://attacker.example")
        self.assertEqual(error.exception.code, 403)

    def test_same_origin_browser_get_without_origin_is_allowed(self):
        headers = {
            "Host": "127.0.0.1:4173",
            "Sec-Fetch-Site": "same-origin",
            "Sec-Fetch-Mode": "cors",
        }
        with self.request("/health", extra_headers=headers) as response:
            self.assertEqual(response.status, 200)
            self.assertEqual(json.loads(response.read())["status"], "online")

    def test_same_origin_browser_post_without_origin_is_allowed(self):
        headers = {
            "Host": "127.0.0.1:4173",
            "Sec-Fetch-Site": "same-origin",
            "Sec-Fetch-Mode": "cors",
        }
        with self.request("/chat", method="POST", payload={"message": "Labas NOVA"}, extra_headers=headers) as response:
            self.assertEqual(response.status, 202)
            self.assertTrue(json.loads(response.read())["accepted"])
        self.app.processEvents()
        self.assertEqual(self.received_chat, ["Labas NOVA"])

    def test_missing_origin_without_same_origin_metadata_is_rejected(self):
        headers = {"Host": "127.0.0.1:4173"}
        with self.assertRaises(HTTPError) as error:
            self.request("/health", extra_headers=headers)
        self.assertEqual(error.exception.code, 403)

    def test_browser_voice_pauses_and_resumes_wake_word(self):
        with self.request("/voice", method="POST", payload={"listening": True}, origin=self.origin) as response:
            self.assertEqual(response.status, 202)
            self.assertTrue(json.loads(response.read())["listening"])
        self.app.processEvents()
        self.assertEqual(self.received_voice, [True])

    def test_native_voice_capture_fallback_is_available(self):
        with self.request("/voice/native", method="POST", payload={"start": True}, origin=self.origin) as response:
            self.assertEqual(response.status, 202)
            payload = json.loads(response.read())
            self.assertTrue(payload["accepted"])
            self.assertEqual(payload["engine"], "NOVA Desktop SpeechWorker")
        self.app.processEvents()
        self.assertEqual(self.received_native_voice, [True])

    def test_speaking_state_is_readable_by_dashboard(self):
        self.bridge.set_speaking(True)
        with self.request("/state", origin=self.origin) as response:
            self.assertEqual(response.status, 200)
            self.assertTrue(json.loads(response.read())["speaking"])
        self.bridge.set_speaking(False)
        with self.request("/state", origin=self.origin) as response:
            self.assertFalse(json.loads(response.read())["speaking"])


    def test_audio_file_is_published_and_served_to_dashboard(self):
        filename = None
        try:
            with tempfile.NamedTemporaryFile(prefix="nova_", suffix=".mp3", dir=tempfile.gettempdir(), delete=False) as audio:
                audio.write(b"fake-mp3-payload")
                filename = audio.name
            self.assertTrue(self.bridge.set_audio_file(filename, "Sveiki, čia NOVA."))

            self.bridge.set_speaking(True)
            state = self.bridge.state()
            self.assertEqual(state["speech_text"], "Sveiki, čia NOVA.")
            self.assertIsNotNone(state["audio_started_at"])
            self.assertTrue(state["audio_path"].startswith("/audio?id="))

            with self.request(state["audio_path"], origin=self.origin) as response:
                self.assertEqual(response.status, 200)
                self.assertEqual(response.headers.get_content_type(), "audio/mpeg")
                self.assertEqual(response.read(), b"fake-mp3-payload")

            with self.assertRaises(HTTPError) as error:
                self.request(state["audio_path"], origin="https://attacker.example")
            self.assertEqual(error.exception.code, 403)
        finally:
            if filename:
                Path(filename).unlink(missing_ok=True)

    def test_audio_file_rejects_paths_outside_temp_nova_namespace(self):
        path = Path(__file__).with_name("not-nova-audio.mp3")
        try:
            path.write_bytes(b"not-allowed")
            self.assertFalse(self.bridge.set_audio_file(str(path), "should not publish"))
            self.assertIsNone(self.bridge.state()["audio_id"])
        finally:
            path.unlink(missing_ok=True)

    def test_pet_visibility_requires_boolean(self):
        with self.request("/pet", method="POST", payload={"visible": False}, origin=self.origin) as response:
            self.assertEqual(response.status, 202)
            self.assertFalse(json.loads(response.read())["visible"])
        with self.assertRaises(HTTPError) as error:
            self.request("/pet", method="POST", payload={"visible": "false"}, origin=self.origin)
        self.assertEqual(error.exception.code, 400)
        self.app.processEvents()
        self.assertEqual(self.received_pet, [False])


if __name__ == "__main__":
    unittest.main()
