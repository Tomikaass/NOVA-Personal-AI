"""Bounded Python entry point for NOVA's isolated Node MCP client."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "integrations" / "mcp-node" / "nova_mcp_client.mjs"


class MCPIntegrationError(RuntimeError):
    pass


def _invoke(server_id: str, action: str, tool_name: str | None = None,
            arguments: dict[str, Any] | None = None, timeout: int = 30) -> dict[str, Any]:
    if server_id not in {"sculta", "ohmygame"}:
        raise ValueError("Unsupported NOVA MCP integration.")
    if action not in {"list", "call"}:
        raise ValueError("Unsupported MCP action.")
    if timeout < 1 or timeout > 180:
        raise ValueError("MCP timeout must be between 1 and 180 seconds.")
    node = shutil.which("node")
    if not node:
        raise MCPIntegrationError("Node.js nerastas PATH aplinkoje.")
    if not SCRIPT.is_file():
        raise MCPIntegrationError("NOVA MCP klientas nerastas.")
    command = [node, str(SCRIPT), server_id, action]
    if action == "call":
        if not tool_name:
            raise ValueError("Tool name is required.")
        command.extend([tool_name, json.dumps(arguments or {}, ensure_ascii=False)])
    env = os.environ.copy()
    env["NO_COLOR"] = "1"
    try:
        result = subprocess.run(
            command, cwd=ROOT, env=env, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout, shell=False,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise MCPIntegrationError(f"MCP užklausa viršijo {timeout} s limitą.") from exc
    if result.returncode:
        message = (result.stderr or result.stdout or "MCP server error").strip()
        raise MCPIntegrationError(message[-3000:])
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise MCPIntegrationError("MCP klientas grąžino netinkamą JSON.") from exc
    if not isinstance(payload, dict):
        raise MCPIntegrationError("MCP atsakymo struktūra netinkama.")
    return payload


def list_tools(server_id: str, timeout: int = 20) -> dict[str, Any]:
    return _invoke(server_id, "list", timeout=timeout)


def call_tool(server_id: str, tool_name: str, arguments: dict[str, Any] | None = None,
              timeout: int = 90) -> dict[str, Any]:
    return _invoke(server_id, "call", tool_name, arguments, timeout)
