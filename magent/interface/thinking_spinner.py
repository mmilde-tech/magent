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


def format_elapsed(elapsed_sec: float) -> str:
    """``42s`` under a minute, ``6m 39s`` after, ``1h 02m`` after an hour."""
    secs = max(0, int(elapsed_sec))
    if secs < 60:
        return f"{secs}s"
    if secs < 3600:
        return f"{secs // 60}m {secs % 60:02d}s"
    return f"{secs // 3600}h {secs % 3600 // 60:02d}m"


WAITING = "Waiting for model"


def stream_phase(hint: str, *, verbose: bool = False) -> tuple[str, str]:
    """What the model is doing now, from a live stream hint: ``(verb, detail)``.

    The status line shows one timer (the request's) and one state word, so the timers and
    state words inside stream hints ("Thinking… ~500 tok · 42s", "Streaming…") are dropped
    here. ``detail`` is plain text: only what the verb does not already say.
    """
    h = (hint or "").strip()
    if not h or h.startswith("waiting for first tokens"):
        return WAITING, ""
    if h.startswith("Reading prompt"):
        if "model is thinking" in h:
            return "Thinking", ""
        return "Reading prompt", h[len("Reading prompt"):].strip()
    if h == "Reasoning…" or h.startswith("Thinking…"):
        return "Thinking", ""
    if h.startswith("Preparing tool(s):"):
        return "Preparing tool call", h.split(":", 1)[1].strip()
    if h == "Complete":
        return "Finishing", ""
    if h == "Composing response…":
        return "Writing", ""
    # Answer text: verbose mode already streams it into the log above the status line.
    return "Writing", "" if verbose else h


def busy_status_markup(
    tick: int,
    elapsed_sec: float,
    hint: str = "",
    verb: str = "Working",
    detail: str = "",
) -> str:
    """Rich markup: `⠋ Reading… 12s · esc to interrupt · <detail>`.

    The time is the whole request's (one timer only). ``detail`` is pre-built markup from the
    UI (step, token counter, phase detail); it is appended so the spinner never hides it.
    """
    out = (
        f"[{ACCENT}]{spinner_frame(tick)} {verb}…[/]"
        f"[{FG_DIM}] {format_elapsed(elapsed_sec)}{hint} · esc to interrupt[/]"
    )
    if detail:
        out += f"[{FG_DIM}] · [/]{detail}"
    return out
