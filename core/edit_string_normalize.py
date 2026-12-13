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


# read_file numbered lines: "12: <original>" — number at column 0, colon, space.
_READFILE_LINE_PREFIX = re.compile(r"^(\d+): (.*)$")


def strip_copied_read_file_line_numbers(text: str) -> tuple[str, bool]:
    """If every nonempty line looks like a numbered read_file dump, strip those prefixes.

    Local models often paste `12: function foo()` into old_string. The disk file
    has `function foo()` — this recovers the quote. Object keys like `  12: foo`
    (leading indent) are left alone.
    """
    if not text:
        return text, False
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    nums: list[int] = []
    stripped: list[str] = []
    nonempty = 0
    for ln in lines:
        if ln == "":
            stripped.append("")
            continue
        m = _READFILE_LINE_PREFIX.match(ln)
        if not m:
            return text, False
        nonempty += 1
        nums.append(int(m.group(1)))
        stripped.append(m.group(2))
    if nonempty < 1:
        return text, False
    if len(nums) >= 2:
        sequential = all(nums[i] == nums[i - 1] + 1 for i in range(1, len(nums)))
        if not sequential:
            return text, False
    return "\n".join(stripped), True


def prepare_edit_quote(text: str) -> tuple[str, bool]:
    """JSON-unescape only (line-number strip is deferred to match time)."""
    return denormalize_llm_tool_string(text), False


def resolve_edit_quotes_for_match(
    text_n: str,
    old_string: str,
    new_string: str,
) -> tuple[str, str, str, bool]:
    """Pick old/new normalized quotes: exact disk text first, then read_file line prefixes."""
    raw_old = _normalize_edit_lines(denormalize_llm_tool_string(old_string))
    raw_new = _normalize_edit_lines(denormalize_llm_tool_string(new_string))
    if raw_old in text_n:
        return raw_old, raw_new, "exact", False

    plain_old = denormalize_llm_tool_string(old_string)
    plain_new = denormalize_llm_tool_string(new_string)
    stripped_old, did_o = strip_copied_read_file_line_numbers(plain_old)
    stripped_new, did_n = strip_copied_read_file_line_numbers(plain_new)
    if did_o:
        old_s = _normalize_edit_lines(stripped_old)
        new_s = _normalize_edit_lines(stripped_new if did_n else plain_new)
        if old_s in text_n:
            return old_s, new_s, "stripped_line_numbers", True

    return raw_old, raw_new, "exact", False


def _normalize_edit_lines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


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