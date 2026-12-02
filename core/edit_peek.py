# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local LM Studio coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""Targeted auto-peek when read-before-edit blocks a write tool."""

from __future__ import annotations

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