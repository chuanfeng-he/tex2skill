"""Zero-dependency TOML configuration loader for tex2skill."""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib  # type: ignore[import-not-found]

VALID_TARGETS: frozenset[str] = frozenset({"generic", "codex", "claude", "cursor"})


@dataclass(slots=True)
class Tex2SkillConfig:
    """Resolved runtime configuration for tex2skill compilation."""

    target: str = "generic"
    max_macro_depth: int = 24
    max_expanded_chars: int = 250_000
    max_archive_files: int = 500
    max_archive_bytes: int = 50 * 1024 * 1024


def load_toml_bytes(raw: bytes) -> dict[str, Any]:
    """Parse UTF-8 TOML bytes using stdlib tomllib (3.11+) or tomli (3.10)."""
    parsed = tomllib.loads(raw.decode("utf-8"))
    if isinstance(parsed, dict):
        return parsed
    return {}


def load_config(workspace: Path | None = None) -> Tex2SkillConfig:
    """Load optional [tool.tex2skill] from pyproject.toml or tex2skill.toml."""
    cfg = Tex2SkillConfig()
    if workspace is None:
        return cfg

    root = workspace if workspace.is_dir() else workspace.parent
    tex2skill_toml = root / "tex2skill.toml"
    pyproject_toml = root / "pyproject.toml"

    section: dict[str, Any] = {}
    if tex2skill_toml.is_file():
        try:
            section = load_toml_bytes(tex2skill_toml.read_bytes())
        except Exception:
            section = {}
    elif pyproject_toml.is_file():
        try:
            data = load_toml_bytes(pyproject_toml.read_bytes())
            tool_tbl = data.get("tool")
            if isinstance(tool_tbl, dict):
                raw_sec = tool_tbl.get("tex2skill")
                if isinstance(raw_sec, dict):
                    section = raw_sec
        except Exception:
            section = {}

    target = str(section.get("target") or cfg.target).strip().lower()
    if target in VALID_TARGETS:
        cfg.target = target

    raw_depth = section.get("max_macro_depth")
    if isinstance(raw_depth, int) and 1 <= raw_depth <= 128:
        cfg.max_macro_depth = raw_depth

    raw_chars = section.get("max_expanded_chars")
    if isinstance(raw_chars, int) and 1_000 <= raw_chars <= 5_000_000:
        cfg.max_expanded_chars = raw_chars

    return cfg
