"""Deterministic OpenJarvis research tool runner.

This script is executed with the OpenJarvis project's own ``uv`` environment.
It invokes SkillTool, web_search, and browser_navigate through the configured
OpenJarvis ToolExecutor; it does not ask the language model to decide whether
to call tools.

Input: one JSON object on stdin with ``topic`` and ``query``.
Output: one JSON object on a line prefixed with RESULT_PREFIX.
"""
from __future__ import annotations

import ipaddress
import json
import os
import re
import sys
import uuid
from urllib.parse import urlsplit

RESULT_PREFIX = "NOVA_RESEARCH_RESULT="
SKILL_NAME = "research-official-sources"
SKILL_TOOL_NAME = f"skill_{SKILL_NAME}"


def _tool_call(executor, name: str, arguments: dict):
    from openjarvis.core.types import ToolCall

    call = ToolCall(
        id=f"nova_{name}_{uuid.uuid4().hex[:12]}",
        name=name,
        arguments=json.dumps(arguments, ensure_ascii=False),
    )
    return executor.execute(call)


def _result_success(result) -> bool:
    return bool(getattr(result, "success", False))


def _result_text(result) -> str:
    for attr in ("content", "result", "output", "message"):
        value = getattr(result, attr, None)
        if isinstance(value, str) and value.strip():
            return value.strip()
        if isinstance(value, (dict, list)):
            return json.dumps(value, ensure_ascii=False)
    return str(result).strip()


def _extract_urls(text: str) -> list[str]:
    urls: list[str] = []
    seen: set[str] = set()
    for match in re.findall(r'https://[^\s<>"\'`]+', str(text or "")):
        url = match.rstrip(".,;:!?)]}\u00bb\u201d\u2019")
        if url in seen or not _is_public_https(url):
            continue
        seen.add(url)
        urls.append(url)
    return urls


def _is_public_https(url: str) -> bool:
    try:
        parsed = urlsplit(url)
        if parsed.scheme.casefold() != "https" or not parsed.hostname:
            return False
        if parsed.username or parsed.password:
            return False
        host = parsed.hostname.casefold().rstrip(".")
        if host == "localhost" or host.endswith(".localhost"):
            return False
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            return True
        return address.is_global
    except ValueError:
        return False


def _choose_url(urls: list[str], topic: str) -> str:
    if not urls:
        raise RuntimeError("Paieškos rezultate nerasta tinkamo HTTPS URL.")
    topic_folded = topic.casefold()
    if "openjarvis" in topic_folded or "open-jarvis" in topic_folded:
        for url in urls:
            parsed = urlsplit(url)
            host = (parsed.hostname or "").casefold()
            path = parsed.path.casefold()
            if host == "open-jarvis.github.io" and path.startswith("/openjarvis/"):
                return url
            if host == "github.com" and path.startswith("/open-jarvis/openjarvis"):
                return url
        raise RuntimeError(
            "Paieška nepateikė oficialaus OpenJarvis dokumentacijos arba projekto GitHub URL."
        )
    return urls[0]


def _run(payload: dict) -> dict:
    topic = str(payload.get("topic", "")).strip()
    query = str(payload.get("query", "")).strip()
    if not topic or not query:
        raise ValueError("Reikia nurodyti topic ir query.")

    # Use the same configured system composition and security policy as the
    # OpenJarvis CLI/server, but execute the required tools explicitly.
    try:
        from openjarvis.system import SystemBuilder
    except ImportError:
        from openjarvis.system.builder import SystemBuilder

    engine = os.environ.get("NOVA_OPENJARVIS_ENGINE", "ollama")
    model = os.environ.get("NOVA_OPENJARVIS_MODEL", "qwen3:4b-instruct")
    builder = (
        SystemBuilder()
        .engine(engine)
        .model(model)
        .agent("orchestrator")
        .tools(["web_search", "browser_navigate"])
    )
    system = builder.build()
    try:
        executor = getattr(system, "tool_executor", None)
        if executor is None:
            raise RuntimeError("OpenJarvis SystemBuilder nesukūrė ToolExecutor.")

        available_specs = executor.available_tools()
        available_names = {
            str(getattr(spec, "name", "")) for spec in available_specs
        }
        if "web_search" not in available_names:
            raise RuntimeError("ToolExecutor neturi web_search įrankio.")
        if "browser_navigate" not in available_names:
            raise RuntimeError("ToolExecutor neturi browser_navigate įrankio.")

        skill_used = False
        skill_error = ""
        search_text = ""
        search_method = ""
        selected_url = ""

        if SKILL_TOOL_NAME in available_names:
            try:
                skill_result = _tool_call(
                    executor, SKILL_TOOL_NAME, {"query": query}
                )
                if _result_success(skill_result):
                    search_text = _result_text(skill_result)
                    if search_text:
                        skill_used = True
                        search_method = "research-official-sources SkillTool"
                else:
                    skill_error = _result_text(skill_result) or "SkillTool success=false."
            except Exception as exc:
                skill_error = f"SkillTool klaida: {type(exc).__name__}: {exc}"
        else:
            skill_error = f"ToolExecutor neturi {SKILL_TOOL_NAME} įrankio."

        # A Skill can execute successfully yet return no usable URL (for
        # example, only instructions/snippets or results from unrelated
        # domains). Validate relevance before deciding that discovery worked.
        if search_text:
            try:
                selected_url = _choose_url(_extract_urls(search_text), topic)
            except RuntimeError as exc:
                skill_error = (
                    f"SkillTool vykdymas pavyko, bet jo paieškos rezultatas neturėjo "
                    f"tinkamo šaltinio URL: {exc}"
                )
                selected_url = ""

        # Deterministic fallback through the same ToolExecutor, never an LLM
        # tool-call request. Fall back not only when the Skill fails, but also
        # when it succeeds technically while producing no acceptable URL.
        if not selected_url:
            search_result = _tool_call(executor, "web_search", {"query": query})
            if not _result_success(search_result):
                raise RuntimeError(
                    "Research Skill nepavyko arba nepateikė tinkamo URL ("
                    + (skill_error or "nepatvirtinta")
                    + "); tiesioginė web_search taip pat nepavyko: "
                    + (_result_text(search_result) or "success=false")
                )
            fallback_text = _result_text(search_result)
            if not fallback_text:
                raise RuntimeError("Tiesioginis web_search grąžino tuščią rezultatą.")
            # Keep the successful fallback search as the source of URL
            # candidates. Do not let an invalid Skill snippet hide it.
            search_text = fallback_text
            selected_url = _choose_url(_extract_urls(search_text), topic)
            search_method = (
                "tiesioginis web_search atsarginis kelias"
                if not skill_used
                else "tiesioginis web_search atsarginis kelias (SkillTool nepateikė tinkamo URL)"
            )
        elif not search_method:
            search_method = "research-official-sources SkillTool"

        page_result = _tool_call(
            executor,
            "browser_navigate",
            {"url": selected_url, "wait_for": "domcontentloaded"},
        )
        if not _result_success(page_result):
            raise RuntimeError(
                "browser_navigate nepavyko: "
                + (_result_text(page_result) or "success=false")
            )
        page_text = _result_text(page_result)
        if len(page_text) < 100:
            raise RuntimeError("browser_navigate grąžino per mažai puslapio teksto.")

        return {
            "ok": True,
            "topic": topic,
            "query": query,
            "skill_used": skill_used,
            "skill_error": skill_error,
            "search_method": search_method,
            "search_text": search_text[:16000],
            "selected_url": selected_url,
            "page_text": page_text[:30000],
            "page_title": page_text.splitlines()[0].split(":", 1)[-1].strip()
            if page_text.splitlines() and page_text.splitlines()[0].casefold().startswith("title:")
            else "Puslapio pavadinimas negrąžintas",
            "page_is_truncated": "[Content truncated]" in page_text or "[content truncated]" in page_text.casefold(),
        }
    finally:
        close = getattr(system, "close", None)
        if callable(close):
            try:
                close()
            except Exception:
                pass


def main() -> int:
    try:
        payload = json.load(sys.stdin)
        result = _run(payload)
        code = 0
    except Exception as exc:
        result = {
            "ok": False,
            "error": f"{type(exc).__name__}: {exc}",
        }
        code = 1
    print(RESULT_PREFIX + json.dumps(result, ensure_ascii=False), flush=True)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
