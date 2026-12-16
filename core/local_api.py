"""Read-only, loopback-only HTTP API for NOVA diagnostics and dashboards.

This module exposes status/metadata only. It has no POST/PUT/PATCH/DELETE
routes, no shell execution, no filesystem writes, and no remote bind mode.
"""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import sqlite3
from typing import Any
from urllib.parse import parse_qs, urlsplit

from core.agent_coordinator import PROFILES
from core.worker_manager import list_workers

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765
MAX_EVENT_LOG_BYTES = 1024 * 1024
MAX_EVENT_LIMIT = 100


def _json_response(handler: BaseHTTPRequestHandler, status: int, payload: dict[str, Any]) -> None:
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), default=str).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.end_headers()
    handler.wfile.write(body)


def _read_events(project_root: Path, limit: int = MAX_EVENT_LIMIT) -> list[dict[str, Any]]:
    path = project_root / "logs" / "collaboration_events.jsonl"
    try:
        with path.open("rb") as stream:
            stream.seek(0, os.SEEK_END)
            size = stream.tell()
            stream.seek(max(0, size - MAX_EVENT_LOG_BYTES))
            raw = stream.read(MAX_EVENT_LOG_BYTES)
        lines = raw.decode("utf-8", errors="replace").splitlines()
    except OSError:
        return []
    events: list[dict[str, Any]] = []
    for line in lines[-MAX_EVENT_LIMIT * 2:]:
        try:
            item = json.loads(line)
        except (json.JSONDecodeError, TypeError):
            continue
        if isinstance(item, dict) and isinstance(item.get("event"), str):
            events.append(item)
    return list(reversed(events[-max(1, min(int(limit), MAX_EVENT_LIMIT)):]))


def _db_counts(path: Path, queries: dict[str, str]) -> dict[str, int]:
    if not path.is_file():
        return {key: 0 for key in queries}
    try:
        uri = path.resolve().as_uri() + "?mode=ro"
        with sqlite3.connect(uri, uri=True, timeout=1.0) as connection:
            result: dict[str, int] = {}
            for key, sql in queries.items():
                try:
                    row = connection.execute(sql).fetchone()
                    result[key] = int(row[0] or 0) if row else 0
                except sqlite3.Error:
                    result[key] = 0
            return result
    except (OSError, sqlite3.Error, ValueError):
        return {key: 0 for key in queries}


def _learning_summary(project_root: Path) -> dict[str, Any]:
    db = project_root / "nova_knowledge.db"
    counts = _db_counts(db, {
        "learned_topics": "SELECT COUNT(*) FROM learned_topics",
        "learned_skills": "SELECT COUNT(*) FROM learned_skills",
        "research_runs": "SELECT COUNT(*) FROM research_runs",
        "research_sources": "SELECT COUNT(*) FROM research_sources",
        "skill_assessments": "SELECT COUNT(*) FROM skill_assessments",
    })
    latest_topic = None
    if db.is_file():
        try:
            uri = db.resolve().as_uri() + "?mode=ro"
            with sqlite3.connect(uri, uri=True, timeout=1.0) as connection:
                row = connection.execute(
                    "SELECT topic, learned_at FROM learned_topics ORDER BY learned_at DESC LIMIT 1"
                ).fetchone()
                if row:
                    latest_topic = {"topic": str(row[0])[:160], "learned_at": str(row[1])[:80]}
        except sqlite3.Error:
            pass
    return {"database": "nova_knowledge.db", "counts": counts, "latest_topic": latest_topic}


def _memory_summary(project_root: Path) -> dict[str, Any]:
    counts = _db_counts(project_root / "nova_memory.db", {
        "chat_messages": "SELECT COUNT(*) FROM chat_messages",
        "memories": "SELECT COUNT(*) FROM memories",
    })
    return {"database": "nova_memory.db", "counts": counts, "content_exposed": False}


def _skill_summary(project_root: Path) -> list[dict[str, Any]]:
    path = project_root / "skills" / "registry.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return []
    records = data.get("skills", []) if isinstance(data, dict) else []
    safe_fields = ("id", "name", "category", "status", "execution_mode", "requires_confirmation", "license")
    return [
        {key: item.get(key) for key in safe_fields if key in item}
        for item in records if isinstance(item, dict)
    ][:200]


def _integration_summary(project_root: Path) -> list[dict[str, Any]]:
    """Expose only safe integration metadata; never expose tokens or local paths."""
    path = project_root / "integrations" / "integrations.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return []
    records = data.get("integrations", []) if isinstance(data, dict) else []
    safe_fields = ("id", "name", "role", "status", "enabled", "version", "execution_mode")
    return [
        {key: item.get(key) for key in safe_fields if key in item}
        for item in records if isinstance(item, dict)
    ][:100]


def _agent_summary(project_root: Path) -> list[dict[str, Any]]:
    activity: dict[str, dict[str, Any]] = {}
    for event in reversed(_read_events(project_root, MAX_EVENT_LIMIT)):
        key = event.get("agent_key")
        name = event.get("agent_name")
        if not isinstance(key, str):
            continue
        item = activity.setdefault(key, {})
        event_type = event.get("event", "")
        if event_type.endswith(".started"):
            item.update({"state": "running", "started_at": event.get("timestamp")})
        elif event_type.endswith(".completed"):
            item.update({"state": "completed", "completed_at": event.get("timestamp")})
        elif event_type.endswith(".failed"):
            item.update({"state": "failed", "failed_at": event.get("timestamp")})
        if isinstance(name, str):
            item["name"] = name
    result = []
    for key, profile in PROFILES.items():
        state = activity.get(key, {})
        result.append({
            "id": key,
            "name": profile.name,
            "description": profile.description,
            "state": state.get("state", "idle"),
            "last_activity": state.get("completed_at") or state.get("failed_at") or state.get("started_at"),
        })
    return result


def _worker_summary(project_root: Path) -> list[dict[str, Any]]:
    """Expose the worker catalogue and latest runtime state without task content."""
    activity: dict[str, dict[str, Any]] = {}
    for event in reversed(_read_events(project_root, MAX_EVENT_LIMIT)):
        worker_id = event.get("worker_id")
        if not isinstance(worker_id, str):
            continue
        item = activity.setdefault(worker_id, {})
        event_type = event.get("event", "")
        if event_type == "worker.started":
            item.update({"state": "running", "started_at": event.get("timestamp")})
        elif event_type == "worker.completed":
            item.update({"state": "completed", "completed_at": event.get("timestamp")})
        elif event_type == "worker.failed":
            item.update({"state": "failed", "failed_at": event.get("timestamp")})
    result = []
    for worker in list_workers():
        state = activity.get(worker["id"], {})
        result.append({
            **worker,
            "state": state.get("state", "idle"),
            "last_activity": state.get("completed_at") or state.get("failed_at") or state.get("started_at"),
        })
    return result


def _status(project_root: Path) -> dict[str, Any]:
    events = _read_events(project_root, MAX_EVENT_LIMIT)
    last_event = events[0] if events else {}
    latest_run = next(
        (event for event in events if event.get("event") == "collaboration.started"),
        {},
    )
    return {
        "service": "NOVA Local API",
        "api_version": "1.0",
        "api_status": "online",
        "backend": latest_run.get("backend") or os.environ.get("NOVA_AI_BACKEND", "unknown"),
        "model": latest_run.get("model") or os.environ.get("NOVA_OPENJARVIS_MODEL") or os.environ.get("NOVA_OLLAMA_MODEL") or "unknown",
        "openjarvis_url": os.environ.get("NOVA_OPENJARVIS_URL", "http://127.0.0.1:8000"),
        "last_event": last_event.get("event"),
        "last_event_at": last_event.get("timestamp"),
        "last_run_at": latest_run.get("timestamp"),
        "bind": "127.0.0.1",
        "read_only": True,
    }


def make_handler(project_root: Path = PROJECT_ROOT):
    root = Path(project_root).resolve()

    class NOVALocalAPIHandler(BaseHTTPRequestHandler):
        server_version = "NOVA-LocalAPI/1.0"
        sys_version = ""

        def log_message(self, fmt: str, *args: Any) -> None:
            # Keep request logs quiet; avoid writing user query strings to console.
            return

        def _send(self, status: int, payload: dict[str, Any]) -> None:
            _json_response(self, status, payload)

        def do_GET(self) -> None:
            parsed = urlsplit(self.path)
            route = parsed.path.rstrip("/") or "/"
            if route == "/health":
                self._send(200, {"status": "ok", "service": "nova-local-api"})
                return
            routes = {
                "/api/v1/status": lambda: _status(root),
                "/api/v1/agents": lambda: {"agents": _agent_summary(root)},
                "/api/v1/workers": lambda: {"workers": _worker_summary(root)},
                "/api/v1/skills": lambda: {"skills": _skill_summary(root)},
                "/api/v1/integrations": lambda: {"integrations": _integration_summary(root)},
                "/api/v1/learning": lambda: _learning_summary(root),
                "/api/v1/memory": lambda: _memory_summary(root),
                "/api/v1/radar": lambda: {
                    "config": _read_radar_config(root),
                    "counts": _db_counts(root / "nova_knowledge.db", {
                        "items": "SELECT COUNT(*) FROM radar_items",
                        "runs": "SELECT COUNT(*) FROM radar_runs",
                        "unread_items": "SELECT COUNT(*) FROM radar_items WHERE is_read = 0",
                    }),
                },
            }
            if route == "/api/v1/events":
                query = parse_qs(parsed.query)
                try:
                    limit = int(query.get("limit", ["25"])[0])
                except (TypeError, ValueError):
                    self._send(400, {"error": "limit must be an integer"})
                    return
                if not 1 <= limit <= MAX_EVENT_LIMIT:
                    self._send(400, {"error": f"limit must be between 1 and {MAX_EVENT_LIMIT}"})
                    return
                self._send(200, {"events": _read_events(root, limit), "limit": limit})
                return
            provider = routes.get(route)
            if provider is None:
                self._send(404, {"error": "not_found"})
                return
            try:
                self._send(200, provider())
            except Exception:
                self._send(500, {"error": "internal_error"})

        def _method_not_allowed(self) -> None:
            self.send_response(405)
            self.send_header("Allow", "GET")
            self.send_header("Content-Length", "0")
            self.end_headers()

        do_POST = _method_not_allowed
        do_PUT = _method_not_allowed
        do_PATCH = _method_not_allowed
        do_DELETE = _method_not_allowed

    return NOVALocalAPIHandler


def _read_radar_config(project_root: Path) -> dict[str, Any]:
    path = project_root / "config" / "nova_radar.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return {
            "enabled": bool(data.get("enabled", False)),
            "interval_hours": int(data.get("interval_hours", 6)),
            "watchlists": len(data.get("watchlists", [])),
        }
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return {"enabled": False, "interval_hours": None, "watchlists": 0}


def create_server(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT, project_root: Path = PROJECT_ROOT):
    if host not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError("NOVA Local API can bind only to loopback addresses")
    if not isinstance(port, int) or not 0 <= port <= 65535:
        raise ValueError("Invalid local API port")
    server = ThreadingHTTPServer((host, port), make_handler(project_root))
    server.daemon_threads = True
    return server


def main() -> None:
    host = DEFAULT_HOST
    port = int(os.environ.get("NOVA_LOCAL_API_PORT", str(DEFAULT_PORT)))
    server = create_server(host, port)
    print(f"NOVA Local API listening at http://{host}:{server.server_port}")
    print("Read-only endpoints: /health, /api/v1/status, /api/v1/agents, /api/v1/events, /api/v1/skills, /api/v1/integrations, /api/v1/learning, /api/v1/memory, /api/v1/radar")
    try:
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        print("Stopping NOVA Local API...")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
