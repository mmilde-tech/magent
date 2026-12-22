# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Shrink finished turns before a new one starts.

A new turn changes earlier messages anyway (old harness notes are removed), so the server reads
the history again. Old tool output is the bulk of it and is usually out of date by then.
"""

from __future__ import annotations

from typing import Any

from magent.core.context_manager import estimate_message_chars
from magent.core.text_sanitize import strip_think_blocks
from magent.core.turn_guidance import is_context_compact_summary, is_gate_nudge_content

# Below this size the old turns are cheap enough to keep word for word.
KEEP_HISTORY_CHARS = 20_000


def collapse_finished_turns(
    messages: list[dict[str, Any]], *, force: bool = False
) -> tuple[list[dict[str, Any]], bool]:
    """Keep what the user said and each final answer; drop tool calls and their output."""
    if not any(m.get("role") == "tool" for m in messages):
        return messages, False
    if not force and estimate_message_chars([m for m in messages if m.get("role") != "system"]) <= (
        KEEP_HISTORY_CHARS
    ):
        return messages, False
    out: list[dict[str, Any]] = []
    answer = ""

    def flush() -> None:
        nonlocal answer
        if out and out[-1].get("role") == "user":
            text = out[-1].get("content")
            if not (isinstance(text, str) and is_context_compact_summary(text)):
                out.append({"role": "assistant", "content": answer or "(Stopped without a final reply.)"})
        answer = ""

    for m in messages:
        role, content = m.get("role"), m.get("content")
        if role == "system":
            out.append(m)
        elif role == "user":
            if isinstance(content, str) and is_gate_nudge_content(content):
                continue
            flush()
            out.append(m)
        elif role == "assistant" and isinstance(content, str):
            answer = strip_think_blocks(content).strip()[:4000] or answer
    flush()
    return out, True
