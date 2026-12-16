"""JSONL persistence adapter for NOVA collaboration lifecycle events."""
from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any, Mapping

from core.event_bus import EventBus

_LOCK = threading.Lock()
_DEFAULT_LOG = Path(__file__).resolve().parents[1] / "logs" / "collaboration_events.jsonl"


def _write_jsonl(event: dict[str, Any], path: Path = _DEFAULT_LOG) -> None:
    try:
        record = json.dumps(dict(event), ensure_ascii=False, default=str)
        path.parent.mkdir(parents=True, exist_ok=True)
        with _LOCK:
            with path.open("a", encoding="utf-8", newline="\n") as stream:
                stream.write(record + "\n")
    except (OSError, TypeError, ValueError):
        # Observability must never interrupt the user's main task.
        return


# Shared local bus: future Radar, Learning, Skills and API components can
# subscribe without coupling themselves to the collaboration orchestrator.
COLLABORATION_EVENT_BUS = EventBus(
    max_history=500,
    sink=lambda event: _write_jsonl(event, _DEFAULT_LOG),
)


def append_collaboration_event(
    event: Mapping[str, Any],
    *,
    log_path: str | Path | None = None,
) -> None:
    """Publish an event and persist it; custom paths remain isolated for tests."""
    if not isinstance(event, Mapping):
        return
    if log_path is not None:
        _write_jsonl(dict(event), Path(log_path))
        return
    COLLABORATION_EVENT_BUS.publish(event)
