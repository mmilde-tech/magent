# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.
"""Normalize syntax-gate error strings for baseline comparison (ignore line drift)."""

from __future__ import annotations

import re

_LINE_MARKERS = (
    re.compile(r"(?i)\bline\s+\d+\b"),
    re.compile(r"(?i)\bLn\s+\d+\b"),
    re.compile(r"(?i)\bat\s+line\s+\d+\b"),
    re.compile(r":\d+:\d+"),
    re.compile(r"\(\d+,\s*\d+\)"),
    re.compile(r"(?i)\bposition\s+\d+\b"),
)


def normalize_syntax_error_message(msg: str) -> str:
    s = " ".join(str(msg or "").split())
    for pat in _LINE_MARKERS:
        s = pat.sub(" ", s)
    return " ".join(s.split())