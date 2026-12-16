"""NOVA centralized AI engine with selectable Ollama/OpenJarvis backends."""
from __future__ import annotations

import os
from typing import Any, Mapping, Sequence

import requests

OLLAMA_URL = "http://localhost:11434/api/chat"
DEFAULT_MODEL = "gemma3:4b"
OPENJARVIS_URL = "http://127.0.0.1:8000"


class AIEngineError(RuntimeError):
    """Raised when an AI request fails."""


class AIEngine:
    """Single AI interface shared by NOVA chat and NOVA Learning Engine.

    Select the backend with NOVA_AI_BACKEND=ollama or openjarvis. The default
    remains Ollama to preserve the current NOVA behaviour until OpenJarvis has
    been configured and its local API server has been started.
    """

    def __init__(
        self,
        api_url: str = OLLAMA_URL,
        default_model: str = DEFAULT_MODEL,
        session: requests.Session | None = None,
        backend: str | None = None,
        openjarvis_base_url: str | None = None,
    ):
        self.api_url = api_url
        self.session = session or requests.Session()
        self.backend = (backend or os.getenv("NOVA_AI_BACKEND", "ollama")).strip().casefold()
        if self.backend not in {"ollama", "openjarvis"}:
            raise ValueError("NOVA_AI_BACKEND turi būti 'ollama' arba 'openjarvis'.")

        # OpenJarvis uses the model selected in the user's OpenJarvis config.
        # The environment variable makes the same choice explicit for NOVA's
        # two existing call sites (chat and learning engine).
        if self.backend == "openjarvis":
            self.default_model = os.getenv("NOVA_OPENJARVIS_MODEL", default_model).strip()
        else:
            self.default_model = os.getenv("NOVA_OLLAMA_MODEL", default_model).strip()

        self.openjarvis = None
        if self.backend == "openjarvis":
            from core.openjarvis_bridge import OpenJarvisBridge

            self.openjarvis = OpenJarvisBridge(
                base_url=openjarvis_base_url or os.getenv("NOVA_OPENJARVIS_URL", OPENJARVIS_URL),
                default_model=self.default_model,
            )

    def available_models(self) -> list[str]:
        """Return models available on the active backend."""
        if self.backend == "openjarvis":
            try:
                return self.openjarvis.list_models()
            except Exception as exc:
                raise AIEngineError(str(exc)) from exc

        try:
            response = self.session.get("http://localhost:11434/api/tags", timeout=8)
            response.raise_for_status()
            data = response.json()
        except requests.RequestException as exc:
            raise AIEngineError(f"Nepavyko gauti Ollama modelių: {exc}") from exc
        except ValueError as exc:
            raise AIEngineError("Ollama grąžino netinkamą modelių sąrašą.") from exc
        models = data.get("models", []) if isinstance(data, dict) else []
        return [item["name"] for item in models if isinstance(item, dict) and isinstance(item.get("name"), str)]

    def chat(
        self,
        messages: Sequence[Mapping[str, Any]],
        model: str | None = None,
        options: Mapping[str, Any] | None = None,
        timeout: int = 240,
    ) -> str:
        """Send a conversation to the configured AI backend."""
        if not messages:
            raise AIEngineError("AI užklausai nepateiktas joks pranešimas.")
        if timeout <= 0:
            raise ValueError("Timeout turi būti didesnis už nulį.")

        prepared_messages: list[dict[str, str]] = []
        for message in messages:
            if not isinstance(message, Mapping):
                raise AIEngineError("Netinkamas pokalbio pranešimo formatas.")
            role = message.get("role")
            content = message.get("content")
            if role not in ("system", "user", "assistant"):
                raise AIEngineError("Pranešime nurodytas nepalaikomas vaidmuo.")
            if not isinstance(content, str):
                raise AIEngineError("Pranešimo turinys turi būti tekstas.")
            prepared_messages.append({"role": role, "content": content})

        if self.backend == "openjarvis":
            opts = dict(options or {})
            temperature = opts.get("temperature", 0.3)
            # Ollama's num_predict maps to the OpenAI-compatible max_tokens field.
            max_tokens = opts.get("num_predict", opts.get("max_tokens", 700))
            try:
                return self.openjarvis.chat(
                    messages=prepared_messages,
                    model=model or self.default_model,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    timeout=timeout,
                )
            except Exception as exc:
                from core.openjarvis_bridge import OpenJarvisError
                if isinstance(exc, OpenJarvisError):
                    raise AIEngineError(str(exc)) from exc
                raise AIEngineError(f"OpenJarvis AI užklausa nepavyko: {exc}") from exc

        payload: dict[str, Any] = {
            "model": model or self.default_model,
            "messages": prepared_messages,
            "stream": False,
        }
        if options is not None:
            payload["options"] = dict(options)

        try:
            response = self.session.post(self.api_url, json=payload, timeout=timeout)
            response.raise_for_status()
        except requests.Timeout as exc:
            raise AIEngineError(
                f"Ollama atsakymas užtruko ilgiau nei {timeout} sekundžių."
            ) from exc
        except requests.ConnectionError as exc:
            raise AIEngineError(
                "Nepavyko prisijungti prie Ollama. Patikrink, ar ji paleista."
            ) from exc
        except requests.RequestException as exc:
            raise AIEngineError(f"AI užklausa nepavyko: {exc}") from exc

        try:
            data = response.json()
        except ValueError as exc:
            raise AIEngineError("Ollama grąžino netinkamą atsakymo formatą.") from exc
        if not isinstance(data, dict):
            raise AIEngineError("Gautas netinkamas AI atsakymo formatas.")
        message = data.get("message")
        if not isinstance(message, dict):
            raise AIEngineError("AI atsakyme trūksta pranešimo.")
        content = message.get("content")
        if not isinstance(content, str) or not content.strip():
            raise AIEngineError("AI modelis nepateikė atsakymo.")
        return content.strip()
