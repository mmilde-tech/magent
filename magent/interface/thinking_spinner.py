# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Braille-dot busy spinner for the Textual UI status line."""

from __future__ import annotations

from magent.interface.chat_palette import ACCENT, FG_DIM

SPINNER_FRAMES = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
SPINNER_INTERVAL_SEC = 0.08


_VERB_BY_TOOL = (
    (("read_", "outline", "repo_map", "project_tree", "list_", "find_", "search_", "git_status",
      "git_diff", "git_log", "load_skill"), "Reading"),
    (("write_", "edit_", "replace_", "apply_patch", "rename_", "move_", "copy_", "delete_",
      "create_", "restore_", "fix_", "git_commit"), "Editing"),
    (("run_", "verify", "validate", "ensure_", "inline_scripts"), "Verifying"),
    (("web_",), "Researching"),
    (("update_plan", "remember", "report_issues"), "Planning"),
    (("background_process",), "Running"),
)


def verb_for_tool(name: str) -> str:
    """Map a tool name to a short present-participle shown next to the spinner."""
    n = (name or "").lower()
    for prefixes, verb in _VERB_BY_TOOL:
        if n.startswith(prefixes):
            return verb
    return "Working"


def spinner_frame(tick: int) -> str:
    return SPINNER_FRAMES[tick % len(SPINNER_FRAMES)]


def busy_status_markup(
    tick: int,
    elapsed_sec: float,
    hint: str = "",
    verb: str = "Working",
    detail: str = "",
) -> str:
    """Rich markup: `⠋ Reading… 12s · esc to interrupt · <detail>`.

    ``detail`` is pre-built markup from the UI (step, token counter, model hint); it is
    appended so the spinner never hides it.
    """
    secs = max(0, int(elapsed_sec))
    out = (
        f"[{ACCENT}]{spinner_frame(tick)} {verb}…[/]"
        f"[{FG_DIM}] {secs}s{hint} · esc to interrupt[/]"
    )
    if detail:
        out += f"[{FG_DIM}] · [/]{detail}"
    return out
