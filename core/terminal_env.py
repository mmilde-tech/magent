# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

import os
import sys


def is_windows_terminal() -> bool:
    """Windows Terminal sets WT_SESSION (also used by many modern hosts)."""
    return bool(os.environ.get("WT_SESSION"))


def is_modern_terminal() -> bool:
    """Hosts that usually render UTF-8 and box-drawing correctly."""
    if is_windows_terminal():
        return True
    if os.environ.get("TERM_PROGRAM") in ("vscode", "cursor", "Cursor"):
        return True
    if os.environ.get("LOCAL_AGENT_TUI", "").lower() in ("1", "true", "yes"):
        return True
    if os.environ.get("TERMINAL_EMULATOR", "").lower().startswith("mintty"):
        return True
    return False


def prefers_classic_ui(*, force_tui: bool = False, force_classic: bool = False) -> bool:
    """Legacy helper — main.py uses --classic only (Textual is default)."""
    if force_classic and not force_tui:
        return True
    return os.environ.get("LOCAL_AGENT_CLASSIC", "").lower() in ("1", "true", "yes")


def configure_stdio_utf8() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    if hasattr(sys.stderr, "reconfigure"):
        try:
            sys.stderr.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
