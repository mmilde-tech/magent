# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

from typing import Any, Callable

from magent.core.guidance_merge import merge_guidance_notes
from magent.core.turn_guidance import push_guidance

TrimFn = Callable[[], None]
_HINT_MAX = 600


class ToolBatchGuidance:
    """Mid-batch hints: prefer attach_hint on tool JSON; queue+flush only when no tool result."""

    def __init__(
        self,
        messages: list[dict[str, Any]],
        trim_messages: TrimFn,
    ) -> None:
        self._messages = messages
        self._trim = trim_messages
        self._pending: list[str] = []

    def attach_hint(self, result: dict[str, Any], note: str) -> None:
        if not note or not isinstance(result, dict):
            return
        prior = str(result.get("hint") or "").strip()
        notes = [prior, note.strip()] if prior else [note.strip()]
        body = merge_guidance_notes(notes, max_chars=_HINT_MAX)
        if body:
            result["hint"] = body

    def queue(self, note: str) -> None:
        self._pending.append(note)

    def flush(self) -> None:
        if not self._pending:
            return
        body = merge_guidance_notes(self._pending)
        if body:
            push_guidance(self._messages, body, trigger="tool_batch")
        self._pending.clear()
        self._trim()