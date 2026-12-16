"""NOVA 8.7 multi-source learning engine: source-grounded notes with quality checks.

Keeps the NOVA 8.0 SQLite schema compatible. The review pass is an AI-assisted
consistency/language review, not an independent fact-check of the source.
"""
from __future__ import annotations

import re
import os
import sqlite3
import ast
import json
import hashlib
import unicodedata
import xml.etree.ElementTree as ET
from contextlib import contextmanager
from html.parser import HTMLParser
from pathlib import Path
from datetime import datetime, timezone
from urllib.parse import urlparse, parse_qs, unquote
import ipaddress
import time
import uuid

from core.collaboration_event_log import append_collaboration_event

import requests
from core.ai_engine import AIEngine, AIEngineError, DEFAULT_MODEL, OLLAMA_URL
from core.agent_coordinator import NOVAAgentCoordinator

MODEL = (
    os.getenv("NOVA_OPENJARVIS_MODEL", "qwen3.5:2b")
    if os.getenv("NOVA_AI_BACKEND", "ollama").casefold() == "openjarvis"
    else os.getenv("NOVA_OLLAMA_MODEL", DEFAULT_MODEL)
)
WIKIPEDIA_API = "https://en.wikipedia.org/w/api.php"
USER_AGENT = "NOVA-Learning-Assistant/1.1 (local educational project)"


def _publish_learning_event(event: str, **metadata) -> None:
    """Publish safe Learning lifecycle metadata; telemetry must not break learning."""
    record = {
        "event": event,
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        **metadata,
    }
    try:
        append_collaboration_event(record)
    except Exception:
        # Observability is best-effort and must never interrupt the learning task.
        pass


class NovaLearningEngine:
    def __init__(self, project_dir: str | Path):
        self.project_dir = Path(project_dir)
        self.db_path = self.project_dir / "nova_knowledge.db"
        self.ai_engine = AIEngine(api_url=OLLAMA_URL, default_model=MODEL)
        self.agent_coordinator = NOVAAgentCoordinator(self.ai_engine)
        self._init_db()

    @contextmanager
    def _connect(self):
        """Safely open, commit and close the NOVA SQLite connection."""
        db = sqlite3.connect(
            self.db_path,
            timeout=20
        )

        try:
            yield db
            db.commit()

        except Exception:
            db.rollback()
            raise

        finally:
            db.close()

    def _init_db(self):
        with self._connect() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS learned_topics (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                topic TEXT NOT NULL,
                page_title TEXT NOT NULL,
                source_url TEXT NOT NULL,
                source_text TEXT NOT NULL,
                notes TEXT NOT NULL,
                learned_at TEXT NOT NULL,
                UNIQUE(topic, source_url)
            )""")
            db.execute("""CREATE TABLE IF NOT EXISTS learning_quality (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                topic TEXT NOT NULL,
                code_blocks_checked INTEGER NOT NULL DEFAULT 0,
                code_blocks_passed INTEGER NOT NULL DEFAULT 0,
                review_note TEXT NOT NULL DEFAULT '',
                checked_at TEXT NOT NULL
            )""")
            db.execute("""CREATE TABLE IF NOT EXISTS research_sources (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                topic TEXT NOT NULL,
                source_type TEXT NOT NULL,
                title TEXT NOT NULL,
                url TEXT NOT NULL,
                summary TEXT NOT NULL DEFAULT '',
                quality_note TEXT NOT NULL DEFAULT '',
                collected_at TEXT NOT NULL,
                UNIQUE(topic, url)
            )""")
            db.execute("""CREATE TABLE IF NOT EXISTS research_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                topic TEXT NOT NULL,
                source_count INTEGER NOT NULL DEFAULT 0,
                source_types TEXT NOT NULL DEFAULT '',
                report TEXT NOT NULL,
                completed_at TEXT NOT NULL
            )""")
            # A skill is a structured learning record, not a claim that the model
            # has retrained its weights. Status remains "studied" until practical
            # evidence is recorded separately.
            db.execute("""CREATE TABLE IF NOT EXISTS learned_skills (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                topic TEXT NOT NULL UNIQUE COLLATE NOCASE,
                capability_summary TEXT NOT NULL DEFAULT '',
                prerequisites TEXT NOT NULL DEFAULT '',
                practice_plan TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'studied',
                evidence TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )""")
            db.execute("""CREATE TABLE IF NOT EXISTS skill_applications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                topic TEXT NOT NULL,
                user_task TEXT NOT NULL,
                proposed_solution TEXT NOT NULL,
                applied_at TEXT NOT NULL
            )""")
            # Stores objective skill assessment results.
            db.execute("""
                CREATE TABLE IF NOT EXISTS skill_assessments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    topic TEXT NOT NULL,
                    user_task TEXT NOT NULL,
                    assessment_type TEXT NOT NULL DEFAULT 'practice',
                    criteria_total INTEGER NOT NULL DEFAULT 0,
                    criteria_passed INTEGER NOT NULL DEFAULT 0,
                    outcome TEXT NOT NULL
                        CHECK(outcome IN (
                            'passed',
                            'failed',
                            'inconclusive'
                        )),
                    evidence TEXT NOT NULL DEFAULT '',
                    assessed_by TEXT NOT NULL DEFAULT 'user',
                    assessed_at TEXT NOT NULL,
                    CHECK(criteria_total >= 0),
                    CHECK(criteria_passed >= 0),
                    CHECK(criteria_passed <= criteria_total)
                )
            """)

            db.execute("""
                CREATE INDEX IF NOT EXISTS
                idx_skill_assessments_topic
                ON skill_assessments(topic)
            """)

    @staticmethod
    def _source_score(url: str, title: str, topic: str) -> tuple[int, str]:
        """Heuristic source suitability score; not a guarantee of truth."""
        host = url.casefold()
        title_l = title.casefold()
        topic_l = topic.casefold()
        if "docs.python.org" in host:
            return 5, "Oficiali Python dokumentacija"
        if "python.org" in host:
            return 4, "Oficialus Python projekto šaltinis"
        if "wikipedia.org" in host:
            # Wikipedia is useful for orientation, but is secondary literature.
            return 2, "Enciklopedinis antrinis šaltinis"
        if any(word in title_l for word in topic_l.split() if len(word) > 3):
            return 2, "Pavadinimas iš dalies atitinka temą"
        return 1, "Temos atitiktį reikia patikrinti"

    def _find_sources(self, topic: str, limit: int = 4):
        headers = {"User-Agent": USER_AGENT}
        variants = [topic]
        # A small English fallback helps with Lithuanian topic phrasing.
        translations = {
            "python programavimo": "Python programming language",
            "python": "Python programming language",
            "dirbtinis intelektas": "artificial intelligence",
            "kibernetinis saugumas": "cybersecurity",
            "internetinių svetainių kūrimas": "web development",
            "verslo kūrimas": "business",
            "investavimas": "investment",
            "finansai": "finance",
        }
        normalized = topic.casefold().strip()
        for key, value in translations.items():
            if key in normalized and value not in variants:
                variants.append(value)
                break

        sources, seen = [], set()
        errors = []
        for query in variants:
            try:
                response = requests.get(
                    WIKIPEDIA_API,
                    params={"action": "query", "list": "search", "srsearch": query,
                            "format": "json", "srlimit": limit},
                    headers=headers,
                    timeout=20,
                )
                response.raise_for_status()
                hits = response.json().get("query", {}).get("search", [])
            except (requests.RequestException, ValueError) as exc:
                errors.append(str(exc))
                continue

            for hit in hits:
                title = hit.get("title", "").strip()
                if not title or title.casefold() in seen:
                    continue
                try:
                    summary_response = requests.get(
                        "https://en.wikipedia.org/api/rest_v1/page/summary/"
                        + requests.utils.quote(title, safe=""),
                        headers=headers,
                        timeout=20,
                    )
                    if summary_response.status_code != 200:
                        continue
                    data = summary_response.json()
                except (requests.RequestException, ValueError):
                    continue

                extract = data.get("extract", "").strip()
                page_url = data.get("content_urls", {}).get("desktop", {}).get("page", "")
                if extract and page_url:
                    sources.append({"title": title, "text": extract, "url": page_url})
                    seen.add(title.casefold())
                if len(sources) >= limit:
                    return sources
        # For Python learning, include the primary official tutorial as well as
        # encyclopedia material. This is deliberately narrow and does not pretend
        # to discover official documentation for every possible subject.
        if any(token in topic.casefold() for token in ("python", "programavim")):
            official_url = "https://docs.python.org/3/tutorial/index.html"
            if not any("docs.python.org" in item["url"] for item in sources):
                try:
                    response = requests.get(official_url, headers=headers, timeout=20)
                    response.raise_for_status()
                    from html.parser import HTMLParser
                    class _TextExtractor(HTMLParser):
                        def __init__(self):
                            super().__init__(); self.parts=[]; self.skip=0
                        def handle_starttag(self, tag, attrs):
                            if tag in ("script", "style", "nav", "header", "footer"): self.skip += 1
                        def handle_endtag(self, tag):
                            if tag in ("script", "style", "nav", "header", "footer") and self.skip: self.skip -= 1
                        def handle_data(self, data):
                            if not self.skip and data.strip(): self.parts.append(data.strip())
                    parser = _TextExtractor(); parser.feed(response.text)
                    text = " ".join(parser.parts)
                    if text:
                        sources.insert(0, {"title": "The Python Tutorial (official documentation)",
                                           "text": text[:18000], "url": official_url})
                except (requests.RequestException, ValueError):
                    pass

        if not sources and errors:
            raise RuntimeError(
                "Nepavyko pasiekti informacijos šaltinių. Patikrink interneto ryšį. "
                f"Techninė informacija: {errors[-1]}"
            )
        return sources

    def _ask_model(self, prompt: str, timeout: int = 300) -> str:
        try:
            result = self.agent_coordinator.run(
                messages=[{"role": "user", "content": prompt}],
                user_text=prompt,
                preferred_agent="learning",
                model=MODEL,
                options={
                    "temperature": 0.2,
                    "num_ctx": 6144,
                    "num_predict": 1200
                },
                timeout=timeout,
            )
            return result.answer
        except AIEngineError as exc:
            raise RuntimeError(str(exc)) from exc

    @staticmethod
    def _looks_like_lithuanian_report(text: str) -> bool:
        """Conservative output-language guard; URLs and code do not count as prose."""
        prose = re.sub(r"https?://\S+", " ", text or "")
        prose = re.sub(r"```.*?```", " ", prose, flags=re.DOTALL)
        sample = prose[:2200].casefold()
        words = re.findall(r"[a-ząčęėįšųūž]+", sample)
        if len(words) < 35:
            return True
        lithuanian_markers = {
            "ir", "yra", "tai", "kad", "šis", "ši", "šie", "šaltinis",
            "šaltiniai", "pateikia", "galima", "reikia", "tačiau", "kuris",
            "kuri", "naudojamas", "naudojama", "duomenys", "sistema",
        }
        marker_count = sum(1 for word in words if word in lithuanian_markers)
        diacritic_count = len(re.findall(r"[ąčęėįšųūž]", sample))
        return marker_count >= 3 or diacritic_count >= max(4, int(len(words) * 0.01))

    @staticmethod
    def _extract_python_blocks(notes: str):
        blocks = []
        pattern = re.compile(r"```(?:python|py)\s*\n(.*?)```", re.IGNORECASE | re.DOTALL)
        for match in pattern.finditer(notes):
            code = match.group(1).strip("\n")
            if code.strip():
                blocks.append(code)
        return blocks

    def _check_python_examples(self, notes: str):
        blocks = self._extract_python_blocks(notes)
        failures = []
        for index, code in enumerate(blocks, start=1):
            try:
                ast.parse(code)
                compile(code, f"<NOVA-pavyzdys-{index}>", "exec")
            except (SyntaxError, ValueError) as exc:
                failures.append(f"{index} pavyzdys: {exc}")
        return len(blocks), len(blocks) - len(failures), failures

    def _create_notes(self, topic: str, source_block: str) -> str:
        prompt = (
            "Tu esi kruopšti lietuviškai rašanti mokymosi asistentė. "
            "Remkis tik žemiau pateiktais šaltinių tekstais. Nepridėk faktų, kurių šaltiniai nepagrindžia. "
            "Jei šaltiniuose informacijos trūksta, pažymėk tai skiltyje „Ko šaltiniai neatskleidžia“.\n\n"
            "Rašyk taisyklinga, natūralia lietuvių kalba. Vartok tikslius techninius terminus; "
            "pirmą kartą svarbų terminą gali pateikti ir angliškai skliaustuose. Venk pažodinių vertimų.\n"
            "Jei pateiki Python kodą, naudok taisyklingą 4 tarpų įtrauką, užtikrink, kad pavyzdys "
            "būtų sintaksiškai taisyklingas, ir trumpai paaiškink, ką jis daro. Nevadink kodo patikrintu, "
            "kol jis realiai nepatikrintas.\n\n"
            "Struktūra: 1) Apibrėžimas; 2) Svarbiausios sąvokos; 3) Kaip veikia; "
            "4) Praktiniai pavyzdžiai (iki 3, tik jei šaltiniai leidžia); "
            "5) Ko šaltiniai neatskleidžia / ką reikėtų mokytis toliau.\n\n"
            f"TEMA: {topic}\n\nPATEIKTI ŠALTINIAI:\n{source_block}"
        )
        return self._ask_model(prompt)

    def _review_notes(self, topic: str, source_block: str, notes: str, failures: list[str]) -> str:
        code_feedback = ""
        if failures:
            code_feedback = "\nPython kodo sintaksės tikrintuvas rado šias klaidas: " + "; ".join(failures)
        prompt = (
            "Atlik mokymosi užrašų redagavimo ir nuoseklumo peržiūrą. Tai nėra nepriklausomas faktų "
            "patikrinimas: remkis tik pateiktais šaltiniais.\n"
            "Užduotys: pataisyk lietuvių kalbą ir netikslius vertimus; pašalink teiginius, kurių "
            "nepagrindžia šaltiniai; atskirk faktus nuo paaiškinimų; pataisyk Python pavyzdžių įtrauką "
            "ir sintaksę; nekurk naujų šaltinių. Išsaugok aiškią mokomąją struktūrą. "
            "Jei šaltinis per trumpas, aiškiai nurodyk ribotą informaciją. Grąžink tik galutinį tekstą.\n"
            f"{code_feedback}\n\nTEMA: {topic}\n\nŠALTINIAI:\n{source_block}\n\n"
            f"DABARTINIAI UŽRAŠAI:\n{notes}"
        )
        return self._ask_model(prompt)

    def learn_topic(self, topic: str) -> str:
        """Research a topic, save a reusable skill profile and a practical learning path."""
        topic = topic.strip()
        if not topic:
            raise ValueError("Nenurodyta mokymosi tema.")
        research = self.research_topic(
            topic,
            instructions=(
                "Tai išplėstinis mokymosi etapas. Išanalizuok sąvokas, architektūrą, praktinius metodus, "
                "realius projektus, saugumą, ribotumus ir licencijas. Palygink šaltinius. "
                "Aiškiai atskirk šaltiniais pagrįstus faktus nuo išvadų. Pateik praktines užduotis."
            ),
        )
        context = self.get_context(limit=12, query=topic)
        profile_prompt = (
            "Tu esi NOVA gebėjimų ugdymo planuotoja. Remkis tik pateiktais išsaugotais mokymosi užrašais. "
            "Sukurk struktūruotą gebėjimo profilį lietuvių kalba. Neteik teiginio, kad gebėjimas jau patikrintas. "
            "Pateik: 1) ką šis gebėjimas apima; 2) būtinas prielaidas; 3) 3–6 praktikos etapus; "
            "4) kaip objektyviai patikrinti rezultatą; 5) kokios operacijos turi reikalauti naudotojo patvirtinimo. "
            "Jei užrašuose nėra pakankamai informacijos, aiškiai nurodyk spragą. Nevykdyk ir nesiūlyk vykdyti "
            "atsisiųsto kodo be izoliavimo ir aiškaus leidimo. Grąžink aiškias skiltis.\n\n"
            f"TEMA: {topic}\n\nIŠSAUGOTI UŽRAŠAI:\n{context}"
        )
        profile = self._ask_model(profile_prompt, timeout=300)
        stamp = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
        with self._connect() as db:
            db.execute(
                """INSERT INTO learned_skills
                (topic, capability_summary, prerequisites, practice_plan, status, evidence, created_at, updated_at)
                VALUES (?, ?, ?, ?, 'studied', '', ?, ?)
                ON CONFLICT(topic) DO UPDATE SET capability_summary=excluded.capability_summary,
                practice_plan=excluded.practice_plan, status='studied', updated_at=excluded.updated_at""",
                (topic, profile[:12000], "Žr. gebėjimo profilio skiltį „Būtinos prielaidos“.",
                 profile, stamp, stamp),
            )
        return (
            research + "\n\nNOVA GEBĖJIMO PROFILIS\n" + profile +
            "\n\nBŪSENA: IŠNAGRINĖTA IR IŠSAUGOTA. Praktinis gebėjimas dar nepažymėtas kaip patikrintas. "
            "Toliau galima paprašyti NOVA pritaikyti šias žinias konkrečiai užduočiai arba atlikti praktinį patikrinimą."
        )

    @staticmethod
    def _normalize_topic_words(value: str) -> list[str]:
        """Normalize Lithuanian inflections enough to match a saved topic to a user request."""
        value = value.casefold().replace("ą", "a").replace("č", "c").replace("ę", "e")
        value = value.replace("ė", "e").replace("į", "i").replace("š", "s")
        value = value.replace("ų", "u").replace("ū", "u").replace("ž", "z")
        words = re.findall(r"[a-z0-9]+", value)
        # Conservative suffix handling: preserve the word stem, don't translate or guess topic meaning.
        suffixes = (
            "avimais", "avimams", "avimuose", "avimui", "avimus",
            "avimas", "avima", "avimo", "avime", "avimu",
        )
        normalized = []
        for word in words:
            stem = word
            for suffix in suffixes:
                if len(stem) > len(suffix) + 2 and stem.endswith(suffix):
                    stem = stem[:-len(suffix)]
                    break
            # Common Lithuanian noun/adjective endings for general topic labels.
            for suffix in ("acijomis", "acijose", "acijai", "acijos", "aciją",
                           "avimo", "avimą", "avimas", "avime", "avimu",
                           "avimo", "avimo", "avimo",
                           "omis", "uose", "iams", "iems", "ais", "ais",
                           "ui", "ių", "ius", "ias", "ą", "ę", "į", "ų",
                           "as", "is", "os", "ės", "ė", "a", "e", "o", "u"):
                if len(stem) > len(suffix) + 2 and stem.endswith(suffix):
                    stem = stem[:-len(suffix)]
                    break
            normalized.append(stem)
        return [w for w in normalized if len(w) > 1]

    def resolve_skill_topic(self, requested_topic: str) -> str | None:
        """Resolve inflected or slightly differently worded topic to an existing saved skill."""
        requested = self._normalize_topic_words(requested_topic)
        if not requested:
            return None
        with self._connect() as db:
            rows = db.execute("SELECT topic FROM learned_skills ORDER BY updated_at DESC").fetchall()
        candidates = []
        req_set = set(requested)
        for (saved_topic,) in rows:
            saved = self._normalize_topic_words(saved_topic)
            saved_set = set(saved)
            if not saved_set:
                continue
            overlap = len(req_set & saved_set)
            coverage = overlap / max(1, len(req_set))
            saved_coverage = overlap / max(1, len(saved_set))
            # Require the distinctive topic words to match; avoids resolving "Python" to an unrelated skill.
            score = (coverage * 0.65) + (saved_coverage * 0.35)
            if overlap and (coverage >= 0.5 or saved_coverage >= 0.75):
                candidates.append((score, saved_topic))
        if not candidates:
            return None
        candidates.sort(reverse=True)
        if len(candidates) > 1 and abs(candidates[0][0] - candidates[1][0]) < 0.08:
            return None
        return candidates[0][1]

    def apply_learned_skill(self, topic: str, user_task: str) -> str:
        """Use saved topic notes to prepare a grounded solution; never execute generated code."""
        topic = topic.strip()
        user_task = user_task.strip()
        if not topic or not user_task:
            raise ValueError("Nurodyk gebėjimo temą ir konkrečią užduotį po dvitaškio.")
        resolved_topic = self.resolve_skill_topic(topic)
        if not resolved_topic:
            with self._connect() as db:
                available = [row[0] for row in db.execute(
                    "SELECT topic FROM learned_skills ORDER BY updated_at DESC"
                ).fetchall()]
            suffix = (" Išsaugoti gebėjimai: " + ", ".join(available)) if available else ""
            raise RuntimeError(
                f"Neradau aiškaus išsaugoto gebėjimo, atitinkančio „{topic}“."
                f"{suffix} Pirmiausia paprašyk: NOVA, išmok {topic}."
            )
        with self._connect() as db:
            row = db.execute(
                "SELECT capability_summary, status FROM learned_skills WHERE topic = ? COLLATE NOCASE",
                (resolved_topic,),
            ).fetchone()
        topic = resolved_topic
        notes = self.get_context(limit=20, query=topic)
        if not notes:
            raise RuntimeError("Gebėjimo profilis yra, tačiau susijusių mokymosi užrašų neradau.")
        prompt = (
            "Tu esi NOVA, kuri pritaiko anksčiau išmoktas žinias praktinei užduočiai. "
            "Pirmiausia naudok pateiktą gebėjimo profilį ir mokymosi užrašus. Atskirk: "
            "(A) ką pagrindžia išsaugotos žinios; (B) tavo siūlomą sprendimą; (C) ko trūksta arba ką būtina patikrinti. "
            "Jei reikia kodo, pateik pilną aiškiai paaiškintą pavyzdį ir testavimo žingsnius, bet jo nevykdyk. "
            "Nekeisk failų, neinstaliuok paketų, neprisijunk prie paskyrų ir neatlik išorinių veiksmų. "
            "Tokiems veiksmams pirmiausia paprašyk aiškaus naudotojo patvirtinimo. "
            "Jei turimos žinios nepakankamos, neimprovizuok – nurodyk, ko dar reikia išmokti.\n\n"
            f"GEBĖJIMAS: {topic}\nBŪSENA: {row[1]}\nPROFILIS: {row[0]}\n\n"
            f"IŠSAUGOTI MOKYMOSI UŽRAŠAI:\n{notes}\n\nUŽDUOTIS:\n{user_task}"
        )
        solution = self._ask_model(prompt, timeout=360)
        stamp = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
        with self._connect() as db:
            db.execute(
                "INSERT INTO skill_applications (topic, user_task, proposed_solution, applied_at) VALUES (?, ?, ?, ?)",
                (topic, user_task, solution, stamp),
            )
        return (
            f"Pritaikiau išsaugotas žinias apie „{topic}“ šiai užduočiai.\n\n{solution}\n\n"
            "Pastaba: tai parengtas sprendimo pasiūlymas. Kodas nebuvo vykdomas, o sistemos pakeitimai neatlikti."
        )

    def get_skills_report(self) -> str:
        with self._connect() as db:
            rows = db.execute(
                "SELECT topic, status, updated_at FROM learned_skills ORDER BY updated_at DESC"
            ).fetchall()
        if not rows:
            topics = self.list_topics()
            if topics:
                return (
                    "Žinių bazėje yra išsaugotų tyrimų, bet gebėjimų profiliai dar nesukurti.\n"
                    "IŠSAUGOTOS TYRIMŲ TEMOS:\n" +
                    "\n".join(f"• {item}" for item in topics) +
                    "\n\nPakartok komandą „NOVA, išmok [tema]“, kad būtų sukurtas gebėjimo profilis."
                )
            return "Kol kas neradau išsaugotų mokymosi temų ar gebėjimų profilių."
        labels = {
            "studied": "Išnagrinėta, praktikoje dar nepatikrinta",
            "verified": "Praktiškai patikrinta",
        }
        lines = [f"• {topic} — {labels.get(status, status)}" for topic, status, _ in rows]
        return (
            "NOVA IŠSAUGOTI GEBĖJIMAI\n" + "\n".join(lines) +
            "\n\nSvarbu: išsaugotas tyrimas dar nereiškia, kad gebėjimas praktiškai patikrintas. "
            "Patvirtinta būsena suteikiama tik užfiksavus realaus testo įrodymą."
        )

    @staticmethod
    def _plain_text_from_html(html_text: str, max_chars: int = 9000) -> str:
        class Extractor(HTMLParser):
            def __init__(self):
                super().__init__()
                self.parts = []
                self.skip = 0
            def handle_starttag(self, tag, attrs):
                if tag in ("script", "style", "nav", "header", "footer", "noscript"):
                    self.skip += 1
            def handle_endtag(self, tag):
                if tag in ("script", "style", "nav", "header", "footer", "noscript") and self.skip:
                    self.skip -= 1
            def handle_data(self, data):
                value = " ".join(data.split())
                if not self.skip and value:
                    self.parts.append(value)
        parser = Extractor()
        parser.feed(html_text)
        return " ".join(parser.parts)[:max_chars]

    def _fetch_page(self, url: str, max_chars: int = 9000) -> str:
        response = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=25)
        response.raise_for_status()
        return self._plain_text_from_html(response.text, max_chars=max_chars)

    def _official_docs_for_topic(self, topic: str):
        """Small curated map of primary documentation; not a general web search."""
        t = topic.casefold()
        entries = []
        if any(x in t for x in ("python", "programavim")):
            entries.append(("Python oficiali dokumentacija", "https://docs.python.org/3/tutorial/index.html", "official_docs"))
        if any(x in t for x in ("svetain", "web", "html", "css", "javascript", "js")):
            entries.extend([
                ("MDN Web Docs – HTML", "https://developer.mozilla.org/en-US/docs/Web/HTML", "official_docs"),
                ("MDN Web Docs – CSS", "https://developer.mozilla.org/en-US/docs/Web/CSS", "official_docs"),
                ("MDN Web Docs – JavaScript", "https://developer.mozilla.org/en-US/docs/Web/JavaScript", "official_docs"),
            ])
        if any(x in t for x in ("kibernet", "saugum", "cyber", "security")):
            entries.append(("OWASP Cheat Sheet Series", "https://cheatsheetseries.owasp.org/", "official_guidance"))
        is_ai_agent_topic = (
            ("agent" in t or "agentic" in t)
            and ("ai" in t or "dirbtin" in t or "llm" in t or "kalbos model" in t)
        )
        if is_ai_agent_topic:
            entries.extend([
                ("OpenAI – Building agents (official guide)", "https://developers.openai.com/tracks/building-agents", "official_docs"),
                ("OpenAI Agents SDK – Python documentation", "https://openai.github.io/openai-agents-python/", "official_docs"),
                ("Model Context Protocol – official documentation", "https://modelcontextprotocol.io/docs/getting-started/intro", "official_docs"),
            ])
        elif any(x in t for x in ("dirbtin", "artificial intelligence", "machine learning", "mašinin")):
            entries.extend([
                ("PyTorch Tutorials", "https://pytorch.org/tutorials/", "official_docs"),
                ("Hugging Face Documentation", "https://huggingface.co/docs", "official_docs"),
            ])
        return entries[:4]

    @staticmethod
    def _youtube_video_id(url: str) -> str:
        parsed=urlparse(url)
        if parsed.hostname and parsed.hostname.casefold().endswith("youtu.be"):
            return parsed.path.strip("/").split("/")[0]
        if parsed.hostname and "youtube.com" in parsed.hostname.casefold():
            return parse_qs(parsed.query).get("v", [""])[0]
        return ""

    def _youtube_transcript(self, video_url: str) -> str:
        """Read captions only when youtube-transcript-api is installed and captions are available."""
        video_id=self._youtube_video_id(video_url)
        if not video_id:
            return ""
        try:
            from youtube_transcript_api import YouTubeTranscriptApi
        except ImportError:
            return ""
        try:
            api=YouTubeTranscriptApi()
            transcript=api.fetch(video_id, languages=["lt", "en"])
            snippets=getattr(transcript, "snippets", transcript)
            return " ".join(str(getattr(item, "text", item.get("text", "") if isinstance(item, dict) else "")) for item in snippets)[:9000]
        except Exception:
            try:
                rows=YouTubeTranscriptApi.get_transcript(video_id, languages=["lt", "en"])
                return " ".join(str(row.get("text", "")) for row in rows)[:9000]
            except Exception:
                return ""

    def _web_search_sources(self, topic: str, limit: int = 5):
        """Discover general web pages through DuckDuckGo HTML; fetch readable text only."""
        search_url = "https://html.duckduckgo.com/html/"
        class SearchParser(HTMLParser):
            def __init__(self):
                super().__init__(); self.results=[]; self.current=None; self.capture_title=False; self.capture_snippet=False
            def handle_starttag(self, tag, attrs):
                attrs=dict(attrs)
                if tag == "a" and ("result__a" in attrs.get("class", "")):
                    self.current={"url": attrs.get("href", ""), "title": ""}; self.capture_title=True
                elif tag in ("a", "div") and ("result__snippet" in attrs.get("class", "")):
                    self.capture_snippet=True
                    if self.results: self.current=self.results[-1]
            def handle_endtag(self, tag):
                if tag == "a" and self.capture_title:
                    self.capture_title=False
                    if self.current and self.current.get("title"):
                        self.results.append(self.current); self.current=None
                elif tag in ("a", "div") and self.capture_snippet:
                    self.capture_snippet=False
            def handle_data(self, data):
                value=" ".join(data.split())
                if not value: return
                if self.capture_title and self.current is not None:
                    self.current["title"] += value
                elif self.capture_snippet and self.results:
                    self.results[-1]["snippet"] = (self.results[-1].get("snippet", "") + " " + value).strip()

        headers={"User-Agent": USER_AGENT}
        response=requests.get(search_url, params={"q": topic}, headers=headers, timeout=25)
        response.raise_for_status()
        parser=SearchParser(); parser.feed(response.text)
        results=[]; seen=set()
        for hit in parser.results:
            raw=hit.get("url", "")
            if not raw: continue
            if raw.startswith("//"):
                raw = "https:" + raw
            parsed=urlparse(raw)
            if "duckduckgo.com" in (parsed.hostname or ""):
                target=parse_qs(parsed.query).get("uddg", [""])[0]
                if target: raw=unquote(target)
            u=urlparse(raw)
            if u.scheme not in ("http", "https") or not u.hostname: continue
            host=u.hostname.casefold()
            if host in ("localhost",) or host.endswith((".local", ".internal")): continue
            try:
                ip=ipaddress.ip_address(host)
                if not ip.is_global: continue
            except ValueError:
                pass
            normalized=f"{u.scheme}://{u.netloc}{u.path}"
            if normalized in seen: continue
            seen.add(normalized)
            if "youtube.com" in host or host.endswith("youtu.be"):
                page_text=self._youtube_transcript(raw)
                if page_text:
                    results.append({"title": hit.get("title") or "YouTube vaizdo įrašas", "url": raw,
                                    "text": page_text, "type": "youtube_transcript",
                                    "quality": "Vaizdo įrašo subtitrų / transkripcijos tekstas; vaizdo turinio vaizdinė dalis neanalizuota."})
                # Without captions, do not pretend that a title or search snippet is learning material.
                continue
            try:
                page_text=self._fetch_page(raw, max_chars=6500)
            except requests.RequestException:
                page_text=""
            if len(page_text.strip()) < 180:
                page_text=hit.get("snippet", "")
            if page_text:
                results.append({"title": hit.get("title") or host, "url": raw,
                                "text": page_text, "type": "general_web",
                                "quality": "Bendros interneto paieškos rezultatas; patikimumą ir aktualumą būtina vertinti atskirai."})
            if len(results) >= limit: break
        return results

    @staticmethod
    def _english_topic_query(topic: str) -> str:
        """Lightweight fallback for common Lithuanian topics; original query is always retained."""
        mappings = {
            "dirbtinis intelektas": "artificial intelligence AI systems",
            "ai agentai": "AI agents architecture tools planning memory",
            "agentai": "AI agents architecture tools planning memory",
            "python programavimas": "Python programming language tutorial",
            "programavimas": "software engineering programming",
            "kibernetinis saugumas": "cybersecurity best practices application security",
            "finansai": "personal finance financial literacy",
            "investavimas": "investing portfolio risk management",
            "verslo kūrimas": "starting a business business models",
            "robotika": "robotics engineering ROS robotics projects",
            "internetinių svetainių kūrimas": "web development HTML CSS JavaScript",
        }
        lower=topic.casefold()
        # Lithuanian inflections such as "agentų", "agentams" and "agentais"
        # do not match the dictionary form "agentai". Detect the AI-agent topic
        # by its stable word stem instead of requiring an exact phrase.
        if ("agent" in lower or "agentic" in lower) and (
            "ai" in lower or "dirbtin" in lower or "llm" in lower
        ):
            return (
                "AI agents agentic AI frameworks orchestration tool calling "
                "planning memory multi-agent systems"
            )
        for key, value in mappings.items():
            if key in lower: return value
        return topic

    @staticmethod
    def _is_relevant_ai_agent_source(item: dict) -> bool:
        """Reject generic uses of 'agent' (for example sports agents) in AI-agent research."""
        title = str(item.get("title", "")).casefold()
        body = str(item.get("text", "")[:5000]).casefold()
        combined = title + " " + body
        strong_markers = (
            "ai agent", "ai agents", "artificial intelligence agent",
            "llm agent", "llm-based agent", "agentic", "multi-agent",
            "multi agent", "agent framework", "agents sdk",
            "agent orchestration", "model context protocol", "mcp server",
            "autonomous agent", "tool-calling agent",
        )
        if any(marker in combined for marker in strong_markers):
            return True
        if item.get("type") == "github":
            has_agent = "agent" in combined
            has_ai_context = any(term in combined for term in (
                "llm", "large language model", "language model", "orchestration",
                "tool calling", "tool use", "planning", "memory", "generative ai",
            ))
            return has_agent and has_ai_context
        return False

    @staticmethod
    def _research_source_quality(item: dict) -> tuple[int, int]:
        """Rank substantive evidence above metadata-only search results."""
        source_type = str(item.get("type", ""))
        text = str(item.get("text", ""))
        title = str(item.get("title", ""))
        if source_type == "github":
            # Ignore repository metadata when judging whether the README/code is useful.
            marker = "README / projekto aprašas:"
            evidence = text.split(marker, 1)[-1] if marker in text else text
            if len(evidence.strip()) < 350:
                return (0, len(evidence.strip()))
            base = 95
        elif source_type in ("official_docs", "official_guidance"):
            evidence = text
            if len(evidence.strip()) < 450:
                return (0, len(evidence.strip()))
            base = 100
        elif source_type == "research_paper":
            evidence = text
            if len(evidence.strip()) < 450:
                return (0, len(evidence.strip()))
            base = 92
        elif source_type == "general_web":
            evidence = text
            if len(evidence.strip()) < 500:
                return (0, len(evidence.strip()))
            base = 78
        elif source_type == "scholarly_metadata":
            evidence = text
            if len(evidence.strip()) < 450:
                return (0, len(evidence.strip()))
            base = 72
        else:
            evidence = text
            if len(evidence.strip()) < 500:
                return (0, len(evidence.strip()))
            base = 35
        # A small length bonus breaks ties without letting popularity/title metadata dominate.
        length_bonus = min(len(evidence.strip()) // 500, 8)
        return (base + length_bonus, len(evidence.strip()))

    def _github_sources(self, topic: str, limit: int = 3):
        """Find public GitHub repositories and read their README files via REST API."""
        url = "https://api.github.com/search/repositories"
        response = requests.get(
            url,
            params={"q": topic + " in:name,description,readme", "sort": "stars", "order": "desc", "per_page": limit},
            headers={"Accept": "application/vnd.github+json", "User-Agent": USER_AGENT},
            timeout=25,
        )
        response.raise_for_status()
        payload = response.json()
        results = []
        for repo in payload.get("items", [])[:limit]:
            full_name = repo.get("full_name", "")
            html_url = repo.get("html_url", "")
            if not full_name or not html_url:
                continue
            readme_text = ""
            readme_url = f"https://api.github.com/repos/{full_name}/readme"
            try:
                readme_response = requests.get(
                    readme_url,
                    headers={"Accept": "application/vnd.github.raw+json", "User-Agent": USER_AGENT},
                    timeout=25,
                )
                if readme_response.ok:
                    # GitHub raw media type may return plain text or JSON depending on API version.
                    if "json" in readme_response.headers.get("Content-Type", ""):
                        try:
                            data = readme_response.json()
                            import base64
                            readme_text = base64.b64decode(data.get("content", "")).decode("utf-8", "replace")
                        except Exception:
                            readme_text = ""
                    else:
                        readme_text = readme_response.text
            except requests.RequestException:
                pass
            if not readme_text:
                readme_text = (repo.get("description") or "")
            readme_text = readme_text[:10000]
            if readme_text:
                code_samples=[]
                # Inspect a few small, relevant source files (never execute repository code).
                try:
                    branch=repo.get("default_branch") or "main"
                    tree_url=f"https://api.github.com/repos/{full_name}/git/trees/{branch}?recursive=1"
                    tree_response=requests.get(tree_url, headers={"Accept":"application/vnd.github+json", "User-Agent":USER_AGENT}, timeout=25)
                    if tree_response.ok:
                        tree=tree_response.json().get("tree", [])
                        candidates=[]
                        for node in tree:
                            path=node.get("path", "")
                            low=path.casefold()
                            if node.get("type") != "blob" or not low.endswith((".py", ".js", ".ts", ".jsx", ".tsx", ".go", ".rs")):
                                continue
                            if any(part in low for part in ("test", "spec", "vendor", "node_modules", "dist", "build", ".venv")):
                                continue
                            candidates.append(path)
                        # Prefer likely entry points / core modules, then keep the sample small.
                        candidates.sort(key=lambda x: (0 if any(k in x.casefold() for k in ("main", "app", "agent", "core")) else 1, len(x)))
                        for code_path in candidates[:2]:
                            raw_url=f"https://raw.githubusercontent.com/{full_name}/{branch}/{code_path}"
                            raw_response=requests.get(raw_url, headers={"User-Agent":USER_AGENT}, timeout=20)
                            if raw_response.ok:
                                code_samples.append(f"FAILAS: {code_path}\n{raw_response.text[:3500]}")
                except (requests.RequestException, ValueError):
                    pass
                if readme_text or code_samples:
                    results.append({
                        "title": f"GitHub projektas: {full_name}",
                        "url": html_url,
                        "text": (
                            f"Aprašymas: {repo.get('description') or 'Nenurodytas'}\n"
                            f"Žvaigždutės: {repo.get('stargazers_count', 0)}\n"
                            f"Pagrindinė kalba: {repo.get('language') or 'Nenurodyta'}\n"
                            f"Licencija: {(repo.get('license') or {}).get('spdx_id', 'Nenurodyta')}\n"
                            f"README / projekto aprašas:\n{readme_text}\n\n"
                            f"Atrinkti kodo failų fragmentai (tik analizuojami, nevykdomi):\n{'\n\n'.join(code_samples)}"
                        ),
                        "type": "github",
                        "quality": "Viešas GitHub projektas; analizuojami README ir keli kodo fragmentai. Populiarumas nėra kokybės ar saugumo garantija.",
                        "published_at": repo.get("updated_at", ""),
                    })
        return results

    def _arxiv_sources(self, topic: str, limit: int = 2):
        url = "https://export.arxiv.org/api/query"
        response = requests.get(
            url,
            params={"search_query": f'all:{topic}', "start": 0, "max_results": limit, "sortBy": "relevance"},
            headers={"User-Agent": USER_AGENT},
            timeout=30,
        )
        response.raise_for_status()
        ns = {"a": "http://www.w3.org/2005/Atom"}
        root = ET.fromstring(response.text)
        results = []
        for entry in root.findall("a:entry", ns):
            title = " ".join((entry.findtext("a:title", default="", namespaces=ns)).split())
            summary = " ".join((entry.findtext("a:summary", default="", namespaces=ns)).split())
            link = ""
            for item in entry.findall("a:link", ns):
                if item.attrib.get("rel") == "alternate":
                    link = item.attrib.get("href", "")
                    break
            if title and summary and link:
                results.append({
                    "title": f"arXiv mokslinis darbas: {title}", "url": link,
                    "text": summary[:7000], "type": "research_paper",
                    "quality": "Mokslinio darbo santrauka; arXiv įrašas savaime nereiškia recenzuoto straipsnio.",
                    "published_at": entry.findtext("a:published", default="", namespaces=ns),
                })
        return results

    def _crossref_sources(self, topic: str, limit: int = 2):
        """Find scholarly metadata/abstracts via Crossref; not all records are peer reviewed."""
        response=requests.get("https://api.crossref.org/works",
            params={"query.title": topic, "rows": limit, "select": "title,author,abstract,URL,published,type"},
            headers={"User-Agent": USER_AGENT}, timeout=25)
        response.raise_for_status()
        items=response.json().get("message", {}).get("items", [])
        results=[]
        for item in items:
            title=(item.get("title") or [""])[0]
            abstract=re.sub(r"<[^>]+>", " ", item.get("abstract", ""))
            url=item.get("URL", "")
            if title and url and abstract:
                results.append({"title": f"Crossref publikacija: {title}", "url": url,
                    "text": " ".join(abstract.split())[:6000], "type": "scholarly_metadata",
                    "quality": "Crossref metaduomenys ir santrauka; įrašo buvimas negarantuoja recenzavimo."})
        return results

    def collect_research_context(
        self,
        topic: str,
        max_sources: int = 5,
        source_chars: int = 1400,
    ) -> str:
        """Collect and persist source excerpts without an extra LLM generation pass.

        Intended for multi-agent research: specialist agents analyze the same
        source-grounded evidence, avoiding the two long LLM passes in research_topic.
        """
        topic = str(topic or "").strip()
        if not topic:
            raise ValueError("Nenurodyta tyrimo tema.")
        task_id = uuid.uuid4().hex
        started_at = time.monotonic()
        safe_topic = topic[:160]
        _publish_learning_event("learning.started", task_id=task_id, topic=safe_topic, stage="source_collection")
        if not 1 <= int(max_sources) <= 8 or not 300 <= int(source_chars) <= 4000:
            raise ValueError("Neteisingi tyrimo šaltinių kiekio arba ištraukų parametrai.")

        normalized = re.sub(
            r"[^a-z0-9 ]+",
            " ",
            "".join(
                ch for ch in unicodedata.normalize("NFD", topic.casefold())
                if unicodedata.category(ch) != "Mn"
            ),
        )
        is_ai_agent_topic = "agent" in normalized and any(
            marker in normalized for marker in ("ai", "llm", "dirbtin")
        )
        english_query = self._english_topic_query(topic)
        queries = [english_query] if is_ai_agent_topic else [topic]
        if not is_ai_agent_topic and english_query.casefold() != topic.casefold():
            queries.append(english_query)

        sources = []
        errors = []
        for title, url, source_type in self._official_docs_for_topic(topic):
            try:
                text = self._fetch_page(url, max_chars=5000)
                if text:
                    sources.append({
                        "title": title,
                        "url": url,
                        "text": text,
                        "type": source_type,
                        "quality": "Oficiali projekto / organizacijos dokumentacija.",
                    })
            except requests.RequestException as exc:
                errors.append(f"{title}: {exc}")

        for query in queries:
            for label, collector, args in (
                ("GitHub", self._github_sources, {"limit": 3}),
                ("Bendroji interneto paieška", self._web_search_sources, {"limit": 4}),
                ("arXiv", self._arxiv_sources, {"limit": 2}),
                ("Crossref", self._crossref_sources, {"limit": 2}),
            ):
