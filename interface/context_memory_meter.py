# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

from typing import Any

from textual.widgets import Static

from core.context_meter import context_memory_meter_markup, snapshot_context_memory


class ContextMemoryMeter(Static):
    """Estimated chat + tool history fill vs the active context budget."""

    DEFAULT_CSS = """
    ContextMemoryMeter {
        height: auto;
        width: 100%;
        padding-bottom: 1;
        color: #71717a;
    }
    """

    def refresh_from_messages(
        self,
        messages: list[dict[str, Any]],
        model_id: str | None,
        *,
        last_compact_at: float = 0.0,
        tool_schemas: list[dict[str, Any]] | None = None,
    ) -> None:
        snap = snapshot_context_memory(
            messages,
            model_id,
            last_compact_at=last_compact_at,
            tool_schemas=tool_schemas,
        )
        self.update(context_memory_meter_markup(snap))