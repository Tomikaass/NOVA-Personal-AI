"""Secure local HTTP bridge to the OpenJarvis API server.

Only loopback HTTP addresses are accepted. Model names are resolved from the
running OpenJarvis server instead of a hard-coded local model allowlist.
"""
from __future__ import annotations

import ipaddress
import re
import time
import json
from urllib.parse import urlsplit
from typing import Any, Mapping, Sequence

import requests

DEFAULT_BASE_URL = "http://127.0.0.1:8000"
DEFAULT_MODEL = "gemma3:4b"
_MODEL_CACHE_SECONDS = 15.0


class OpenJarvisError(RuntimeError):
    """OpenJarvis communication or response error."""


class OpenJarvisBridge:
    """Client for a local OpenJarvis OpenAI-compatible API server."""

    def __init__(
        self,
        base_url: str = DEFAULT_BASE_URL,
        default_model: str = DEFAULT_MODEL,
        session: requests.Session | None = None,
    ):
        self.base_url = self._validate_url(base_url)
        self.default_model = default_model
        self.session = session or requests.Session()
        # Do not route a local-only API call through a configured HTTP proxy.
        self.session.trust_env = False
        self._models_cache: list[str] = []
        self._models_cache_at = 0.0

    @staticmethod
    def _validate_url(base_url: str) -> str:
        if not isinstance(base_url, str) or not base_url.strip():
            raise ValueError("Nenurodytas OpenJarvis serverio URL adresas.")

        parsed = urlsplit(base_url.strip())
        if parsed.scheme != "http":
            raise ValueError("OpenJarvis jungčiai leidžiamas tik vietinis HTTP adresas.")
        if parsed.username or parsed.password:
            raise ValueError("Prisijungimo duomenų URL adrese naudoti negalima.")
        if parsed.query or parsed.fragment or parsed.path not in ("", "/"):
            raise ValueError("Nurodykite tik bazinį OpenJarvis serverio adresą.")

        hostname = parsed.hostname
        if not hostname:
            raise ValueError("Nenurodytas OpenJarvis serverio adresas.")

        if hostname.casefold() != "localhost":
            try:
                address = ipaddress.ip_address(hostname)
            except ValueError as exc:
                raise ValueError(
                    "Saugumo sumetimais leidžiami tik localhost arba loopback IP adresai."
                ) from exc
            if not address.is_loopback:
                raise ValueError(
                    "Saugumo sumetimais leidžiami tik localhost arba loopback IP adresai."
                )

        try:
            port = parsed.port
        except ValueError as exc:
            raise ValueError("Nurodytas netinkamas serverio prievadas.") from exc
        if port is not None and not 1 <= port <= 65535:
            raise ValueError("Serverio prievadas turi būti nuo 1 iki 65535.")

        return f"http://{parsed.netloc}".rstrip("/")

    @staticmethod
    def _check_response(response: requests.Response) -> None:
        if 300 <= response.status_code < 400:
            raise OpenJarvisError(
                "OpenJarvis API bandė nukreipti užklausą kitu adresu; nukreipimas atmestas."
            )
        response.raise_for_status()

    def health(self, timeout: int = 5) -> bool:
        try:
            response = self.session.get(
                f"{self.base_url}/health",
                timeout=timeout,
                allow_redirects=False,
            )
            self._check_response(response)
            data = response.json()
        except (requests.RequestException, ValueError, OpenJarvisError):
            return False
        return isinstance(data, dict) and data.get("status") == "ok"

    def list_models(self, timeout: int = 10, force_refresh: bool = False) -> list[str]:
        now = time.monotonic()
        if (
            not force_refresh
            and self._models_cache
            and now - self._models_cache_at < _MODEL_CACHE_SECONDS
        ):
            return list(self._models_cache)

        try:
            response = self.session.get(
                f"{self.base_url}/v1/models",
                timeout=timeout,
                allow_redirects=False,
            )
            self._check_response(response)
            data = response.json()
        except requests.Timeout as exc:
            raise OpenJarvisError(
                "OpenJarvis modelių sąrašo užklausa užtruko per ilgai."
            ) from exc
        except requests.RequestException as exc:
            raise OpenJarvisError(
                f"Nepavyko gauti OpenJarvis modelių: {exc}"
            ) from exc
        except ValueError as exc:
            raise OpenJarvisError(
                "OpenJarvis grąžino netinkamą modelių sąrašo formatą."
            ) from exc

        if not isinstance(data, dict) or not isinstance(data.get("data"), list):
            raise OpenJarvisError("OpenJarvis modelių atsakyme nėra tinkamo 'data' sąrašo.")

        models = [
            item["id"]
            for item in data["data"]
            if isinstance(item, dict)
            and isinstance(item.get("id"), str)
            and item["id"].strip()
        ]
        self._models_cache = models
        self._models_cache_at = now
        return list(models)


    def recent_traces(self, limit: int = 20, timeout: int = 8) -> list[dict[str, Any]]:
        """Return recent OpenJarvis traces for local verification.

        The endpoint is read-only. Only well-formed trace dictionaries are
        returned; malformed responses raise OpenJarvisError.
        """
        if not 1 <= int(limit) <= 100:
            raise ValueError("Trace limit turi būti nuo 1 iki 100.")
        try:
            response = self.session.get(
                f"{self.base_url}/v1/traces?limit={int(limit)}",
                timeout=timeout,
                allow_redirects=False,
            )
            self._check_response(response)
            data = response.json()
        except requests.Timeout as exc:
            raise OpenJarvisError("OpenJarvis Trace užklausa užtruko per ilgai.") from exc
        except requests.RequestException as exc:
            raise OpenJarvisError(f"Nepavyko gauti OpenJarvis Trace įrašų: {exc}") from exc
        except ValueError as exc:
            raise OpenJarvisError("OpenJarvis Trace grąžino netinkamą JSON formatą.") from exc

        traces = data.get("traces") if isinstance(data, dict) else None
        if not isinstance(traces, list):
            raise OpenJarvisError("OpenJarvis Trace atsakyme nėra 'traces' sąrašo.")
        return [item for item in traces if isinstance(item, dict)]

    def recent_trace_ids(self, limit: int = 50, timeout: int = 8) -> set[str]:
        """Capture trace IDs before a request so old traces cannot be reused."""
        return {
            trace_id
            for trace in self.recent_traces(limit=limit, timeout=timeout)
            if isinstance((trace_id := trace.get("id")), str) and trace_id
        }

    def find_calculator_result(
        self,
        expression: str,
        excluded_trace_ids: set[str] | None = None,
        limit: int = 100,
        timeout: int = 8,
        attempts: int = 24,
        poll_interval: float = 0.5,
    ) -> dict[str, Any] | None:
        """Find a fresh successful calculator call matching the expression.

        A new trace ID plus an exact calculator-argument match is the primary
        correlation. The human-readable trace query is deliberately not used
        as a gate: OpenJarvis versions may normalize or shorten that field.
        """
        from core.verified_tool_results import normalize_expression

        expected_expression = normalize_expression(expression)
        excluded = excluded_trace_ids or set()
        attempts = max(1, min(int(attempts), 40))
        limit = max(1, min(int(limit), 100))

        for attempt in range(attempts):
            for trace in self.recent_traces(limit=limit, timeout=timeout):
                trace_id = trace.get("id")
                # Require a unique, fresh trace so an older result cannot be reused.
                if not isinstance(trace_id, str) or not trace_id or trace_id in excluded:
                    continue
                if str(trace.get("agent", "")).casefold() != "orchestrator":
                    continue

                steps = trace.get("steps", [])
                if not isinstance(steps, list):
                    continue
                for step in steps:
                    if not isinstance(step, dict) or step.get("step_type") != "tool_call":
                        continue
                    step_input = step.get("input")
                    step_output = step.get("output")
                    if not isinstance(step_input, dict) or not isinstance(step_output, dict):
                        continue
                    tool_name = str(step_input.get("tool", "")).casefold()
                    success = step_output.get("success") is True or str(step_output.get("success", "")).casefold() == "true"
                    if tool_name != "calculator" or not success:
                        continue

                    arguments = step_input.get("arguments", {})
                    if isinstance(arguments, str):
                        try:
                            arguments = json.loads(arguments)
                        except (TypeError, json.JSONDecodeError):
                            continue
                    if not isinstance(arguments, dict):
                        continue
                    tool_expression = arguments.get("expression")
                    if not isinstance(tool_expression, str):
                        continue
                    if normalize_expression(tool_expression) != expected_expression:
                        continue

                    result = step_output.get("result")
                    if result is None:
                        continue
                    return {
                        "trace_id": trace_id,
                        "agent": trace.get("agent"),
                        "tool": "calculator",
                        "expression": tool_expression,
                        "result": result,
                    }

            if attempt + 1 < attempts:
                time.sleep(max(0.0, float(poll_interval)))
        return None

    def chat(
        self,
        messages: Sequence[Mapping[str, Any]],
        model: str | None = None,
        temperature: float = 0.2,
        max_tokens: int = 700,
        timeout: int = 180,
    ) -> str:
        if isinstance(messages, (str, bytes)) or not messages:
            raise OpenJarvisError("Pokalbio pranešimai nepateikti.")
        if timeout <= 0 or max_tokens <= 0:
            raise ValueError("Timeout ir max_tokens turi būti teigiami.")
        if not isinstance(temperature, (int, float)) or not 0 <= temperature <= 2:
            raise ValueError("Temperature turi būti nuo 0 iki 2.")

        prepared_messages: list[dict[str, str]] = []
        for message in messages:
            if not isinstance(message, Mapping):
                raise OpenJarvisError("Netinkamas pranešimo formatas.")
            role = message.get("role")
            content = message.get("content")
            if role not in ("system", "user", "assistant"):
                raise OpenJarvisError("Nepalaikomas pranešimo vaidmuo.")
            if not isinstance(content, str):
                raise OpenJarvisError("Pranešimo turinys turi būti tekstas.")
            prepared_messages.append({"role": role, "content": content})

        selected_model = (model or self.default_model).strip()
        if not selected_model:
            raise OpenJarvisError("Nenurodytas AI modelis.")

        available_models = self.list_models(timeout=min(timeout, 10))
        if selected_model not in available_models:
            available = ", ".join(available_models) if available_models else "(sąrašas tuščias)"
            raise OpenJarvisError(
                f"Modelis '{selected_model}' nerastas OpenJarvis modelių sąraše. "
                f"Pasiekiami modeliai: {available}. Patikrink 'ollama list' ir OpenJarvis konfigūraciją."
            )

        payload = {
            "model": selected_model,
            "messages": prepared_messages,
            "temperature": float(temperature),
            "max_tokens": int(max_tokens),
            "stream": False,
        }

        try:
            response = self.session.post(
                f"{self.base_url}/v1/chat/completions",
                json=payload,
                headers={"X-OpenJarvis-Respect-Max-Tokens": "1"},
                timeout=timeout,
                allow_redirects=False,
            )
            self._check_response(response)
        except requests.Timeout as exc:
            raise OpenJarvisError(
                f"OpenJarvis atsakymas užtruko ilgiau nei {timeout} sekundžių."
            ) from exc
        except requests.ConnectionError as exc:
            raise OpenJarvisError(
                "Nepavyko prisijungti prie OpenJarvis API. Patikrink, ar serveris paleistas."
            ) from exc
        except requests.RequestException as exc:
            raise OpenJarvisError(f"OpenJarvis užklausa nepavyko: {exc}") from exc

        try:
            data = response.json()
        except ValueError as exc:
            raise OpenJarvisError("OpenJarvis grąžino netinkamą atsakymo formatą.") from exc

        if not isinstance(data, dict):
            raise OpenJarvisError("OpenJarvis grąžino netinkamą atsakymo struktūrą.")
        choices = data.get("choices")
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            raise OpenJarvisError("OpenJarvis nepateikė atsakymo pasirinkimo.")
        message = choices[0].get("message")
        if not isinstance(message, dict):
            raise OpenJarvisError("OpenJarvis atsakyme trūksta pranešimo.")
        content = message.get("content")
        if not isinstance(content, str) or not content.strip():
            raise OpenJarvisError("OpenJarvis nepateikė tekstinio atsakymo.")
        return content.strip()
