"""Loopback-only bridge from the NOVA Dashboard to the running NOVA Desktop UI."""
from __future__ import annotations

from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from PySide6.QtCore import QObject, Signal

HOST = "127.0.0.1"
PORT = 8766
ALLOWED_ORIGINS = {
    "http://127.0.0.1:4173",
    "http://localhost:4173",
}
MAX_BODY_BYTES = 8192
MAX_MESSAGE_CHARS = 4000
MAX_AUDIO_BYTES = 12 * 1024 * 1024


class DashboardBridgeSignals(QObject):
    chat_requested = Signal(str)
    pet_visibility_requested = Signal(bool)
    voice_listening_requested = Signal(bool)
    native_voice_capture_requested = Signal(bool)


class DashboardBridge:
    """Small in-process event bridge; all UI work is delivered via Qt signals."""

    def __init__(self) -> None:
        self.signals = DashboardBridgeSignals()
        self._lock = threading.Lock()
        self._next_id = 1
        self._messages: deque[dict[str, Any]] = deque(maxlen=150)
        self._speaking = False
        self._audio_id: str | None = None
        self._audio_bytes: bytes | None = None
        self._audio_started_at: float | None = None
        self._speech_text = ""

    def publish(self, role: str, content: str) -> None:
        if role not in {"user", "assistant", "system"}:
            return
        text = str(content or "").strip()
        if not text:
            return
        with self._lock:
            self._messages.append({
                "id": self._next_id,
                "role": role,
                "content": text[:MAX_MESSAGE_CHARS],
            })
            self._next_id += 1

    def messages_after(self, after: int = 0) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(item) for item in self._messages if item["id"] > after]

    def set_audio_file(self, filename: str, speech_text: str = "") -> bool:
        """Publish one NOVA-generated MP3 for same-origin Dashboard analysis.

        Only files created directly in the OS temp directory with the NOVA
        filename prefix are accepted. Audio bytes are held in memory so the
        desktop can safely delete its temporary playback file after speaking.
        """
        try:
            path = Path(filename).resolve()
            temp_root = Path(tempfile.gettempdir()).resolve()
            if path.parent != temp_root or not path.name.startswith("nova_") or path.suffix.lower() != ".mp3":
                return False
            if not path.is_file() or path.stat().st_size < 1 or path.stat().st_size > MAX_AUDIO_BYTES:
                return False
            payload = path.read_bytes()
            if not payload or len(payload) > MAX_AUDIO_BYTES:
                return False
        except (OSError, TypeError, ValueError):
            return False

        with self._lock:
            self._audio_id = uuid.uuid4().hex
            self._audio_bytes = payload
            self._audio_started_at = None
            self._speech_text = str(speech_text or "")[:MAX_MESSAGE_CHARS]
        return True

    def audio_payload(self, audio_id: str) -> bytes | None:
        with self._lock:
            if not audio_id or audio_id != self._audio_id:
                return None
            return self._audio_bytes

    def set_speaking(self, speaking: bool) -> None:
        with self._lock:
            self._speaking = bool(speaking)
            if self._speaking:
                self._audio_started_at = time.time()

    def state(self) -> dict[str, Any]:
        with self._lock:
            return {
                "speaking": self._speaking,
                "audio_id": self._audio_id,
                "audio_path": f"/audio?id={self._audio_id}" if self._audio_id else None,
                "audio_started_at": self._audio_started_at,
                "speech_text": self._speech_text,
            }


def create_server(bridge: DashboardBridge, host: str = HOST, port: int = PORT) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        server_version = "NOVA-DesktopBridge/1.0"
        sys_version = ""

        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def _json(self, status: int, payload: dict[str, Any]) -> None:
            body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            self.send_response(status)
            origin = self.headers.get("Origin", "")
            if origin in ALLOWED_ORIGINS:
                self.send_header("Access-Control-Allow-Origin", origin)
                self.send_header("Vary", "Origin")
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _origin_allowed(self) -> bool:
            if self.client_address[0] not in {"127.0.0.1", "::1"}:
                return False
            origin = self.headers.get("Origin", "")
            if origin:
                return origin in ALLOWED_ORIGINS

            # Same-origin browser GETs normally omit the Origin header.
            # Accept them only through the local Vite origin and only when
            # Fetch Metadata confirms a same-origin request. Cross-site
            # requests still need an explicit allowlisted Origin.
            host = self.headers.get("Host", "").casefold()
            fetch_site = self.headers.get("Sec-Fetch-Site", "").casefold()
            fetch_mode = self.headers.get("Sec-Fetch-Mode", "").casefold()
            return (
                self.command in {"GET", "POST"}
                and host in {"127.0.0.1:4173", "localhost:4173"}
                and fetch_site == "same-origin"
                and fetch_mode in {"cors", "same-origin"}
            )

        def do_OPTIONS(self) -> None:
            if not self._origin_allowed():
                self._json(403, {"error": "origin_not_allowed"})
                return
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", self.headers["Origin"])
            self.send_header("Vary", "Origin")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Access-Control-Max-Age", "300")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_GET(self) -> None:
            if not self._origin_allowed():
                self._json(403, {"error": "origin_not_allowed"})
                return
            route = urlsplit(self.path)
            if route.path == "/health":
                self._json(200, {"status": "online", "service": "nova-desktop-bridge"})
                return
            if route.path == "/state":
                self._json(200, bridge.state())
                return
            if route.path == "/audio":
                audio_id = parse_qs(route.query).get("id", [""])[0]
                payload = bridge.audio_payload(audio_id)
                if payload is None:
                    self._json(404, {"error": "audio_not_found"})
                    return
                self.send_response(200)
                origin = self.headers.get("Origin", "")
                if origin in ALLOWED_ORIGINS:
                    self.send_header("Access-Control-Allow-Origin", origin)
                    self.send_header("Vary", "Origin")
                self.send_header("Content-Type", "audio/mpeg")
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
                return
            if route.path == "/messages":
                try:
                    after = max(0, int(route.query.split("=", 1)[1].split("&", 1)[0])) if route.query.startswith("after=") else 0
                except (ValueError, IndexError):
                    self._json(400, {"error": "invalid_cursor"})
                    return
                self._json(200, {"messages": bridge.messages_after(after)})
                return
            self._json(404, {"error": "not_found"})

        def do_POST(self) -> None:
            if not self._origin_allowed():
                self._json(403, {"error": "origin_not_allowed"})
                return
            if self.headers.get_content_type() != "application/json":
                self._json(415, {"error": "application_json_required"})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = 0
            if length < 1 or length > MAX_BODY_BYTES:
                self._json(413, {"error": "invalid_body_size"})
                return
            try:
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                self._json(400, {"error": "invalid_json"})
                return
            if not isinstance(payload, dict):
                self._json(400, {"error": "json_object_required"})
                return

            route = urlsplit(self.path).path
            if route == "/chat":
                message = payload.get("message")
                if not isinstance(message, str) or not message.strip() or len(message) > MAX_MESSAGE_CHARS:
                    self._json(400, {"error": "message_must_be_1_to_4000_characters"})
                    return
                clean = message.strip()
                bridge.signals.chat_requested.emit(clean)
                self._json(202, {"accepted": True})
                return
            if route == "/pet":
                visible = payload.get("visible")
                if not isinstance(visible, bool):
                    self._json(400, {"error": "visible_boolean_required"})
                    return
                bridge.signals.pet_visibility_requested.emit(visible)
                self._json(202, {"accepted": True, "visible": visible})
                return
            if route == "/voice":
                listening = payload.get("listening")
                if not isinstance(listening, bool):
                    self._json(400, {"error": "listening_boolean_required"})
                    return
                bridge.signals.voice_listening_requested.emit(listening)
                self._json(202, {"accepted": True, "listening": listening})
                return
            if route == "/voice/native":
                start = payload.get("start")
                if not isinstance(start, bool):
                    self._json(400, {"error": "start_boolean_required"})
                    return
                bridge.signals.native_voice_capture_requested.emit(start)
                self._json(202, {"accepted": True, "start": start, "engine": "NOVA Desktop SpeechWorker"})
                return
            self._json(404, {"error": "not_found"})

    server = ThreadingHTTPServer((host, port), Handler)
    server.daemon_threads = True
    return server


def start_server(bridge: DashboardBridge) -> tuple[ThreadingHTTPServer, threading.Thread]:
    server = create_server(bridge)
    thread = threading.Thread(
        target=server.serve_forever,
        kwargs={"poll_interval": 0.25},
        name="NOVA-Dashboard-Bridge",
        daemon=True,
    )
    thread.start()
    return server, thread

[executed on device: Ghost (6245e3ff-aa00-4605-a440-e3e045ffcaa6)]
