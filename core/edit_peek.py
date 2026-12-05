# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""Targeted auto-peek when read-before-edit blocks a write tool."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from core.edit_fuzzy_match import find_closest_blocks, numbered_excerpt


def peek_line_window(
    tool_name: str,
    file_text: str,
    arg_dict: dict[str, Any],
) -> tuple[int, int] | None:
    """Return 1-based inclusive line window to read for a blocked write call."""
    if tool_name == "replace_lines":
        s = arg_dict.get("start_line")
        e = arg_dict.get("end_line")
        if isinstance(s, int) and isinstance(e, int) and s > 0:
            pad = 8
            return (max(1, s - pad), e + pad)

    old = ""
    if tool_name == "edit_file":
        old = str(arg_dict.get("old_string") or "")
    elif tool_name == "apply_patch":
        patch = str(arg_dict.get("patch") or "")
        for raw in patch.replace("\r\n", "\n").split("\n"):
            if raw.startswith(("-", " ")) and len(raw) > 1:
                old = raw[1:]
                break
    if old.strip():
        matches = find_closest_blocks(file_text, old, top_n=1, min_score=0.25)
        if matches:
            m = matches[0]
            pad = 10
            return (max(1, m.start_line - pad), m.end_line + pad)
    return None


def format_peek_excerpt(file_text: str, start: int, end: int) -> str:
    return numbered_excerpt(file_text, start, end, pad=0, cap=2800)


def _selector_line_window(file_text: str, selector: str, path: str) -> tuple[int, int] | None:
    sel = (selector or "").strip()
    if not sel:
        return None
    lines = file_text.replace("\r\n", "\n").split("\n")
    n = len(lines)
    ext = Path(path).suffix.lower()
    targets: list[int] = []
    if ext in (".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx"):
        name = sel
        patterns = [
            re.compile(rf"^\s*(?:export\s+)?(?:async\s+)?function\s+{re.escape(name)}\b"),
            re.compile(rf"^\s*(?:export\s+)?const\s+{re.escape(name)}\s*="),
            re.compile(rf"^\s*class\s+{re.escape(name)}\b"),
        ]
        for i, line in enumerate(lines):
            if any(p.search(line) for p in patterns):
                targets.append(i + 1)
    elif ext in (".css", ".scss"):
        if not sel.startswith((".", "#")):
            sel = f".{sel}"
        pat = re.compile(re.escape(sel) + r"\s*[,\{]")
        for i, line in enumerate(lines):
            if pat.search(line):
                targets.append(i + 1)
    elif ext in (".html", ".htm"):
        if sel.startswith("#"):
            idv = sel[1:]
            pat = re.compile(rf'\bid\s*=\s*["\']{re.escape(idv)}["\']', re.I)
            for i, line in enumerate(lines):
                if pat.search(line):
                    targets.append(i + 1)
    if not targets:
        return None
    start = max(1, targets[0] - 8)
    end = min(n, targets[0] + 48)
    return start, end


def resolve_peek_window(
    tool_name: str,
    file_text: str,
    arg_dict: dict[str, Any],
    *,
    path: str = "",
) -> tuple[int, int] | None:
    """Best line window for auto-peek (fuzzy match, line numbers, or symbol selector)."""
    window = peek_line_window(tool_name, file_text, arg_dict)
    if window:
        return window
    sel = str(arg_dict.get("selector") or "")
    if sel and path:
        return _selector_line_window(file_text, sel, path)
    return None


def format_outline_peek(workspace: Path, path: str) -> str:
    from tools.outline import tool_outline_file

    ol = tool_outline_file(workspace, path)
    if not ol.get("success"):
        return ""
    rows = ol.get("outline") or []
    if not rows:
        return f"Outline ({path}): (empty) — read_file with line_numbers near your edit target."
    body = "\n".join(f"  • {r}" for r in rows[:35])
    return (
        f"Outline ({path}, {ol.get('line_count', '?')} lines):\n{body}\n"
        "Pick a symbol/id above — read_block or read_file that span, then edit."
    )