"""Evidence-first deterministic research workflow for NOVA.

Tool execution is delegated to a helper process running inside the installed
OpenJarvis project environment. The helper invokes SkillTool/web_search and
browser_navigate directly through OpenJarvis ToolExecutor. The language model
is used only to analyze the retrieved page, never to decide whether a tool
should run.
"""
from __future__ import annotations

import ipaddress
import json
import os
import re
import shutil
import subprocess
import time
import unicodedata
from pathlib import Path
from typing import Any, Callable, TYPE_CHECKING
from urllib.parse import urlsplit


if TYPE_CHECKING:
    from core.ai_engine import AIEngine


class ResearchOrchestratorError(RuntimeError):
    """Raised when a research stage cannot be completed and verified."""


class ResearchOrchestrator:
    MAX_PAGE_CHARS = 12_000
    MAX_EVIDENCE_SEGMENTS = 120
    MAX_EVIDENCE_SEGMENT_CHARS = 420
    RUNNER_PREFIX = "NOVA_RESEARCH_RESULT="

    def __init__(
        self,
        engine: "AIEngine | None" = None,
        default_model: str | None = None,
        tool_runner: Callable[[str, str], dict[str, Any]] | None = None,
    ) -> None:
        if engine is None:
            from core.ai_engine import AIEngine, DEFAULT_MODEL, OLLAMA_URL
            engine = AIEngine(
                api_url=OLLAMA_URL,
                default_model=(default_model or os.getenv("NOVA_OPENJARVIS_MODEL") or DEFAULT_MODEL),
            )
        self.engine = engine
        self.bridge = getattr(self.engine, "openjarvis", None)
        if self.engine.backend != "openjarvis" or self.bridge is None:
            raise ResearchOrchestratorError(
                "NOVA Research Orchestrator reikalauja NOVA_AI_BACKEND=openjarvis."
            )
        self._tool_runner = tool_runner or self._run_openjarvis_tools

    def run(self, topic: str, instructions: str = "") -> str:
        topic = str(topic or "").strip()
        if not topic:
            raise ResearchOrchestratorError("Nenurodyta tyrimo tema.")
        if not self.bridge.health():
            raise ResearchOrchestratorError(
                "OpenJarvis API nepasiekiamas; patikrink http://127.0.0.1:8000/health."
            )

        query = self._build_search_query(topic, instructions)
        try:
            result = self._tool_runner(topic, query)
        except Exception as exc:
            raise ResearchOrchestratorError(f"OpenJarvis įrankių vykdymas nepavyko: {exc}") from exc
        if not isinstance(result, dict) or not result.get("ok"):
            error = result.get("error", "OpenJarvis įrankių vykdymas nepateikė rezultato.") if isinstance(result, dict) else "Netinkamas runner atsakymas."
            raise ResearchOrchestratorError(str(error))

        page_text = str(result.get("page_text", "")).strip()
        selected_url = str(result.get("selected_url", "")).strip()
        if len(page_text) < 100:
            raise ResearchOrchestratorError("Gautas puslapio tekstas per trumpas; išvadų neteikiu.")
        if not self._is_safe_public_https_url(selected_url):
            raise ResearchOrchestratorError("Runner grąžino neleistiną arba nesaugų šaltinio URL.")
        # Re-validate the topic-specific source policy in NOVA itself; the
        # helper process is not the sole authority for URL acceptance.
        self._choose_url([selected_url], topic)

        page_title = str(result.get("page_title") or self._extract_title(page_text))
        page_is_truncated = bool(result.get("page_is_truncated")) or (
            "[Content truncated]" in page_text or "[content truncated]" in page_text.casefold()
        )
        analysis_source = page_text[: self.MAX_PAGE_CHARS]
        analysis = self._analyze_page(topic, selected_url, analysis_source, instructions)
        # Validate against the exact same page-text slice that the model saw,
        # so evidence IDs remain stable even when the browser output is capped.
        validated_claims = self._validate_claims(analysis, analysis_source)

        return self._format_report(
            topic=topic,
            search_query=query,
            selected_url=selected_url,
            page_title=page_title,
            claims=validated_claims,
            skill_used=bool(result.get("skill_used")),
            skill_error=str(result.get("skill_error", "")),
            search_method=str(result.get("search_method", "OpenJarvis ToolExecutor")),
            page_is_truncated=page_is_truncated,
            page_text_was_capped=len(page_text) > self.MAX_PAGE_CHARS,
        )

    @staticmethod
    def _build_search_query(topic: str, instructions: str = "") -> str:
        """Build a concise discovery query; keep analysis instructions out of search.

        The GUI supplies a default instruction paragraph (official sources, exact
        quotes, do not invent URLs). Appending that prose to a site-restricted
        search query can make providers return no URL-bearing result. These
        instructions are still passed separately to the page-analysis LLM.
        """
        topic_norm = str(topic or "").casefold()
        if ("openjarvis" in topic_norm or "open-jarvis" in topic_norm) and "skill" in topic_norm:
            return "site:open-jarvis.github.io/OpenJarvis/user-guide/skills/ SkillManager SkillTool"
        return f"{str(topic or '').strip()} official documentation primary sources"

    def _run_openjarvis_tools(self, topic: str, query: str) -> dict[str, Any]:
        source_root = self._resolve_openjarvis_source()
        uv = self._resolve_uv()
        runner = Path(__file__).with_name("openjarvis_research_runner.py")
        if not source_root.is_dir():
            return {"ok": False, "error": f"OpenJarvis projekto katalogas nerastas: {source_root}"}
        if not (source_root / "pyproject.toml").is_file():
            return {"ok": False, "error": f"Nerastas pyproject.toml kataloge: {source_root}"}
        if not runner.is_file():
            return {"ok": False, "error": f"Nerastas OpenJarvis runner failas: {runner}"}

        env = os.environ.copy()
        # The helper must run in OpenJarvis' uv environment, not inherit NOVA's
        # activated virtualenv.
        env.pop("VIRTUAL_ENV", None)
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        env["NOVA_OPENJARVIS_ENGINE"] = env.get("NOVA_OPENJARVIS_ENGINE", "ollama")
        env["NOVA_OPENJARVIS_MODEL"] = env.get("NOVA_OPENJARVIS_MODEL", "qwen3:4b-instruct")

        request = json.dumps({"topic": topic, "query": query}, ensure_ascii=False)
        command = [uv, "run", "python", str(runner)]
        try:
            completed = subprocess.run(
                command,
                input=request,
                cwd=str(source_root),
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=300,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            return {"ok": False, "error": "OpenJarvis deterministinis įrankių vykdymas viršijo 300 sekundžių."}
        except OSError as exc:
            return {"ok": False, "error": f"Nepavyko paleisti OpenJarvis runner: {exc}"}

        parsed = self._parse_runner_stdout(completed.stdout)
        if parsed is None:
            stderr = (completed.stderr or "").strip()
            stdout = (completed.stdout or "").strip()
            detail = stderr[-2500:] or stdout[-1000:] or f"Proceso kodas: {completed.returncode}"
            return {"ok": False, "error": f"OpenJarvis runner nepateikė struktūruoto rezultato. {detail}"}
        if completed.returncode != 0 and parsed.get("ok"):
            parsed["ok"] = False
            parsed["error"] = f"Runner baigėsi su kodu {completed.returncode}, nors grąžino ok=true."
        return parsed

    @staticmethod
    def _resolve_openjarvis_source() -> Path:
        configured = os.getenv("NOVA_OPENJARVIS_SOURCE")
        if configured:
            return Path(configured).expanduser().resolve()
        local_app_data = os.getenv("LOCALAPPDATA")
        if local_app_data:
            return (Path(local_app_data) / "OpenJarvis" / "src").resolve()
        return (Path.home() / "AppData" / "Local" / "OpenJarvis" / "src").resolve()

    @staticmethod
    def _resolve_uv() -> str:
        configured = os.getenv("NOVA_OPENJARVIS_UV")
        if configured and Path(configured).is_file():
            return str(Path(configured).resolve())
        found = shutil.which("uv")
        if found:
            return found
        candidates = [
            Path.home() / ".local" / "bin" / "uv.exe",
            Path.home() / ".cargo" / "bin" / "uv.exe",
        ]
        for candidate in candidates:
            if candidate.is_file():
                return str(candidate)
        raise FileNotFoundError(
            "Nerastas uv. Nustatyk NOVA_OPENJARVIS_UV arba įdiek uv į PATH."
        )

    @classmethod
    def _parse_runner_stdout(cls, stdout: str) -> dict[str, Any] | None:
        for line in reversed(str(stdout or "").splitlines()):
            if line.startswith(cls.RUNNER_PREFIX):
                try:
                    payload = json.loads(line[len(cls.RUNNER_PREFIX):])
                except json.JSONDecodeError:
                    return None
                return payload if isinstance(payload, dict) else None
        return None

    @staticmethod
    def _extract_urls(text: str) -> list[str]:
        found: list[str] = []
        seen: set[str] = set()
        for match in re.findall(r'https://[^\s<>"\'`]+', str(text or "")):
            url = match.rstrip(".,;:!?)]}\u00bb\u201d\u2019")
            if url in seen or not ResearchOrchestrator._is_safe_public_https_url(url):
                continue
            seen.add(url)
            found.append(url)
        return found

    @staticmethod
    def _choose_url(urls: list[str], topic: str) -> str:
        if not urls:
            raise ResearchOrchestratorError("Paieška nepateikė tinkamo HTTPS URL.")
        if "openjarvis" in topic.casefold() or "open-jarvis" in topic.casefold():
            for url in urls:
                parsed = urlsplit(url)
                host = (parsed.hostname or "").casefold()
                path = parsed.path.casefold()
                if host == "open-jarvis.github.io" and path.startswith("/openjarvis/"):
                    return url
                if host == "github.com" and path.startswith("/open-jarvis/openjarvis"):
                    return url
            raise ResearchOrchestratorError(
                "Paieška nepateikė patvirtinto OpenJarvis dokumentacijos arba oficialios projekto GitHub saugyklos URL."
            )
        return urls[0]

    @staticmethod
    def _is_safe_public_https_url(url: str) -> bool:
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

    @classmethod
    def _build_evidence_segments(cls, page_text: str) -> list[dict[str, str]]:
        """Split retrieved page text into stable, verbatim evidence segments.

        The LLM returns segment IDs instead of copying quotations. NOVA then
        inserts the original source text itself, avoiding quote transcription
        errors from small local models.
        """
        segments: list[dict[str, str]] = []
        for raw_line in str(page_text or "").splitlines():
            line = raw_line.strip()
            if not line:
                continue
            if len(line) <= cls.MAX_EVIDENCE_SEGMENT_CHARS:
                chunks = [line]
            else:
                # Split long navigation/content lines on word boundaries while
                # preserving the text characters inside each emitted chunk.
                chunks = []
                remainder = line
                while len(remainder) > cls.MAX_EVIDENCE_SEGMENT_CHARS:
                    split_at = remainder.rfind(" ", 0, cls.MAX_EVIDENCE_SEGMENT_CHARS + 1)
                    if split_at < cls.MAX_EVIDENCE_SEGMENT_CHARS // 2:
                        split_at = cls.MAX_EVIDENCE_SEGMENT_CHARS
                    chunks.append(remainder[:split_at].strip())
                    remainder = remainder[split_at:].strip()
                if remainder:
                    chunks.append(remainder)
            for chunk in chunks:
                if not chunk:
                    continue
                segments.append({"id": f"E{len(segments) + 1:03d}", "text": chunk})
                if len(segments) >= cls.MAX_EVIDENCE_SEGMENTS:
                    return segments
        return segments

    def _analyze_page(self, topic: str, url: str, page_text: str, instructions: str) -> str:
        segments = self._build_evidence_segments(page_text)
        evidence_block = "\n".join(
            f"[{item['id']}] {item['text']}" for item in segments
        )
        system = (
            "Tu esi griežtas šaltinio įrodymų analizatorius. Naudok tik pateiktus EVIDENCE SEGMENTS. "
            "Grąžink tik validų JSON objektą be Markdown kodo bloko: "
            '{"claims":[{"component":"...","claim":"...",'
            '"evidence_ids":["E002"],"status":"SUPPORTED"}]}. '
            "Nekopijuok citatų ir nekurk naujų ID. Kiekvienam SUPPORTED teiginiui nurodyk "
            "1–3 egzistuojančius evidence_ids, kurių tekstas tiesiogiai pagrindžia teiginį. "
            "Jei tinkamo segmento nėra, naudok status=UNSUPPORTED ir evidence_ids=[]. "
            "Nepateik daugiau kaip 4 teiginių. Teiginys turi būti siauras ir neplatesnis už įrodymą."
        )
        user = (
            f"Tyrimo tema: {topic}\nPapildomos sąlygos: {instructions or 'Nėra'}\n"
            f"Šaltinio URL: {url}\n\nEVIDENCE SEGMENTS BEGIN\n{evidence_block}"
            "\nEVIDENCE SEGMENTS END\n\n"
            "Ištrauk iki keturių svarbiausių su tema susijusių faktų. Grąžink tik ID, "
            "o ne citatų tekstą. Nenaudok segmentų, kurie nepagrindžia teiginio."
        )
        try:
            return self.engine.chat(
                messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                options={"temperature": 0.0, "num_predict": 500},
                timeout=240,
            )
        except Exception as exc:
            raise ResearchOrchestratorError(f"LLM puslapio analizė nepavyko: {exc}") from exc

    @staticmethod
    def _parse_json(text: str) -> dict[str, Any]:
        raw = str(text or "").strip()
        if raw.startswith("```"):
            raw = re.sub(r"^```(?:json)?\s*", "", raw, flags=re.IGNORECASE)
            raw = re.sub(r"\s*```$", "", raw)
        try:
            data = json.loads(raw)
            return data if isinstance(data, dict) else {}
        except json.JSONDecodeError:
            start = raw.find("{")
            if start < 0:
                return {}
            try:
                data, _ = json.JSONDecoder().raw_decode(raw[start:])
                return data if isinstance(data, dict) else {}
            except json.JSONDecodeError:
                return {}

    @staticmethod
    def _normalize_evidence(text: str) -> str:
        normalized = unicodedata.normalize("NFKC", str(text or ""))
        return " ".join(normalized.split())

    @classmethod
    def _validate_claims(cls, analysis: str, page_text: str) -> list[dict[str, str]]:
        claims = cls._parse_json(analysis).get("claims", [])
        if not isinstance(claims, list):
            return []
        segments = cls._build_evidence_segments(page_text)
        segment_map = {item["id"]: item["text"] for item in segments}
        normalized_page = cls._normalize_evidence(page_text)
        validated: list[dict[str, str]] = []
        for item in claims[:4]:
            if not isinstance(item, dict):
                continue
            component = str(item.get("component", "")).strip()[:100]
            claim = str(item.get("claim", "")).strip()[:500]
            stated_status = str(item.get("status", "")).strip().upper()

            evidence_ids = item.get("evidence_ids", [])
            if isinstance(evidence_ids, str):
                evidence_ids = [evidence_ids]
            if not isinstance(evidence_ids, list):
                evidence_ids = []
            evidence_ids = [str(value).strip().upper() for value in evidence_ids if str(value).strip()]
            evidence_ids = list(dict.fromkeys(evidence_ids))

            # Backward-compatible exact-quote path for older model responses.
            legacy_evidence = str(item.get("exact_evidence", "")).strip()
            if not evidence_ids and legacy_evidence:
                matches = (
                    len(legacy_evidence) >= 12
                    and cls._normalize_evidence(legacy_evidence) in normalized_page
                )
                if matches and stated_status == "SUPPORTED":
                    evidence = legacy_evidence
                    status = "SUPPORTED"
                else:
                    evidence = ""
                    status = "UNSUPPORTED"
            else:
                valid_ids = bool(evidence_ids) and len(evidence_ids) <= 3 and all(
                    evidence_id in segment_map for evidence_id in evidence_ids
                )
                evidence_parts = [segment_map[evidence_id] for evidence_id in evidence_ids] if valid_ids else []
                evidence = "\n".join(evidence_parts)
                evidence_is_verbatim = bool(evidence_parts) and all(
                    cls._normalize_evidence(part) in normalized_page for part in evidence_parts
                )
                status = (
                    "SUPPORTED"
                    if stated_status == "SUPPORTED" and valid_ids and evidence_is_verbatim
                    else "UNSUPPORTED"
                )
                if status != "SUPPORTED":
                    evidence = ""

            validated.append({
                "component": component or "Nenurodyta",
                "claim": claim or "Teiginys nepateiktas",
                "evidence": evidence,
                "status": status,
            })
        return validated

    @staticmethod
    def _extract_title(page_text: str) -> str:
        first = page_text.splitlines()[0].strip() if page_text.splitlines() else ""
        return first.split(":", 1)[1].strip() if first.casefold().startswith("title:") else "Puslapio pavadinimas negrąžintas"

    @staticmethod
    def _source_assessment(url: str, page_title: str) -> str:
        parsed = urlsplit(url)
        host = (parsed.hostname or "").casefold()
        if host == "open-jarvis.github.io" and "openjarvis" in page_title.casefold():
            return "oficialios projekto dokumentacijos domenas; puslapio pavadinimas nurodo OpenJarvis"
        if host == "github.com" and parsed.path.casefold().startswith("/open-jarvis/openjarvis"):
            return "projekto GitHub saugyklos URL; savininkas atitinka OpenJarvis organizaciją"
        return "oficialumas nepatvirtintas vien iš URL"

    @staticmethod
    def _format_report(*, topic, search_query, selected_url, page_title, claims, skill_used,
                       skill_error, search_method, page_is_truncated, page_text_was_capped) -> str:
        lines = [
            f"## Tyrimo ataskaita: {topic}",
            "",
            "### Vykdymo būsena",
            "- Įrankių vykdymas: tiesioginis OpenJarvis ToolExecutor (ne modelio prašomas tool-call).",
            f"- Paieškos kelias: {search_method}.",
            "- Research Skill: " + ("sėkmingai įvykdytas." if skill_used else "nepavyko; naudotas tiesioginis web_search atsarginis kelias."),
        ]
        if skill_error:
            label = "Research Skill pastaba" if skill_used else "Research Skill klaida"
            lines.append(f"- {label}: `{skill_error}`")
        lines.extend([
            "- Puslapio atidarymas: sėkmingas (browser_navigate ToolResult success=true).",
            "",
            "### Šaltinis",
            f"- **Pavadinimas:** {page_title}",
            f"- **URL:** {selected_url}",
            f"- **Oficialumo vertinimas:** {ResearchOrchestrator._source_assessment(selected_url, page_title)}",
            "- **Įrodymo lygis:** " + ("dalinis puslapio turinys" if page_is_truncated or page_text_was_capped else "gautas puslapio turinys"),
            "",
            "### Patikrinti teiginiai",
        ])
        supported = 0
        for index, item in enumerate(claims, 1):
            lines.append(f"\n**{index}. {item['component']} — {item['status']}**")
            lines.append(item["claim"])
            if item["status"] == "SUPPORTED" and item["evidence"]:
                supported += 1
                lines.append(f'> „{item["evidence"]}“')
            else:
                lines.append("Nėra galiojančio šaltinio fragmento ID arba pažodinio įrodymo; teiginys nelaikomas faktu.")
        if not claims:
            lines.append("LLM nepateikė tinkamo struktūruoto teiginių sąrašo. Faktų nepatvirtinau.")
        lines.extend([
            "",
            "### Išvada",
            f"Deterministinis citatų tikrinimas patvirtino {supported} teiginį(-ius).",
            "",
            "### Ribotumai",
            "- Vienam tyrimui atidaromas vienas šaltinio puslapis.",
            "- Įrodymo ID patikra patvirtina, kad nurodytas fragmentas paimtas iš puslapio teksto; ji negarantuoja visų teiginio semantinių niuansų.",
            "- Ši versija automatiškai neišsaugo faktų į NOVA Knowledge bazę.",
        ])
        return "\n".join(lines)
