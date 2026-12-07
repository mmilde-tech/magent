# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""Block destructive write_file overwrites from partial model output."""

from __future__ import annotations

import json
import re
from pathlib import Path

import config
from security.workspace_guard import resolve_in_workspace

WRITE_FILE_SHRINK_MIN_BYTES = 2048
WRITE_FILE_SHRINK_RATIO = 0.5

_PATH_IN_TOOL_JSON = re.compile(r'"path"\s*:\s*"((?:[^"\\]|\\.)*)"')


def peek_write_file_path(raw_arguments_json: str) -> str | None:
    """Best-effort path extract from partial or complete write_file JSON."""
    raw = raw_arguments_json or ""
    m = _PATH_IN_TOOL_JSON.search(raw)
    if not m:
        return None
    try:
        return json.loads(f'"{m.group(1)}"')
    except json.JSONDecodeError:
        return m.group(1).replace("\\/", "/").replace('\\"', '"')


def write_file_stream_hint(workspace: Path | None, raw_arguments_json: str) -> str | None:
    """Early streaming warning before the full tool JSON finishes."""
    if workspace is None or config.WRITE_FILE_EXISTING_STREAM_WARN_BYTES <= 0:
        return None
    rel = peek_write_file_path(raw_arguments_json)
    if not rel:
        return None
    try:
        target = resolve_in_workspace(workspace, rel)
    except (OSError, ValueError):
        return None
    if not target.is_file():
        return None
    try:
        size = target.stat().st_size
    except OSError:
        return None
    if size < config.WRITE_FILE_EXISTING_STREAM_WARN_BYTES:
        return None
    kb = max(1, size // 1024)
    return (
        f"write_file → {rel} ({kb}KB on disk) — whole-file JSON is slow and often truncates "
        "on local models. Esc to stop; prefer apply_patch or sectioned edit_file."
    )


def write_file_truncated_recovery_hint(path: str | None = None) -> str:
    where = f" for {path}" if path else ""
    return (
        "read_file then apply_patch / edit_file / replace_block in small hunks"
        f"{where}; avoid another whole-file write_file."
    )


def write_file_whole_file_risk(
    workspace: Path, rel_path: str, content: str
) -> str | None:
    """Block write_file when replacing a large file with clearly incomplete content."""
    min_bytes = config.WRITE_FILE_EXISTING_DISCOURAGE_BYTES
    if min_bytes <= 0:
        return None
    try:
        target = resolve_in_workspace(workspace, rel_path)
    except (OSError, ValueError):
        return None
    if not target.is_file():
        return None
    try:
        existing = target.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    old_len = len(existing)
    if old_len < min_bytes:
        return None
    new_len = len(content or "")
    ratio = config.WRITE_FILE_EXISTING_MIN_CONTENT_RATIO
    if new_len >= old_len * ratio:
        return None
    return (
        f"write_file blocked: {rel_path} is ~{old_len} chars on disk but tool JSON has "
        f"~{new_len} chars (likely truncated on local models). "
        "Use apply_patch, replace_block, or several edit_file steps."
    )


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
