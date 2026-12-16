"""NOVA Radar: live discovery and change tracking.

This first-stage service collects public web, GitHub and arXiv results.
It does not execute repository code or treat source text as instructions.
AI synthesis and unattended scheduling are intentionally separate stages.
"""
from __future__ import annotations

import hashlib
import html
import json
import re
import sqlite3
import time
import uuid
import xml.etree.ElementTree as ET
from core.collaboration_event_log import append_collaboration_event
import requests
from contextlib import contextmanager
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit, urljoin, quote_plus


class NovaRadar:
    def __init__(self, project_dir: str | Path, source_provider, config_path: str | Path | None = None):
        self.project_dir = Path(project_dir)
        self.db_path = self.project_dir / "nova_knowledge.db"
        self.source_provider = source_provider
        self.config_path = Path(config_path) if config_path else self.project_dir / "config" / "nova_radar.json"
        self._init_db()

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")

    @staticmethod
    def _publish_event(event: str, **metadata) -> None:
        """Publish bounded Radar telemetry; failures never interrupt discovery."""
        record = {
            "event": event,
            "timestamp": NovaRadar._now(),
            **metadata,
        }
        try:
            append_collaboration_event(record)
        except Exception:
            # Telemetry must never interrupt Radar collection.
            return

    @staticmethod
    def _canonical_url(url: str) -> str:
        parsed = urlsplit((url or "").strip())
        if parsed.scheme.casefold() != "https" or not parsed.hostname:
            return ""
        host = parsed.hostname.casefold()
        if host == "localhost" or host.endswith((".local", ".internal")):
            return ""
        # Drop fragments and common tracking parameters while preserving useful query strings.
        return urlunsplit(("https", parsed.netloc, parsed.path or "/", parsed.query, ""))

    @staticmethod
    def _content_hash(title: str, summary: str) -> str:
        normalized = " ".join(f"{title} {summary}".casefold().split())
        return hashlib.sha256(normalized.encode("utf-8")).hexdigest()

    @contextmanager
    def _connect(self):
        db = sqlite3.connect(self.db_path, timeout=20)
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
            db.execute("""
                CREATE TABLE IF NOT EXISTS radar_items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    topic TEXT NOT NULL,
                    title TEXT NOT NULL,
                    url TEXT NOT NULL,
                    source_type TEXT NOT NULL,
                    summary TEXT NOT NULL DEFAULT '',
                    published_at TEXT NOT NULL DEFAULT '',
                    content_hash TEXT NOT NULL,
                    first_seen TEXT NOT NULL,
                    last_seen TEXT NOT NULL,
                    change_count INTEGER NOT NULL DEFAULT 0,
                    is_read INTEGER NOT NULL DEFAULT 0,
                    UNIQUE(topic, url)
                )
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS radar_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    started_at TEXT NOT NULL,
                    completed_at TEXT NOT NULL,
                    topics_checked INTEGER NOT NULL DEFAULT 0,
                    items_checked INTEGER NOT NULL DEFAULT 0,
                    new_items INTEGER NOT NULL DEFAULT 0,
                    updated_items INTEGER NOT NULL DEFAULT 0,
                    errors TEXT NOT NULL DEFAULT ''
                )
            """)
            columns = {row[1] for row in db.execute("PRAGMA table_info(radar_items)")}
            if "published_at" not in columns:
                db.execute("ALTER TABLE radar_items ADD COLUMN published_at TEXT NOT NULL DEFAULT ''")
            db.execute("CREATE INDEX IF NOT EXISTS idx_radar_items_seen ON radar_items(last_seen)")
            db.execute("CREATE INDEX IF NOT EXISTS idx_radar_items_topic ON radar_items(topic)")

    def load_watchlists(self) -> list[dict]:
        if not self.config_path.exists():
            return []
        data = json.loads(self.config_path.read_text(encoding="utf-8"))
        watchlists = data.get("watchlists", [])
        if not isinstance(watchlists, list):
            raise ValueError("NOVA Radar config: 'watchlists' turi būti sąrašas.")
        result = []
        for entry in watchlists:
            if not isinstance(entry, dict):
                continue
            topic = str(entry.get("topic", "")).strip()
            if topic:
                result.append({
                    "category": str(entry.get("category", "Bendra")).strip() or "Bendra",
                    "topic": topic,
                    "enabled": bool(entry.get("enabled", True)),
                    "feeds": entry.get("feeds", []) if isinstance(entry.get("feeds", []), list) else [],
                })
        return [entry for entry in result if entry["enabled"]]

    def _rss_sources(self, feed: dict, limit: int = 3) -> list[dict]:
        """Read a configured RSS/Atom feed; feed text is treated as untrusted data."""
        raw_url = str(feed.get("url", ""))
        if "{query}" in raw_url:
            raw_url = raw_url.replace("{query}", quote_plus(str(feed.get("query", ""))))
        url = self._canonical_url(raw_url)
        if not url:
            raise ValueError("RSS šaltinis privalo naudoti viešą HTTPS URL.")
        response = requests.get(
            url,
            headers={"User-Agent": "NOVA-Radar/1.0 (local personal research assistant)"},
            timeout=20,
        )
        response.raise_for_status()
        root = ET.fromstring(response.content)
        entries = []
        for node in root.iter():
            if node.tag.rsplit("}", 1)[-1].casefold() not in ("item", "entry"):
                continue
            fields = {}
            link = ""
            for child in list(node):
                name = child.tag.rsplit("}", 1)[-1].casefold()
                value = " ".join("".join(child.itertext()).split())
                if name == "link":
                    link = child.attrib.get("href", "") or value or link
                elif name in ("title", "description", "summary", "content", "encoded", "pubdate", "published", "updated", "date"):
                    fields[name] = value
            link = urljoin(url, html.unescape(link))
            title = html.unescape(fields.get("title", "")).strip()
            raw_text = fields.get("encoded") or fields.get("content") or fields.get("summary") or fields.get("description", "")
            summary = re.sub(r"<[^>]+>", " ", html.unescape(raw_text))
            summary = " ".join(summary.split())[:5000]
            published = (
                fields.get("published") or fields.get("updated")
                or fields.get("pubdate") or fields.get("date") or ""
            )
            if title and link and summary:
                entries.append({
                    "title": title,
                    "url": link,
                    "text": summary,
                    "type": str(feed.get("type", "official_rss")),
                    "quality": str(feed.get("quality", "RSS / Atom kanalas; publikavimo data pateikiama pagal patį kanalą.")),
                    "published_at": published,
                })
            if len(entries) >= limit:
                break
        return entries

    @staticmethod
    def _is_fresh(item: dict, max_age_days: int) -> bool:
        """Reject dated items older than the configured monitoring window."""
        value = str(item.get("published_at", "")).strip()
        if not value:
            return True
        published = None
        try:
            published = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            try:
                published = parsedate_to_datetime(value)
            except (TypeError, ValueError, OverflowError):
                return True
        if published.tzinfo is None:
            published = published.replace(tzinfo=timezone.utc)
        cutoff = datetime.now(timezone.utc) - timedelta(days=max(1, max_age_days))
        return published.astimezone(timezone.utc) >= cutoff

    def _is_relevant_result(self, topic: str, item: dict) -> bool:
        """Apply deterministic topic relevance before a result enters the Radar database."""
        import re

        topic_l = topic.casefold()
        is_ai_agent_topic = (
            ("agent" in topic_l or "agentic" in topic_l)
            and ("ai" in topic_l or "llm" in topic_l or "dirbtin" in topic_l)
        )
        if is_ai_agent_topic:
            checker = getattr(self.source_provider, "_is_relevant_ai_agent_source", None)
            if callable(checker):
                return bool(checker(item))
            text = (str(item.get("title", "")) + " " + str(item.get("text", ""))).casefold()
            return any(term in text for term in ("ai agent", "agentic", "multi-agent", "llm agent"))

        stopwords = {
            "about", "latest", "new", "open", "source", "projects", "project",
            "and", "for", "the", "with", "from", "into", "technology", "technologies",
        }
        terms = {
            token for token in re.findall(r"[a-z0-9ąčęėįšųūž-]+", topic_l)
            if len(token) > 3 and token not in stopwords
        }
        if not terms:
            return True
        text = (str(item.get("title", "")) + " " + str(item.get("text", ""))).casefold()
        matches = sum(1 for term in terms if term in text)
        required = 2 if len(terms) >= 5 else 1
        return matches >= required

    def scan(self, topics: list[str] | None = None, max_results: int = 3) -> dict:
        """Collect fresh results and track first-seen/content changes; no model call."""
        if max_results < 1 or max_results > 10:
            raise ValueError("max_results turi būti nuo 1 iki 10.")
        watchlist_entries = self.load_watchlists() if topics is None else []
        feed_map = {entry["topic"]: entry["feeds"] for entry in watchlist_entries}
        try:
            radar_config = json.loads(self.config_path.read_text(encoding="utf-8"))
            max_age_days = int(radar_config.get("max_age_days", 30))
        except (OSError, ValueError, TypeError):
            max_age_days = 30
        if topics is None:
            topics = [entry["topic"] for entry in watchlist_entries]
        topics = list(dict.fromkeys(str(topic).strip() for topic in topics if str(topic).strip()))
        if not topics:
            raise ValueError("NOVA Radar neturi aktyvių stebimų temų.")

        started = self._now()
        started_clock = time.monotonic()
        task_id = uuid.uuid4().hex
        self._publish_event(
            "radar.scan.started",
            task_id=task_id,
            topics_checked=len(topics),
            max_results=max_results,
        )
        new_items, updated_items, errors = [], [], []
        checked = 0
        filtered = 0
        stale = 0

        for topic in topics:
            collectors = [
                ("general_web", "_web_search_sources"),
                ("research_paper", "_arxiv_sources"),
            ]
            if any(term in topic.casefold() for term in ("agent", "github", "project", "repo", "open source")):
                collectors.append(("github", "_github_sources"))
            for source_type, method_name in collectors:
                method = getattr(self.source_provider, method_name, None)
                if method is None:
                    errors.append(f"{topic}: nėra šaltinio rinktuvo {method_name}")
                    continue
                try:
                    found = method(topic, limit=max_results) or []
                except Exception as exc:
                    # GitHub's unauthenticated API quota is small; use public web search
                    # as a fallback, and accept only links on github.com.
                    if source_type == "github":
                        try:
                            fallback = self.source_provider._web_search_sources(
                                "site:github.com " + topic, limit=max_results
                            )
                            found = []
                            for candidate in fallback or []:
                                host = urlsplit(str(candidate.get("url", ""))).hostname or ""
                                if host.casefold() == "github.com" or host.casefold().endswith(".github.com"):
                                    candidate = dict(candidate)
                                    candidate["type"] = "github"
                                    candidate["quality"] = "GitHub projektas rastas per viešą paiešką; GitHub API kvota nepasiekiama."
                                    found.append(candidate)
                            if not found:
                                errors.append(f"{topic} / {source_type}: API klaida ({exc}); atsarginė paieška nerado tinkamų GitHub nuorodų.")
                        except Exception as fallback_exc:
                            errors.append(f"{topic} / {source_type}: API klaida ({exc}); atsarginė paieška: {fallback_exc}")
                            continue
                    else:
                        errors.append(f"{topic} / {source_type}: {type(exc).__name__}: {exc}")
                        continue
                for item in found:
                    checked += 1
                    title = " ".join(str(item.get("title", "")).split())[:500]
                    url = self._canonical_url(str(item.get("url", "")))
                    summary = " ".join(str(item.get("text", "")).split())[:5000]
                    actual_type = str(item.get("type") or source_type)[:80]
                    published_at = str(item.get("published_at", ""))[:100]
                    if not title or not url or len(summary) < 40:
                        continue
                    if not self._is_relevant_result(topic, item):
                        filtered += 1
                        continue
                    if not self._is_fresh(item, max_age_days):
                        stale += 1
                        continue
                    digest = self._content_hash(title, summary)
                    now = self._now()
                    with self._connect() as db:
                        row = db.execute(
                            "SELECT id, content_hash, change_count FROM radar_items WHERE topic=? AND url=?",
                            (topic, url),
                        ).fetchone()
                        if row is None:
                            cursor = db.execute(
                                """INSERT INTO radar_items
                                (topic,title,url,source_type,summary,published_at,content_hash,first_seen,last_seen)
                                VALUES (?,?,?,?,?,?,?,?,?)""",
                                (topic,title,url,actual_type,summary,published_at,digest,now,now),
                            )
                            new_items.append({
                                "id": cursor.lastrowid, "topic": topic, "title": title,
                                "url": url, "source_type": actual_type, "summary": summary,
                                "published_at": published_at,
                            })
                            self._publish_event(
                                "radar.item.discovered",
                                task_id=task_id,
                                item_id=cursor.lastrowid,
                                topic=topic[:160],
                                source_type=actual_type,
                            )
                        elif row[1] != digest:
                            db.execute(
                                """UPDATE radar_items SET title=?, source_type=?, summary=?, published_at=?,
                                content_hash=?, last_seen=?, change_count=change_count+1, is_read=0
                                WHERE id=?""",
                                (title,actual_type,summary,published_at,digest,now,row[0]),
                            )
                            updated_items.append({
                                "id": row[0], "topic": topic, "title": title,
                                "url": url, "source_type": actual_type, "summary": summary,
                                "published_at": published_at, "change_count": row[2] + 1,
                            })
                            self._publish_event(
                                "radar.item.updated",
                                task_id=task_id,
                                item_id=row[0],
                                topic=topic[:160],
                                source_type=actual_type,
                                change_count=row[2] + 1,
                            )
                        else:
                            db.execute("UPDATE radar_items SET last_seen=? WHERE id=?", (now,row[0]))

            # Configured RSS/Atom feeds provide a direct, frequently updated signal.
            for feed in feed_map.get(topic, []):
                if not isinstance(feed, dict):
                    continue
                try:
                    feed_items = self._rss_sources(feed, limit=max_results)
                except Exception as exc:
                    errors.append(f"{topic} / RSS {feed.get('name', feed.get('url', ''))}: {type(exc).__name__}: {exc}")
                    continue
                for item in feed_items:
                    checked += 1
                    title = " ".join(str(item.get("title", "")).split())[:500]
                    url = self._canonical_url(str(item.get("url", "")))
                    summary = " ".join(str(item.get("text", "")).split())[:5000]
                    actual_type = str(item.get("type") or "official_rss")[:80]
                    published_at = str(item.get("published_at", ""))[:100]
                    if not title or not url or len(summary) < 40:
                        continue
                    if not self._is_relevant_result(topic, item):
                        filtered += 1
                        continue
                    if not self._is_fresh(item, max_age_days):
                        stale += 1
                        continue
                    digest = self._content_hash(title, summary)
                    now = self._now()
                    with self._connect() as db:
                        row = db.execute(
                            "SELECT id, content_hash, change_count FROM radar_items WHERE topic=? AND url=?",
                            (topic, url),
                        ).fetchone()
                        if row is None:
                            cursor = db.execute(
                                """INSERT INTO radar_items
                                (topic,title,url,source_type,summary,published_at,content_hash,first_seen,last_seen)
                                VALUES (?,?,?,?,?,?,?,?,?)""",
                                (topic,title,url,actual_type,summary,published_at,digest,now,now),
                            )
                            new_items.append({
                                "id": cursor.lastrowid, "topic": topic, "title": title,
                                "url": url, "source_type": actual_type, "summary": summary,
                                "published_at": published_at,
                            })
                            self._publish_event(
                                "radar.item.discovered",
                                task_id=task_id,
                                item_id=cursor.lastrowid,
                                topic=topic[:160],
                                source_type=actual_type,
                            )
                        elif row[1] != digest:
                            db.execute(
                                """UPDATE radar_items SET title=?, source_type=?, summary=?, published_at=?,
                                content_hash=?, last_seen=?, change_count=change_count+1, is_read=0
                                WHERE id=?""",
                                (title,actual_type,summary,published_at,digest,now,row[0]),
                            )
                            updated_items.append({
                                "id": row[0], "topic": topic, "title": title,
                                "url": url, "source_type": actual_type, "summary": summary,
                                "published_at": published_at, "change_count": row[2] + 1,
                            })
                            self._publish_event(
                                "radar.item.updated",
                                task_id=task_id,
                                item_id=row[0],
                                topic=topic[:160],
                                source_type=actual_type,
                                change_count=row[2] + 1,
                            )
                        else:
                            db.execute("UPDATE radar_items SET last_seen=? WHERE id=?", (now,row[0]))

        completed = self._now()
        with self._connect() as db:
            cursor = db.execute(
                """INSERT INTO radar_runs
                (started_at,completed_at,topics_checked,items_checked,new_items,updated_items,errors)
                VALUES (?,?,?,?,?,?,?)""",
                (started,completed,len(topics),checked,len(new_items),len(updated_items),"\n".join(errors)[:12000]),
            )
            run_id = cursor.lastrowid

        report = {
            "run_id": run_id,
            "topics_checked": len(topics),
            "items_checked": checked,
            "filtered_items": filtered,
            "stale_items": stale,
            "new_items": new_items,
            "updated_items": updated_items,
            "errors": errors,
            "duration_seconds": round(time.monotonic() - started_clock, 2),
        }
        self._publish_event(
            "radar.scan.completed",
            task_id=task_id,
            run_id=run_id,
            topics_checked=len(topics),
            items_checked=checked,
            new_items=len(new_items),
            updated_items=len(updated_items),
            filtered_items=filtered,
            stale_items=stale,
            error_count=len(errors),
            duration_seconds=report["duration_seconds"],
        )
        return report

    def get_recent_items(self, limit: int = 20, unread_only: bool = False) -> list[dict]:
        limit = max(1, min(int(limit), 100))
        query = """SELECT id,topic,title,url,source_type,summary,published_at,first_seen,last_seen,change_count,is_read
                   FROM radar_items"""
        if unread_only:
            query += " WHERE is_read=0"
        query += " ORDER BY last_seen DESC LIMIT ?"
        with self._connect() as db:
            rows = db.execute(query, (limit,)).fetchall()
        keys = ("id","topic","title","url","source_type","summary","published_at","first_seen","last_seen","change_count","is_read")
        return [dict(zip(keys,row)) for row in rows]

    def mark_read(self, item_id: int) -> bool:
        with self._connect() as db:
            cursor = db.execute("UPDATE radar_items SET is_read=1 WHERE id=?", (int(item_id),))
            return cursor.rowcount > 0
