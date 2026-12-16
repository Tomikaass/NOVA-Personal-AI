# Optional integrations

The adapters are included as source code, but the per-machine server configuration is not.
Copy mcp_servers.example.json to mcp_servers.json, set each command/argument/cwd for your own machine, and only then enable a server. Never commit the generated mcp_servers.json.

The Sculta adapter requires explicit approval for tool execution. The OhMyGame adapter keeps a read-only allowlist; opening a project requires separate approval. Voicebox is optional and Lithuanian speech continues to use Edge TTS.
