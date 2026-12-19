# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""Compact per-turn user suffix when HARNESS_SIMPLE_MODES is on."""

from __future__ import annotations

from core.tool_tiers import skill_tools_offered
from core.turn_mode import TurnModeState

_TAG = "[mAgent EDIT]"


def harness_edit_turn_suffix(user_text: str, state: TurnModeState) -> str:
    if _TAG in user_text:
        return ""
    lines = [
        "\n\n---\n",
        f"{_TAG} Mode: fix on disk only.\n",
        "Flow: report_issues (if multi-step) → search_in_files / read_file → "
        "edit_file → validate_syntax → done. Never retype existing code to move it.\n",
    ]
    if skill_tools_offered():
        lines.append(
            "load_skill verify-work for gates; load_skill extend-existing-app when adding to a codebase.\n"
        )
    if state.web_repair_turn or state.scoped_edit_turn:
        lines.append(
            "Do not chase smoke/contrast/theme unless the user named QA, /smoke, or contrast this turn.\n"
        )
    if state.minimal_edit_turn:
        lines.append("Keep the change minimal — one concern per patch batch.\n")
    return "".join(lines)