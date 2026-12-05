# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""Load optional project-specific agent rules (Cursor-style)."""

from __future__ import annotations

from pathlib import Path

MAX_RULES_CHARS = 12_000

RULE_CANDIDATES = (
    ".local-agent/rules.md",
    "AGENTS.md",
    ".cursorrules",
    "magent.rules.md",
)


def load_project_rules(workspace: Path) -> str:
    """First existing rules file, trimmed for context size."""
    ws = workspace.resolve()
    parts: list[str] = []
    for rel in RULE_CANDIDATES:
        path = ws / rel
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            continue
        if not text:
            continue
        parts.append(f"### {rel}\n{text}")
    if not parts:
        return ""
    combined = "\n\n".join(parts)
    if len(combined) > MAX_RULES_CHARS:
        combined = combined[:MAX_RULES_CHARS] + "\n\n… (rules truncated)"
    return combined