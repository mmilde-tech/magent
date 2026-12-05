# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""Muted Rich markup colors aligned with Cursor / VS Code dark chat output."""

from __future__ import annotations

# Base text (editor.foreground–like)
FG = "#d4d4d4"
FG_DIM = "#858585"
FG_MUTED = "#9d9d9d"

# Roles & chrome
LABEL_USER = "#7ab8da"
LABEL_AGENT = "#e8e8e8"
# Shown on assistant replies in the log (not the Python class name AgentUI).
DISPLAY_NAME = "mAgent"
DISPLAY_MARKUP = "[#3b82f6]m[/][#fafafa]Agent[/]"
LABEL_TOOL = "#b0b8c8"
ACCENT = "#8b9dc3"
CMD = "#8b9dc3"

# Status & diff lines
SUCCESS = "#89b882"
ERROR = "#e39494"
WARN = "#d4a574"
DIFF_ADD = "#89b882"
DIFF_DEL = "#e39494"


def style(style: str, text: str) -> str:
    return f"[{style}]{text}[/]"


def dim(text: str) -> str:
    return f"[{FG_DIM}]{text}[/]"


def timestamp(ts: str) -> str:
    return f"[{FG_DIM}]{ts}[/]"


# Subtle section break (Textual log) — low contrast, no extra blank lines.
LOG_SECTION_RULE = "[#3f3f46]────────────────────────[/]"


def log_section_break() -> str:
    """One dim line; caller's prior chunk should already end with \\n."""
    return f"{LOG_SECTION_RULE}\n"
