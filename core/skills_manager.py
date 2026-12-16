"""Safe, local registry for NOVA Agent Skills.

This manager catalogs skills and checks their metadata. It never executes
third-party scripts, installs dependencies, or grants tool permissions.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SKILLS_ROOT = PROJECT_ROOT / "skills"
REGISTRY_PATH = SKILLS_ROOT / "registry.json"
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,63}$")


@dataclass
class SkillRecord:
    id: str
    name: str
    description: str
    source: str
    license: str
    category: str
    status: str = "catalogued"
    installed_path: str | None = None
    execution_mode: str = "knowledge_only"
    requires_confirmation: bool = True


class SkillsManager:
    """Manage a curated skill catalog with fail-closed validation."""

    ALLOWED_STATUSES = {"catalogued", "staged", "enabled", "disabled", "blocked"}
    ALLOWED_MODES = {"knowledge_only", "manual_review", "tool_assisted"}

    def __init__(self, registry_path: Path | None = None, skills_root: Path | None = None):
        self.skills_root = (skills_root or SKILLS_ROOT).resolve()
        self.registry_path = (registry_path or REGISTRY_PATH).resolve()
        self.skills_root.mkdir(parents=True, exist_ok=True)
        self.registry_path.parent.mkdir(parents=True, exist_ok=True)
        if not self.registry_path.exists():
            self._write({"schema_version": 1, "skills": []})

    def _read(self) -> dict[str, Any]:
        try:
            data = json.loads(self.registry_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"Skills registry cannot be read: {exc}") from exc
        if not isinstance(data, dict) or not isinstance(data.get("skills"), list):
            raise ValueError("Invalid skills registry structure")
        return data

    def _write(self, data: dict[str, Any]) -> None:
        tmp = self.registry_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        tmp.replace(self.registry_path)

    def list_skills(self) -> list[dict[str, Any]]:
        return self._read()["skills"]

    def get(self, skill_id: str) -> dict[str, Any]:
        for item in self.list_skills():
            if item.get("id") == skill_id:
                return item
        raise KeyError(skill_id)

    def register(self, record: dict[str, Any]) -> dict[str, Any]:
        skill_id = str(record.get("id", ""))
        if not SLUG_RE.fullmatch(skill_id):
            raise ValueError("Skill id must be a lowercase slug")
        status = record.get("status", "catalogued")
        mode = record.get("execution_mode", "knowledge_only")
        if status not in self.ALLOWED_STATUSES or mode not in self.ALLOWED_MODES:
            raise ValueError("Unsupported status or execution mode")
        if record.get("license") in (None, "", "unknown"):
            raise ValueError("Unknown license: skill cannot be staged or enabled")
        data = self._read()
        for index, existing in enumerate(data["skills"]):
            if existing.get("id") == skill_id:
                data["skills"][index] = {**existing, **record}
                self._write(data)
                return data["skills"][index]
        data["skills"].append(record)
        self._write(data)
        return record

    def set_status(self, skill_id: str, status: str) -> dict[str, Any]:
        if status not in self.ALLOWED_STATUSES:
            raise ValueError(f"Unsupported status: {status}")
        data = self._read()
        for item in data["skills"]:
            if item.get("id") == skill_id:
                if status in {"staged", "enabled"}:
                    if item.get("license") in (None, "", "unknown"):
                        raise ValueError("Cannot stage or enable a skill with unknown license")
                    if not item.get("security_reviewed", False):
                        raise ValueError("Security review required before staging/enabling")
                    if not item.get("source_verified", False):
                        raise ValueError("Source verification required before staging/enabling")
                if status == "enabled" and item.get("execution_mode") != "knowledge_only":
                    raise ValueError("Tool-executing skills require a separate permission integration")
                item["status"] = status
                self._write(data)
                return item
        raise KeyError(skill_id)

    def audit_skill_dir(self, skill_id: str) -> dict[str, Any]:
        """Check a staged local skill's structure; do not execute any content."""
        item = self.get(skill_id)
        relative = item.get("installed_path")
        if not relative:
            return {"id": skill_id, "ok": False, "reason": "No installed_path"}
        candidate = (self.skills_root / relative).resolve()
        if self.skills_root not in candidate.parents:
            return {"id": skill_id, "ok": False, "reason": "Path escapes skills directory"}
        skill_md = candidate / "SKILL.md"
        if not skill_md.is_file():
            return {"id": skill_id, "ok": False, "reason": "SKILL.md missing"}
        content = skill_md.read_text(encoding="utf-8")
        has_frontmatter = content.startswith("---\n") and "\n---" in content[4:]
        has_description = bool(re.search(r"(?im)^description:\s*\S", content))
        return {
            "id": skill_id,
            "ok": has_frontmatter and has_description,
            "skill_md": str(skill_md),
            "has_frontmatter": has_frontmatter,
            "has_description": has_description,
            "scripts_present": any(candidate.rglob("*.py")) or any(candidate.rglob("*.ps1")) or any(candidate.rglob("*.sh")),
            "executed": False,
        }
