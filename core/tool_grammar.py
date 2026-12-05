# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

import os
from pathlib import Path

_GRAMMAR_PATH = Path(__file__).resolve().parent.parent / "grammars" / "tool-calls.gbnf"
_cached: str | None = None


def tool_grammar_path() -> Path:
    override = os.environ.get("MAGENT_TOOL_GRAMMAR_FILE", "").strip()
    if override:
        return Path(override).expanduser().resolve()
    return _GRAMMAR_PATH


def load_tool_grammar() -> str | None:
    global _cached
    if _cached is not None:
        return _cached
    path = tool_grammar_path()
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8", errors="replace")
    _cached = text
    return _cached


def grammar_available() -> bool:
    return bool(load_tool_grammar())


def grammar_byte_size() -> int:
    g = load_tool_grammar()
    return len(g.encode("utf-8")) if g else 0