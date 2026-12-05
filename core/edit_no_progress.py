# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.
"""Detect edits that change bytes but not meaningful code (comments/whitespace)."""

from __future__ import annotations

import re
from pathlib import Path

_JSISH = frozenset({".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx"})
_PY = frozenset({".py"})


def _strip_trailing_ws(line: str) -> str:
    return line.rstrip()


def _strip_line_comment(line: str, ext: str) -> str:
    s = line
    if ext in _JSISH:
        s = re.sub(r"/\*.*?\*/", "", s)
        s = re.sub(r"//.*", "", s)
    elif ext in _PY:
        s = re.sub(r"#.*", "", s)
    return s.strip()


def semantic_normalized(text: str, path: str) -> str:
    ext = Path(path).suffix.lower()
    kept: list[str] = []
    for raw in text.splitlines():
        line = _strip_trailing_ws(raw)
        if not line:
            continue
        line = _strip_line_comment(line, ext)
        if not line:
            continue
        kept.append(line)
    return "\n".join(kept)


def is_no_progress_edit(before: str | None, after: str, path: str) -> bool:
    if before is None:
        return False
    if before == after:
        return True
    return semantic_normalized(before, path) == semantic_normalized(after, path)


def no_progress_guidance(*, path: str, tool_name: str, streak: int = 1) -> str:
    base = (
        f"{tool_name} on {path}: saved but only comments/whitespace changed — "
        "that does not fix behavior. State one hypothesis (what line causes the bug), "
        "read_file with line_numbers, then change logic (not comments)."
    )
    if streak >= 2:
        base += (
            " Repeated cosmetic edits on this file — try search_in_files for the "
            "failing handler or data attribute, or replace_lines on a small span."
        )
    return base