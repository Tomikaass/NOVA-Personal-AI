# NOVA feature overview

| Area | Capability | Boundary |
|---|---|---|
| AI backend | Ollama / OpenJarvis routing | Requires a local service and model |
| Agent network | Specialist routing and multi-agent orchestration | Model output remains untrusted until validated |
| Learning | Topic research, notes, SQLite persistence | Local database is not included |
| Research | Official-source search and evidence-focused reporting | Search evidence is distinguished from opened-page evidence |
| Voice | Lithuanian Edge TTS, optional speech recognition | Requires audio devices and OS permissions |
| Dashboard | Live local status, agents, workers, learning and integration views | Local API is read-only |
| Memory | Private local persistence | Dashboard exposes counters only, not message content |
| Integrations | Adapter architecture for selected tools | Personal MCP server configuration is not included |

The public showcase intentionally removes the unfinished human 3D avatar from the dashboard. The main dashboard uses a NOVA identity mark instead; the optional small robot mascot remains available through its dashboard controls.
