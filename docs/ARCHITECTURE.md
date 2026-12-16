# NOVA architecture

## Runtime layers
1. Desktop shell (nova.py) — PySide6 application, chat UI, microphone and audio workers, and user-facing confirmation dialogs.
2. AI engine (core/ai_engine.py) — normalizes chat requests and routes them to Ollama or OpenJarvis.
3. Agent coordination (core/agent_coordinator.py, core/multi_agent_orchestrator.py) — specialist selection, multi-agent execution, and result aggregation.
4. Learning and research (nova_learning.py, core/research_orchestrator.py, core/internet_intelligence.py) — topic research, source handling, evidence checks, and SQLite persistence.
5. Runtime services (core/event_bus.py, core/worker_manager.py, core/collaboration_event_log.py) — worker lifecycle and observable events.
6. Local diagnostics API (core/local_api.py) — loopback-only, GET-only endpoints for dashboard status. It exposes metadata and counters rather than memory contents.
7. Dashboard (dashboard/) — React UI served by Vite; /api and /health are proxied to the local diagnostics API, while /desktop-api is proxied to the desktop bridge when that process is running.

## Trust boundaries
- Model output is not treated as proof that an external action succeeded.
- The local diagnostics API rejects non-loopback binds and write methods.
- Desktop actions and integration operations retain confirmation checks.
- User data, credentials, local databases, model files, and per-machine configuration are excluded from this public repository.
- Optional external integrations must be installed and configured separately.
