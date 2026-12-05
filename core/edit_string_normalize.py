# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""Normalize strings local models over-escape in tool JSON (patches, edit_file)."""

from __future__ import annotations

import re

# background-color vs background when value is a single token (patch context only)
_CSS_SINGLE_VALUE_SHORTHAND: tuple[tuple[str, str], ...] = (
    ("background-color", "background"),
    ("background", "background-color"),
)


def denormalize_llm_tool_string(text: str) -> str:
    """Undo extra JSON escaping in patch/edit strings before matching disk text."""
    if not text or "\\" not in text:
        return text
    out = text
    for _ in range(4):
        prev = out
        out = out.replace('\\"', '"').replace("\\'", "'")
        out = out.replace("\\\\", "\\")
        if out == prev:
            break
    return out


def patch_lines_equivalent(
    expected: str,
    actual: str,
    *,
    allow_css_shorthand: bool = True,
) -> bool:
    """True if patch context line matches file line (escapes + optional CSS shorthand)."""
    a = denormalize_llm_tool_string(expected)
    b = actual.replace("\t", "    ").rstrip()
    a = a.replace("\t", "    ").rstrip()
    if a == b:
        return True
    if not allow_css_shorthand:
        return False
    am = re.match(r"^(\s*)([\w-]+)\s*:\s*(.+?)\s*;?\s*$", a)
    bm = re.match(r"^(\s*)([\w-]+)\s*:\s*(.+?)\s*;?\s*$", b)
    if am and bm and am.group(1) == bm.group(1) and am.group(3) == bm.group(3):
        for x, y in _CSS_SINGLE_VALUE_SHORTHAND:
            if am.group(2) == x and bm.group(2) == y:
                return True
    return False