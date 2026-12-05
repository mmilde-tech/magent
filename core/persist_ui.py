# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

from dataclasses import dataclass

from memory.session_memory import SESSION_SAVE_FAILED_USER_HINT


@dataclass
class PersistResult:
    rolled_back: bool = False
    save_ok: bool = True
    save_error: str | None = None


def report_persist_to_ui(ui, result: PersistResult) -> None:
    """Surface rollback and disk save failures in classic or Textual UI."""
    if result.rolled_back:
        rollback = (
            "Session transcript rolled back — failed turn would have wiped chat history."
        )
        if hasattr(ui, "activity_note"):
            ui.activity_note(rollback)
        elif hasattr(ui, "status"):
            ui.status(rollback)
    if not result.save_ok:
        detail = SESSION_SAVE_FAILED_USER_HINT
        if result.save_error:
            detail += f" ({result.save_error[:160]})"
        if hasattr(ui, "error"):
            ui.error(detail)
        elif hasattr(ui, "status"):
            ui.status(detail)