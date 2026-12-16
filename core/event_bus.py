"""Small synchronous in-process event bus for NOVA.

The bus is deliberately local-only: it does not open ports, spawn workers, or
execute event payloads. Subscribers receive isolated copies of event records.
"""
from __future__ import annotations

from collections import deque
from copy import deepcopy
import json
import threading
from typing import Any, Callable, Mapping
from uuid import uuid4

EventHandler = Callable[[dict[str, Any]], None]
EventSink = Callable[[dict[str, Any]], None]


class EventBus:
    """Thread-safe event dispatcher with bounded history and isolated handlers."""

    def __init__(self, *, max_history: int = 500, sink: EventSink | None = None):
        if not isinstance(max_history, int) or max_history < 1:
            raise ValueError("max_history must be a positive integer")
        self._history: deque[dict[str, Any]] = deque(maxlen=max_history)
        self._sink = sink
        self._handlers: dict[str, dict[str, EventHandler]] = {}
        self._lock = threading.RLock()
        self._handler_errors: deque[dict[str, str]] = deque(maxlen=50)

    def subscribe(self, event_type: str, handler: EventHandler) -> Callable[[], None]:
        """Subscribe to one event type or '*' and return an unsubscribe function."""
        if not isinstance(event_type, str) or not event_type.strip():
            raise ValueError("event_type must be a non-empty string")
        if not callable(handler):
            raise TypeError("handler must be callable")
        token = uuid4().hex
        with self._lock:
            self._handlers.setdefault(event_type.strip(), {})[token] = handler

        def unsubscribe() -> None:
            with self._lock:
                bucket = self._handlers.get(event_type.strip())
                if bucket:
                    bucket.pop(token, None)
                    if not bucket:
                        self._handlers.pop(event_type.strip(), None)

        return unsubscribe

    def publish(self, record: Mapping[str, Any]) -> dict[str, Any]:
        """Publish a JSON-safe event record; subscriber failures never block peers."""
        if not isinstance(record, Mapping):
            raise TypeError("event record must be a mapping")
        try:
            event = deepcopy(dict(record))
            encoded = json.dumps(event, ensure_ascii=False, default=None)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"event record must contain JSON-serializable values: {exc}") from exc
        if len(encoded.encode("utf-8")) > 64 * 1024:
            raise ValueError("event record exceeds the 64 KiB limit")
        event_type = event.get("event") or event.get("type")
        if not isinstance(event_type, str) or not event_type.strip():
            raise ValueError("event record requires a non-empty 'event' or 'type' field")

        with self._lock:
            self._history.append(event)
            handlers = tuple(self._handlers.get(event_type, {}).values()) + tuple(
                self._handlers.get("*", {}).values()
            )

        if self._sink is not None:
            try:
                self._sink(deepcopy(event))
            except Exception as exc:
                self._record_error("sink", exc)

        for handler in handlers:
            try:
                handler(deepcopy(event))
            except Exception as exc:
                self._record_error(getattr(handler, "__name__", "handler"), exc)
        return deepcopy(event)

    def history(self, *, event_type: str | None = None, limit: int = 100) -> tuple[dict[str, Any], ...]:
        """Return newest matching records first, bounded by the requested limit."""
        if not isinstance(limit, int) or limit < 1:
            raise ValueError("limit must be a positive integer")
        with self._lock:
            records = list(self._history)
        if event_type is not None:
            records = [item for item in records if (item.get("event") or item.get("type")) == event_type]
        return tuple(deepcopy(item) for item in reversed(records[-limit:]))

    def handler_errors(self) -> tuple[dict[str, str], ...]:
        """Return recent isolated subscriber/sink errors for diagnostics."""
        with self._lock:
            return tuple(dict(item) for item in self._handler_errors)

    def _record_error(self, component: str, exc: Exception) -> None:
        with self._lock:
            self._handler_errors.append({
                "component": str(component)[:80],
                "error_type": type(exc).__name__,
                "message": str(exc)[:300],
            })
