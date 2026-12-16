"""OhMyGame MCP adapter with read-only defaults and explicit project selection."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import time
from typing import Any

from integrations.mcp_client import call_tool, list_tools

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "integrations" / "mcp_servers.json"

READ_ONLY_TOOLS = {
    "list_projects",
    "get_project",
    "get_job",
    "wait_job",
    "inspect_media_models",
    "canvas_read",
    "project_guide",
    "web_fetch",
    "panel_screenshot",
    "asset_search",
    "list_background_removal_models",
}
SESSION_TOOLS = {"open_project"}


class OhMyGameError(RuntimeError):
    pass


class OhMyGameBridge:
    def _server_config(self) -> dict[str, Any]:
        try:
            data = json.loads(CONFIG.read_text(encoding="utf-8"))
            server = data["servers"]["ohmygame"]
        except (OSError, KeyError, TypeError, json.JSONDecodeError) as exc:
            raise OhMyGameError("OhMyGame MCP konfigūracija nerasta arba netinkama.") from exc
        if not server.get("enabled") or not server.get("command"):
            raise OhMyGameError("OhMyGame MCP išjungtas arba dar nesukonfigūruotas.")
        return server

    def is_configured(self) -> bool:
        try:
            server = self._server_config()
            return bool(server.get("command") and server.get("args"))
        except OhMyGameError:
            return False

    def _ensure_app_running(self) -> None:
        """Launch the user-level OhMyGame app if it is closed; never duplicate a running app."""
        if os.name != "nt":
            return
        server = self._server_config()
        executable = Path(str(server.get("command", "")))
        if not executable.is_file():
            raise OhMyGameError("OhMyGame programa nerasta nurodytame diegimo kelyje.")

        image_name = executable.name
        running = False
        try:
            result = subprocess.run(
                ["tasklist", "/FI", f"IMAGENAME eq {image_name}", "/FO", "CSV", "/NH"],
                capture_output=True, text=True, timeout=5, check=False,
            )
            running = image_name.casefold() in (result.stdout or "").casefold()
        except (OSError, subprocess.SubprocessError):
            running = False

        if not running:
            flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(
                subprocess, "DETACHED_PROCESS", 0
            )
            try:
                subprocess.Popen(
                    [str(executable)],
                    cwd=str(executable.parent),
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=flags,
                )
            except OSError as exc:
                raise OhMyGameError("Nepavyko paleisti OhMyGame programos.") from exc
            # The desktop app creates the authenticated endpoint consumed by
            # its official stdio launcher. Give it time to initialize.
            time.sleep(8)

    def list_tools(self) -> dict[str, Any]:
        self._server_config()
        self._ensure_app_running()
        return list_tools("ohmygame")

    def call_read_only(
        self,
        tool_name: str,
        arguments: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if tool_name not in READ_ONLY_TOOLS:
            raise OhMyGameError(
                f"OhMyGame įrankis '{tool_name}' nėra NOVA read-only allowlist sąraše."
            )
        self._server_config()
        self._ensure_app_running()
        return call_tool("ohmygame", tool_name, arguments or {}, timeout=60)

    def open_project(self, project: str, *, approved: bool = False) -> dict[str, Any]:
        if approved is not True:
            raise PermissionError(
                "OhMyGame projekto pasirinkimui būtinas aiškus naudotojo patvirtinimas."
            )
        if not isinstance(project, str) or not project.strip() or len(project) > 4096:
            raise ValueError("OhMyGame projekto ID arba kelias turi būti 1–4096 simbolių.")
        self._server_config()
        self._ensure_app_running()
        return call_tool(
            "ohmygame", "open_project", {"project": project.strip()}, timeout=60
        )
