"""Loopback-only Voicebox REST bridge for NOVA.

Kokoro 82M / Heart is the configured lightweight English voice. Lithuanian
speech remains on NOVA's existing Edge TTS path.
"""
from __future__ import annotations

import ipaddress
import os
from pathlib import Path
import subprocess
import time
from urllib.parse import urlsplit
from typing import Any

import requests


class VoiceboxError(RuntimeError):
    pass


class VoiceboxBridge:
    DEFAULT_PROFILE = "Heart"
    DEFAULT_ENGINE = "kokoro"
    DEFAULT_LANGUAGE = "en"
    MODEL_NAME = "kokoro"
    MODEL_LABEL = "Kokoro 82M"

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:17493",
        session: requests.Session | None = None,
        app_path: str | Path = r"C:\Program Files\Voicebox\voicebox.exe",
    ):
        self.base_url = self._validate_url(base_url)
        self.session = session or requests.Session()
        self.session.trust_env = False
        self.app_path = Path(app_path)

    @staticmethod
    def _validate_url(value: str) -> str:
        parsed = urlsplit(value.strip() if isinstance(value, str) else "")
        if parsed.scheme != "http" or parsed.username or parsed.password:
            raise ValueError("Voicebox leidžiamas tik vietinis HTTP adresas be prisijungimo duomenų.")
        if parsed.path not in ("", "/") or parsed.query or parsed.fragment:
            raise ValueError("Nurodykite tik Voicebox bazinį URL.")
        host = parsed.hostname
        if not host:
            raise ValueError("Voicebox URL neteisingas.")
        if host.casefold() != "localhost":
            try:
                if not ipaddress.ip_address(host).is_loopback:
                    raise ValueError("Voicebox jungtis leidžiama tik loopback adresu.")
            except ValueError as exc:
                raise ValueError("Voicebox jungtis leidžiama tik loopback adresu.") from exc
        return f"http://{parsed.netloc}".rstrip("/")

    def _get(self, path: str, timeout: float = 4) -> Any:
        try:
            response = self.session.get(
                self.base_url + path, timeout=timeout, allow_redirects=False
            )
            if 300 <= response.status_code < 400:
                raise VoiceboxError("Voicebox nukreipimas atmestas.")
            response.raise_for_status()
            data = response.json()
        except requests.RequestException as exc:
            raise VoiceboxError("Voicebox serveris nepasiekiamas.") from exc
        except ValueError as exc:
            raise VoiceboxError("Voicebox grąžino netinkamą JSON.") from exc
        if not isinstance(data, (dict, list)):
            raise VoiceboxError("Voicebox atsakymo struktūra netinkama.")
        return data

    def _post(self, path: str, payload: dict[str, Any], timeout: float = 15) -> dict[str, Any]:
        try:
            response = self.session.post(
                self.base_url + path,
                json=payload,
                headers={"X-Voicebox-Client-Id": "nova"},
                timeout=timeout,
                allow_redirects=False,
            )
            if 300 <= response.status_code < 400:
                raise VoiceboxError("Voicebox nukreipimas atmestas.")
            response.raise_for_status()
            data = response.json()
        except requests.RequestException as exc:
            raise VoiceboxError("Voicebox užklausa nepavyko; patikrink serverio būseną.") from exc
        except ValueError as exc:
            if isinstance(exc, VoiceboxError):
                raise
            raise VoiceboxError("Voicebox grąžino netinkamą JSON.") from exc
        if not isinstance(data, dict):
            raise VoiceboxError("Voicebox atsakymo struktūra netinkama.")
        return data

    def health(self) -> dict[str, Any]:
        return self._get("/health")

    def is_available(self) -> bool:
        try:
            self.health()
            return True
        except VoiceboxError:
            return False

    def ensure_running(self, timeout: float = 45) -> bool:
        """Start the installed desktop app on demand and wait for its loopback API."""
        if self.is_available():
            return True
        if os.name != "nt" or not self.app_path.is_file():
            return False

        running = False
        try:
            result = subprocess.run(
                ["tasklist", "/FI", "IMAGENAME eq voicebox.exe", "/FO", "CSV", "/NH"],
                capture_output=True, text=True, timeout=5, check=False,
            )
            running = "voicebox.exe" in (result.stdout or "").casefold()
        except (OSError, subprocess.SubprocessError):
            running = False

        if not running:
            flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(
                subprocess, "DETACHED_PROCESS", 0
            )
            try:
                subprocess.Popen(
                    [str(self.app_path)],
                    cwd=str(self.app_path.parent),
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=flags,
                )
            except OSError as exc:
                raise VoiceboxError("Nepavyko paleisti įdiegtos Voicebox programos.") from exc

        deadline = time.monotonic() + max(1.0, float(timeout))
        while time.monotonic() < deadline:
            if self.is_available():
                return True
            time.sleep(0.75)
        return False

    def list_profiles(self) -> dict[str, Any]:
        data = self._get("/profiles")
        return {"profiles": data} if isinstance(data, list) else data

    def model_status(self) -> dict[str, Any]:
        return self._get("/models/status")

    def _ensure_kokoro_loaded(self) -> None:
        status = self.model_status()
        models = status.get("models", [])
        model = next(
            (item for item in models if isinstance(item, dict)
             and item.get("model_name") == self.MODEL_NAME),
            None,
        )
        if model is None or not model.get("downloaded", False):
            raise VoiceboxError(
                "Voicebox Kokoro modelis neatsisiųstas. NOVA jo automatiškai neparsisiųs."
            )
        if not model.get("loaded", False):
            self._post("/models/load", {"model_name": self.MODEL_NAME}, timeout=120)

    def _wait_for_audio(self, generation_id: str, timeout: float) -> None:
        deadline = time.monotonic() + max(1.0, float(timeout))
        while time.monotonic() < deadline:
            try:
                response = self.session.get(
                    self.base_url + f"/audio/{generation_id}",
                    timeout=(3, 8),
                    allow_redirects=False,
                    stream=True,
                )
                try:
                    if 300 <= response.status_code < 400:
                        raise VoiceboxError("Voicebox audio nukreipimas atmestas.")
                    if response.status_code == 200:
                        content_type = str(response.headers.get("Content-Type", "")).casefold()
                        if content_type.startswith("audio/"):
                            return
                        raise VoiceboxError("Voicebox grąžino ne garso failą.")
                    if response.status_code not in (404, 409, 425):
                        response.raise_for_status()
                finally:
                    response.close()
            except requests.RequestException as exc:
                raise VoiceboxError("Nepavyko patikrinti Voicebox garso generavimo būsenos.") from exc
            time.sleep(0.4)
        raise VoiceboxError("Voicebox garso generavimas nebaigtas per nustatytą laiką.")

    def speak(
        self,
        text: str,
        profile: str = DEFAULT_PROFILE,
        language: str = DEFAULT_LANGUAGE,
        engine: str = DEFAULT_ENGINE,
        timeout: float = 45,
    ) -> dict[str, Any]:
        if not isinstance(text, str) or not text.strip() or len(text) > 10000:
            raise ValueError("Voicebox tekstas turi būti 1–10000 simbolių.")
        if language != "en" or engine != self.DEFAULT_ENGINE:
            raise VoiceboxError(
                "Šiame NOVA Voicebox profilyje įjungtas tik anglų kalbos Kokoro balsas. "
                "Lietuviškai kalbai naudok Edge TTS."
            )
        if not isinstance(profile, str) or not profile.strip() or len(profile) > 128:
            raise ValueError("Voicebox profilio pavadinimas neteisingas.")

        self._ensure_kokoro_loaded()
        data = self._post(
            "/speak",
            {
                "text": text.strip(),
                "profile": profile.strip(),
                "engine": engine,
                "language": language,
            },
            timeout=30,
        )
        generation_id = data.get("id")
        if not isinstance(generation_id, str) or not generation_id:
            raise VoiceboxError("Voicebox negrąžino generavimo ID.")

        self._wait_for_audio(generation_id, timeout)
        return {
            "generation_id": generation_id,
            "status": "completed",
            "profile": profile.strip(),
            "engine": engine,
            "language": language,
            "autoplay": True,
        }
