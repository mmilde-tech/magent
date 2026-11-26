# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local LM Studio coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

from typing import Any, Callable

from core.turn_guidance import push_guidance

TrimFn = Callable[[], None]


class ToolBatchGuidance:
    """Queue mid-batch nudges until all tool results are appended (A-7)."""

    def __init__(
        self,
        messages: list[dict[str, Any]],
        trim_messages: TrimFn,
    ) -> None:
        self._messages = messages
        self._trim = trim_messages
        self._pending: list[str] = []

    def queue(self, note: str) -> None:
        self._pending.append(note)

    def flush(self) -> None:
        if not self._pending:
            return
        for note in self._pending:
            push_guidance(self._messages, note)
        self._pending.clear()
        self._trim()