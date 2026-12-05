# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

from pathlib import Path

from config import AGENT_STATE_DIR

GLOBAL_FILE = AGENT_STATE_DIR / "global_memory.md"
DEFAULT = """# Global preferences

_(Add notes here or ask the agent to update `/memory`.)_

"""


def ensure_global_memory() -> Path:
    AGENT_STATE_DIR.mkdir(parents=True, exist_ok=True)
    if not GLOBAL_FILE.exists():
        GLOBAL_FILE.write_text(DEFAULT, encoding="utf-8")
    return GLOBAL_FILE


def load_global_memory(max_chars: int = 3000) -> str:
    ensure_global_memory()
    text = GLOBAL_FILE.read_text(encoding="utf-8", errors="replace").strip()
    if len(text) > max_chars:
        return text[:max_chars] + "\n…"
    return text
