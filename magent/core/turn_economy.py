# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Stop a turn from paying twice for the same information.

On a local model every line read costs time, so a long file answers its first whole-file read
with an outline, lines that are still in the conversation are not sent again, and shell probes
that differ only in a number count as repeats.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from magent import config
from magent.core.file_digest import file_content_digest
from magent.security.protected_paths import normalize_rel_path
from magent.tools.file_outline import file_symbols, find_symbol

_OUTLINE_MAX_ROWS = 120
# The same request is answered from disk after this many refusals, so a turn can never get stuck.
_MAX_REFUSALS = 2


@dataclass(frozen=True)
class _Read:
    tool_call_id: str
    start: int
    end: int
    digest: str
    content_chars: int


def _line_no(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


class ReadLedger:
    """What read_file already returned this turn and is still visible to the model."""

    def __init__(self, workspace: Path) -> None:
        self.workspace = workspace
        self._reads: dict[str, list[_Read]] = {}
        self._refused: Counter[tuple[str, int, int]] = Counter()
        self._outlined: set[str] = set()

    def answer_without_reading(
        self, args: dict[str, Any], messages: list[dict[str, Any]]
    ) -> dict[str, Any] | None:
        """A short result to use instead of running read_file, or None to run it."""
        path = str(args.get("path") or "")
        rel = normalize_rel_path(path)
        target = self.workspace / rel if rel else None
        if target is None or not target.is_file():
            return None
        if not target.resolve().is_relative_to(self.workspace.resolve()):
            return None  # outside reads keep their own permission path
        try:
            text = target.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            return None
        total = len(text.splitlines())
        start, end = _line_no(args.get("start_line")), _line_no(args.get("end_line"))
        symbol = str(args.get("symbol") or "").strip()
        whole = start is None and end is None and not symbol
        if symbol and start is None and end is None:
            if hit := find_symbol(text, rel, symbol):
                start, end = hit.start, hit.end
            else:
                return None  # read_file explains what exists
        first, last = max(1, start or 1), min(total, end or total)

        if seen := self._still_visible(rel, first, last, messages):
            key = (rel.lower(), first, last)
            self._refused[key] += 1
            if self._refused[key] <= _MAX_REFUSALS:
                return {
                    "success": True,
                    "already_read": True,
                    "path": path,
                    "start_line": seen.start,
                    "end_line": seen.end,
                    "note": (
                        f"You already have {rel} lines {seen.start}-{seen.end} above and the file has "
                        "not changed. Use that text: edit now, or read a different part."
                    ),
                }
            return None
        limit = config.READ_OUTLINE_OVER_LINES
        if whole and 0 < limit < total and rel.lower() not in self._outlined:
            rows = [s.label() for s in file_symbols(text, target.suffix)]
            if len(rows) >= 3:
                self._outlined.add(rel.lower())
                return {
                    "success": True,
                    "outline_only": True,
                    "path": path,
                    "total_lines": total,
                    "outline": rows[:_OUTLINE_MAX_ROWS],
                    "hint": (
                        f"{rel} is long, so here is its outline (lines, name). Read only what the task "
                        f'needs: read_file(path="{rel}", symbol="<name>") or start_line/end_line.'
                    ),
                }
        return None

    def record(self, path: str, tool_call_id: str, result: dict[str, Any]) -> None:
        rel = normalize_rel_path(path)
        content = result.get("content")
        start, end = result.get("start_line"), result.get("end_line")
        if not rel or not isinstance(content, str) or not isinstance(start, int) or not isinstance(end, int):
            return
        digest = file_content_digest(self.workspace / rel)
        if digest:
            self._reads.setdefault(rel.lower(), []).append(
                _Read(tool_call_id, start, end, digest, len(content))
            )

    def _still_visible(
        self, rel: str, first: int, last: int, messages: list[dict[str, Any]]
    ) -> _Read | None:
        covering = [r for r in self._reads.get(rel.lower(), []) if r.start <= first and last <= r.end]
        if not covering:
            return None
        digest = file_content_digest(self.workspace / rel)
        sizes = {
            m.get("tool_call_id"): len(m["content"])
            for m in messages
            if m.get("role") == "tool" and isinstance(m.get("content"), str)
        }
        # Trimming replaces old results with a short note, which is how a dropped read shows.
        return next(
            (r for r in covering if r.digest == digest and sizes.get(r.tool_call_id, 0) >= r.content_chars),
            None,
        )


class ShellRepeatGuard:
    """Count shell commands that are the same except for numbers, until a file changes."""

    HINT_AT = 3
    STOP_AT = 6

    def __init__(self) -> None:
        self._seen: Counter[str] = Counter()
        self.hint = ""

    def file_changed(self) -> None:
        self._seen.clear()

    def check(self, command: str) -> str | None:
        """Error text when the command must not run; a milder warning is left in `hint`."""
        self.hint = ""
        shape = re.sub(r"\d+", "0", " ".join(command.split()))
        self._seen[shape] += 1
        n = self._seen[shape]
        if n >= self.STOP_AT:
            return (
                f"Not run: this is the {n}th version of the same command with no file changed in "
                "between. Use read_file(symbol=...) to see code, then edit it or report what blocks you."
            )
        if n >= self.HINT_AT:
            self.hint = (
                f"You ran almost the same command {n} times without changing a file. To see a function "
                "use read_file with symbol. Decide from what you have and edit."
            )
        return None
