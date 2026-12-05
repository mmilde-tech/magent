# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

import re

from rich.markup import escape

from interface.chat_palette import ACCENT, DIFF_ADD, DIFF_DEL, FG_DIM

_RICH_MARKUP_TAG = re.compile(r"\[/?[^\]]+\]")


def plain_from_markup(markup: str) -> str:
    """Strip Rich/Textual markup for plain-text panes."""
    return _RICH_MARKUP_TAG.sub("", markup)


def diff_line_stats(unified: str) -> tuple[int, int]:
    added = removed = 0
    for line in unified.splitlines():
        if line.startswith("+++") or line.startswith("---"):
            continue
        if line.startswith("+"):
            added += 1
        elif line.startswith("-"):
            removed += 1
    return added, removed


def truncate_unified_diff(unified: str, max_lines: int, *, path: str = "") -> tuple[str, bool]:
    lines = unified.splitlines()
    if len(lines) <= max_lines:
        return unified, False
    trimmed = "\n".join(lines[:max_lines])
    hint = f" /diff {path}" if path else ""
    return trimmed + f"\n… ({len(lines) - max_lines} more diff lines — use{hint})", True


def format_diff_markup(unified: str) -> str:
    """Rich markup: muted removals / additions (Cursor-like)."""
    out: list[str] = []
    for line in unified.splitlines():
        if line.startswith("+++") or line.startswith("---"):
            out.append(f"[{FG_DIM}]{escape(line)}[/]")
        elif line.startswith("@@"):
            out.append(f"[{ACCENT}]{escape(line)}[/]")
        elif line.startswith("+"):
            out.append(f"[{DIFF_ADD}]{escape(line)}[/]")
        elif line.startswith("-"):
            out.append(f"[{DIFF_DEL}]{escape(line)}[/]")
        else:
            out.append(f"[{FG_DIM}]{escape(line)}[/]")
    return "\n".join(out)
