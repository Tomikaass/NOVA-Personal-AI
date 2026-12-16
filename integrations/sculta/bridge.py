"""Sculta MCP adapter with bounded, project-local output paths."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from integrations.mcp_client import call_tool

ROOT = Path(__file__).resolve().parents[2]
STAGING = ROOT / "integrations" / "staging" / "sculta"
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,47}$")


class ScultaError(RuntimeError):
    pass


class ScultaBridge:
    def __init__(self, timeout: int = 120):
        if not 1 <= timeout <= 120:
            raise ValueError("Sculta timeout must be between 1 and 120 seconds.")
        self.timeout = timeout
        STAGING.mkdir(parents=True, exist_ok=True)

    def evaluate(self, code: str, name: str = "nova-model",
                 size: int = 512, view: str = "iso") -> dict[str, Any]:
        if not isinstance(code, str) or not code.strip() or len(code) > 20000:
            raise ValueError("Sculta-Pipe kodas turi būti 1–20000 simbolių.")
        if re.search(r"\bload\s*\(", code, flags=re.IGNORECASE):
            raise ValueError("Pradinis Sculta adapteris neleidžia importuoti failų iš disko.")
        if not NAME_RE.fullmatch(name):
            raise ValueError("Modelio pavadinime leidžiami tik raidiniai skaitiniai simboliai, _ ir -.")
        if not 128 <= int(size) <= 1024:
            raise ValueError("Peržiūros dydis turi būti 128–1024 px.")
        if view not in {"quad", "front", "back", "right", "left", "top", "iso"}:
            raise ValueError("Nepalaikomas Sculta peržiūros kampas.")
        glb = f"{name}.glb"
        png = f"{name}.png"
        result = call_tool(
            "sculta", "eval",
            {"code": code, "strict": True, "out": [glb, png], "size": int(size), "view": view},
            timeout=self.timeout,
        )
        payload = result.get("result", {})
        if payload.get("isError"):
            raise ScultaError("Sculta atmetė modelio generavimą.")
        text = "\n".join(
            item.get("text", "") for item in payload.get("content", [])
            if isinstance(item, dict) and item.get("type") == "text"
        )
        glb_path = STAGING / glb
        png_path = STAGING / png
        if not glb_path.is_file() or glb_path.stat().st_size == 0:
            raise ScultaError("Sculta negrąžino GLB failo.")
        if glb_path.stat().st_size > 100 * 1024 * 1024:
            raise ScultaError("Sculta GLB išvestis viršija 100 MB ribą.")
        return {
            "ok": True,
            "geometry_verified": "WT=ok" in text and "NM=0" in text,
            "summary": text[:4000],
            "files": [str(glb_path.relative_to(ROOT)), str(png_path.relative_to(ROOT)) if png_path.is_file() else None],
            "license": "GPL-3.0-or-later",
        }

    def inspect(self, part: str | None = None, lint: bool = True) -> dict[str, Any]:
        raise ScultaError(
            "Sculta scene state is session-local. The NOVA adapter opens a fresh MCP session per call; "
            "use evaluate(), which performs strict geometry validation and returns its report."
        )
