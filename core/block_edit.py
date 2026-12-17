# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.
"""Edit a long block by naming only its first and last lines.

A slow local model cannot copy hundreds of lines into old_string, and deleting a block piece
by piece leaves broken code in between. With end_string the whole block changes in one step.
"""

from __future__ import annotations

import os
from pathlib import Path

_SKIP_DIRS = frozenset({"node_modules", "venv", ".venv", "__pycache__", "dist", "build"})


def _find_lines(lines: list[str], anchor: str, start: int) -> list[int]:
    """Line indexes from start where anchor's lines match, ignoring indentation."""
    want = [a.strip() for a in anchor.strip("\n").split("\n")]
    if not want or not any(want):
        return []
    n = len(want)
    return [
        i
        for i in range(start, len(lines) - n + 1)
        if [ln.strip() for ln in lines[i : i + n]] == want
    ]


def expand_block(text: str, old_string: str, end_string: str) -> tuple[str | None, str]:
    """The exact text from old_string's first line through end_string's last line.

    Returns (block, "") or (None, reason). text uses "\\n" newlines.
    """
    lines = text.split("\n")
    starts = _find_lines(lines, old_string, 0)
    if not starts:
        return None, "old_string (first lines of the block) not found in file"
    if len(starts) > 1:
        return None, (
            f"old_string matches {len(starts)} places — add the next line so the block start is unique"
        )
    first = starts[0]
    ends = _find_lines(lines, end_string, first + len(old_string.strip("\n").split("\n")) - 1)
    if not ends:
        return None, "end_string (last lines of the block) not found after old_string"
    last = ends[0] + len(end_string.strip("\n").split("\n"))
    block = "\n".join(lines[first:last])
    if last < len(lines):
        block += "\n"
    return block, ""


def removed_lines_exist_elsewhere(
    workspace: Path, target: Path, removed: set[str], *, share: float = 0.9
) -> bool:
    """Most removed lines now live in other project files: a block was moved out, not lost."""
    removed = {s for s in (r.strip() for r in removed) if len(s) > 3}
    if not removed:
        return True
    elsewhere: set[str] = set()
    budget = 8_000_000
    target = target.resolve()
    for root, dirs, files in os.walk(workspace):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d not in _SKIP_DIRS]
        for name in files:
            path = Path(root) / name
            if path.resolve() == target:
                continue
            try:
                size = path.stat().st_size
                if size > 2_000_000 or size > budget:
                    continue
                budget -= size
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            elsewhere.update(line.strip() for line in text.splitlines())
        if budget <= 0:
            break
    return len(removed & elsewhere) >= share * len(removed)
