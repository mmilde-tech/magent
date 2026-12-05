# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""Block destructive write_file overwrites from partial model output."""

from __future__ import annotations

import json
import re

WRITE_FILE_SHRINK_MIN_BYTES = 2048
WRITE_FILE_SHRINK_RATIO = 0.5

_PLACEHOLDER_MARKERS = re.compile(
    r"(?im)"
    r"(?:\.\.\.\s*existing\s+code\s*\.\.\.)|"
    r"(?:\.\.\.\s*unchanged\s*\.\.\.)|"
    r"(?:\.\.\.\s*rest\s+of\s+(?:the\s+)?(?:file|code)\s*\.\.\.)|"
    r"(?:rest\s+of\s+(?:the\s+)?file(?:\s+unchanged)?)|"
    r"(?:^//\s*\.\.\.\s*$)|"
    r"(?:^#\s*\.\.\.\s*$)|"
    r"(?:<!--\s*\.\.\.\s*-->)"
)


def write_file_arguments_unsafe(raw_arguments_json: str, repaired_arguments_json: str) -> str | None:
    """Reject write_file when tool JSON was truncated or repair likely dropped content."""
    raw = (raw_arguments_json or "").strip()
    if not raw:
        return "write_file blocked: empty tool arguments."
    if "_invalid_arguments" in raw or "_invalid_arguments" in (repaired_arguments_json or ""):
        return (
            "write_file blocked: tool arguments were invalid or truncated "
            "(often max_tokens). Use apply_patch or edit_file for partial changes."
        )
    try:
        json.loads(raw)
        return None
    except json.JSONDecodeError:
        pass
    try:
        parsed = json.loads(repaired_arguments_json or "{}")
    except json.JSONDecodeError:
        return (
            "write_file blocked: could not parse write_file arguments after repair. "
            "Output was likely cut off — use apply_patch or edit_file."
        )
    content = parsed.get("content")
    if not isinstance(content, str) or not content.strip():
        return (
            "write_file blocked: repaired arguments have missing or empty content "
            "(likely truncated JSON). Use apply_patch or edit_file."
        )
    return None


def write_file_overwrite_blocked(content: str, existing_text: str) -> str | None:
    """Return error text when write_file must not replace an existing file."""
    if _PLACEHOLDER_MARKERS.search(content or ""):
        return (
            "write_file rejected: content contains placeholder markers "
            "(e.g. '... existing code ...'). Use apply_patch or edit_file for "
            "partial changes, or write_file the complete file with no omissions."
        )
    old_len = len(existing_text or "")
    new_len = len(content or "")
    if old_len > WRITE_FILE_SHRINK_MIN_BYTES and new_len < old_len * WRITE_FILE_SHRINK_RATIO:
        return (
            f"write_file rejected: new content ({new_len} chars) is much smaller than "
            f"the file on disk ({old_len} chars). The model may have truncated output — "
            "use apply_patch, edit_file, or write the full file."
        )
    return None
