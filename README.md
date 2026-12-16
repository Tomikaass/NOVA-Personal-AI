# NOVA — Local-First Personal AI

NOVA is a personal AI assistant project built around a local-first architecture. It combines a Python desktop application, a multi-agent coordination layer, a learning and research engine, a read-only local diagnostics API, and a React command-centre dashboard.

**Public showcase build:** this repository contains selected source code and setup examples. It does not contain personal databases, conversation history, API keys, local model weights, private integration configuration, or unfinished human 3D avatar assets.

## Highlights
- Local AI backends: Ollama and an OpenJarvis-compatible local endpoint.
- Specialist agent routing and worker lifecycle events.
- Source-grounded learning and research orchestration.
- Lithuanian speech output and optional speech input.
- Read-only loopback diagnostics API for dashboard status, agents, workers, skills, learning counts, memory counts, and events.
- React 19 + Vite command-centre dashboard with live status, integrations, learning, memory, voice and creative-studio sections.
- Explicit confirmation boundaries for consequential desktop and integration actions.

## Architecture
- `nova.py` — PySide6 desktop entry point.
- `core/` — AI engine, orchestration, event bus, local API, workers, skill runtime and research components.
- `nova_learning.py` — learning and research persistence layer.
- `dashboard/` — React dashboard and local Vite proxy.
- `skills/research-official-sources/` — NOVA-authored evidence-focused research skill.
- `tests/` — automated Python regression tests.

See `docs/ARCHITECTURE.md`, `docs/FEATURES.md`, and `docs/ROADMAP.md`.

## Requirements
- Windows 10/11 (desktop UI), Python 3.12 recommended.
- Node.js 20+ and npm for the dashboard.
- Ollama or a separately installed OpenJarvis server and a locally available model.
- Optional microphone and Windows speech permissions for voice input.

## Quick start

Create a virtual environment and install Python dependencies:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Configure a local backend in the current PowerShell session:

```powershell
$env:NOVA_AI_BACKEND = "ollama"
$env:NOVA_OLLAMA_MODEL = "qwen3.5:2b"
```

For an OpenJarvis server already running locally:

```powershell
$env:NOVA_AI_BACKEND = "openjarvis"
$env:NOVA_OPENJARVIS_URL = "http://127.0.0.1:8000"
$env:NOVA_OPENJARVIS_MODEL = "qwen3.5:2b"
```

Start the desktop application:

```powershell
python nova.py
```

Start the dashboard separately:

```powershell
# Terminal 1 — read-only local API
python -m core.local_api

# Terminal 2 — dashboard
cd dashboard
npm ci
npm run dev
```

Open `http://127.0.0.1:4173`. The dashboard uses a local Vite proxy to reach NOVA's loopback API. The desktop chat bridge is available only while NOVA Desktop is running.

## Verification

```powershell
python -m unittest discover -s tests -v
python -m compileall -q core nova.py nova_learning.py nova_lithuanian.py nova_voice.py tests
cd dashboard
npm ci
npm run build
```

## Security and privacy
- Keep `.env`, tokens, passwords, databases, logs, backups, user files and model weights out of Git.
- The diagnostics API binds to loopback addresses only and is read-only.
- Configure third-party MCP integrations locally; do not commit personal MCP server settings or credentials.
- Review every new dependency and integration before enabling it.

## Scope and limitations
This public showcase is not a one-click installer. OpenJarvis, Ollama models, optional integrations and operating-system permissions are provisioned separately. Some optional skill packs and local integration settings are intentionally not bundled.

## License
The NOVA-authored source in this repository is offered under the MIT License. Third-party dependencies and optional tools retain their own licenses and terms.
